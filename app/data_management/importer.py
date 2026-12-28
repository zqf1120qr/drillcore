import argparse
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .database import PROJECT_ROOT, SessionLocal
from .models import Analysis, AnalysisFile, Borehole, Mineral, MineralStatistic
from .parser import (
    DATA_DIRECTORY, DEFAULT_ANALYSIS_VERSION, INTERPRETED_DIR, ParsedAnalysis, discover_directories, parse_analysis,
)


def save_analysis(
    session: Session, data: ParsedAnalysis, source_scope: str,
) -> Literal["inserted", "relocated", "skipped"]:
    """入库或更新已搬迁的数据路径，版本冲突由调用方回滚。"""
    session.execute(
        insert(Borehole).values(
            borehole_code=data.borehole_code, borehole_name=data.borehole_name,
            source_scope=source_scope,
        ).on_conflict_do_nothing(index_elements=[Borehole.source_scope, Borehole.borehole_code])
    )
    # 同一钻孔的导入串行化，确保并发重复导入也能比较已提交的文件哈希。
    borehole = session.scalars(
        select(Borehole).filter_by(source_scope=source_scope, borehole_code=data.borehole_code)
        .with_for_update()
    ).one()
    if borehole.borehole_name != data.borehole_name:
        raise ValueError("同一来源和孔号已有不同的钻孔名称")
    identity = dict(
        borehole_id=borehole.borehole_id, box_code=data.box_code,
        depth_from=data.depth_from, depth_to=data.depth_to, analysis_version=data.analysis_version,
    )
    existing = session.scalar(select(Analysis).filter_by(**identity))
    if existing is not None:
        indexed = {
            file.file_type: file
            for file in session.scalars(select(AnalysisFile).filter_by(analysis_id=existing.analysis_id))
        }
        if {kind: file.file_hash for kind, file in indexed.items()} != {
            file.file_type: file.file_hash for file in data.files
        }:
            raise ValueError(f"解译记录 {existing.analysis_id} 的身份和版本相同，但文件内容不同")
        if existing.source_path == data.source_path and all(
            indexed[file.file_type].file_path == file.file_path for file in data.files
        ):
            return "skipped"
        # 文件内容已验证。更新项目相对路径并保留现有记录和文件 ID。
        existing.source_path = data.source_path
        for file in data.files:
            indexed[file.file_type].file_name = file.file_name
            indexed[file.file_type].file_path = file.file_path
        return "relocated"

    analysis = Analysis(
        **identity, image_width=data.image_width, image_height=data.image_height,
        core_pixels=data.core_pixels, unclassified_pixels=data.unclassified_pixels,
        source_path=data.source_path,
    )
    session.add(analysis)
    session.flush()
    # 所有事务用相同顺序写入矿物字典，避免不同钻孔交叉导入时锁顺序相反。
    for stat in sorted(data.minerals, key=lambda item: item.mineral_name):
        session.execute(
            insert(Mineral).values(
                mineral_name=stat.mineral_name, english_name=stat.english_name,
                knowledge_source="矿物面积统计 CSV / ENVI HDR",
            ).on_conflict_do_nothing(index_elements=[Mineral.mineral_name])
        )
        mineral = session.scalars(select(Mineral).filter_by(mineral_name=stat.mineral_name)).one()
        if mineral.english_name.casefold() != stat.english_name.casefold():
            raise ValueError(f"矿物 {stat.mineral_name} 的中英文对应关系与字典冲突")
        session.add(MineralStatistic(
            analysis_id=analysis.analysis_id, mineral_id=mineral.mineral_id,
            class_code=stat.class_code, pixel_count=stat.pixel_count, area_pct=stat.area_pct,
        ))
    session.add_all(AnalysisFile(analysis_id=analysis.analysis_id, **asdict(file)) for file in data.files)
    return "inserted"


def main() -> int:
    """按目录独立提交事务并汇报结果。"""
    cli = argparse.ArgumentParser(description="导入 DrillCore 高光谱解译数据")
    cli.add_argument("--directory", type=Path, help="单组目录名称、项目相对路径或绝对路径")
    cli.add_argument("--source-scope", default="DrillCore", help="来源项目或数据批次，默认 DrillCore")
    args = cli.parse_args()
    source_scope = args.source_scope.strip()
    if not source_scope:
        cli.error("--source-scope 不能为空")
    if args.directory is None:
        directories = discover_directories(PROJECT_ROOT)
    elif len(args.directory.parts) == 1 and not args.directory.anchor:
        directories = [PROJECT_ROOT / DATA_DIRECTORY / args.directory]
    else:
        directories = [PROJECT_ROOT / args.directory]
    if not directories:
        print(f"未在 {DATA_DIRECTORY} 下发现包含 {INTERPRETED_DIR} 的数据目录", file=sys.stderr)
    success = relocated = skipped = failed = 0
    for directory in directories:
        try:
            data = parse_analysis(directory, PROJECT_ROOT)
            if data.analysis_version == DEFAULT_ANALYSIS_VERSION:
                print(f"提示 {directory.name}：TXT 未提供解译版本，使用 {DEFAULT_ANALYSIS_VERSION}")
            with SessionLocal.begin() as session:
                outcome = save_analysis(session, data, source_scope)
            if outcome == "inserted":
                success += 1
                print(f"成功 {directory.name}")
            elif outcome == "relocated":
                relocated += 1
                print(f"更新路径 {directory.name}（已入库文件的 SHA256 相同）")
            else:
                skipped += 1
                print(f"跳过 {directory.name}（已导入相同版本及文件）")
        except SQLAlchemyError as exc:
            failed += 1
            # 数据库异常只输出驱动的首行诊断，避免附带 SQL 参数和配置。
            reason = str(getattr(exc, "orig", type(exc).__name__)).splitlines()
            print(f"失败 {directory.name}：数据库错误 {reason[0] if reason else ''}", file=sys.stderr)
        except Exception as exc:
            failed += 1
            print(f"失败 {directory.name}：{exc}", file=sys.stderr)
    print(f"导入汇总：新增 {success}，更新路径 {relocated}，跳过 {skipped}，失败 {failed}")
    if success or relocated:
        try:
            from app.intelligent_query.knowledge import sync

            print(f"语义索引同步：{sync()}")
        except Exception as exc:
            print(f"业务数据已提交，语义索引同步失败：{exc}", file=sys.stderr)
    return int(failed > 0 or not directories)


if __name__ == "__main__":
    raise SystemExit(main())

