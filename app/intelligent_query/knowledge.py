import argparse
import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.data_management.database import SessionLocal
from app.data_management.repository import list_minerals
from . import config
from .embedding import embed, embed_many
from .fields import AREA_BASIS, DEPTH_BASIS, FIELDS, ANALYSIS_CAPABILITIES
from .schemas import COLLECTIVE_OPERATORS
from .models import DataSource, DomainTerm, FuzzyRule, KnowledgeDocument, SemanticIndex
from .sources import LocalSource, mineral_aliases


@dataclass
class Chunk:
    entity_type: str
    entity_id: str
    chunk_id: str
    content: str
    attributes: dict
    source_id: str = "local"

    @property
    def key(self):
        return self.source_id, self.entity_type, self.entity_id, self.chunk_id

    @property
    def digest(self):
        return hashlib.sha256(json.dumps([self.content, self.attributes], ensure_ascii=False,
                                         sort_keys=True).encode()).hexdigest()


def register(session):
    source = LocalSource(session)
    statement = insert(DataSource).values(source_id="local", source_type="postgresql", capabilities=source.capabilities())
    session.execute(statement.on_conflict_do_update(index_elements=["source_id"],
                    set_={"capabilities": statement.excluded.capabilities}))
    for name, field in FIELDS.items():
        for rule in field.fuzzy_rules:
            method, operator = rule.split("_", 1)
            session.execute(insert(FuzzyRule).values(
                field=name, rule_key=rule, operator="fuzzy_" + operator,
                params={"method": "relative_rank" if method == "relative" else "distance_decay",
                        "scope": "eligible_candidates"}, version="1",
            ).on_conflict_do_nothing(index_elements=["field", "rule_key"]))


def seed_knowledge_documents(session):
    """保存少量已核实的基础知识摘要和原始来源，不复制外部文档正文。"""
    documents = [
        ("石英", "https://www.mindat.org/element/Silicon",
         "石英的化学式为 SiO₂，常温下的石英属于三方晶系。石英是常见造岩矿物。仅凭岩心分类面积比例不能确定其质量含量或岩石成因。",
         ["石英", "Quartz"]),
        ("方解石", "https://www.mindat.org/min-859.html",
         "方解石是碳酸钙矿物，化学式为 CaCO₃，常见于石灰岩和大理岩。检测到方解石并不能单独确定岩石类型或地质成因。",
         ["方解石", "Calcite"]),
        ("白云母", "https://www.mindat.org/min-2815.html",
         "白云母属于云母族层状硅酸盐矿物，常呈片状或鳞片状，可出现于多种岩石中。平台中的白云母类解译标签应以矿物字典和原始解译定义为准。",
         ["白云母", "Muscovite"]),
        ("绿泥石组", "https://zh.mindat.org/min-1016.html",
         "绿泥石组包含多种具有层状结构的硅酸盐矿物。绿泥石组是矿物组名称，不能单凭该类标签确定具体矿物种或地质变质级别。",
         ["绿泥石", "绿泥石组", "Chlorite"]),
        ("高光谱解译与反射光谱", "https://pubs.usgs.gov/of/2003/ofr-03-128/ofr-03-128.html",
         "反射光谱记录材料反射光随波长的变化；材料的特征吸收会使某些波段的反射强度下降。光谱分析可借助这些特征识别材料，但仅凭光谱通常不能准确推断各矿物的质量比例。解译结果受光谱范围、混合物以及测量条件等影响。",
         ["高光谱", "反射率", "光谱特征", "反射光谱", "高光谱解译"]),
        ("成像光谱与岩心矿物识别", "https://pubs.usgs.gov/fs/2016/3029/fs20163029.pdf",
         "高光谱成像在多个波段记录空间位置上的光谱信息，可用于绘制材料或矿物分布。不同矿物适合采用不同波长范围，部分矿物在可见近红外波段缺少明显吸收特征。具体解译能力须结合仪器波段和原始算法判断。",
         ["高光谱", "成像光谱", "岩心矿物识别", "光谱"]),
        ("反射率", "https://www.usgs.gov/data/spectral-reflectance-data-rock-and-soil-prince-william-sound-alaska",
         "反射率是材料反射的光量与入射光量的比值，是无量纲指标。光谱反射率描述该比值随波长的变化，可用于分析物质的光谱特征；它与矿物主判分类面积占比属于不同指标。",
         ["反射率", "反射光谱", "光谱"]),
        ("岩心编录", "https://pubs.usgs.gov/publication/tm5E1/full",
         "岩心编录是沿钻孔深度组织和记录岩心地质观察资料的工作。常见记录内容包括岩性、颜色、结构、矿物组成和蚀变等，具体记录项目取决于编录目的。该工作与平台导入的高光谱矿物分类成果有联系，但不能仅依据解译结果推断完整编录内容。",
         ["岩心编录", "编录", "岩性", "钻探"]),
    ]
    for title, uri, content, keywords in documents:
        session.execute(insert(KnowledgeDocument).values(
            source_id="local", title=title, source_uri=uri, version="2026-12-23",
            content=content, associations={"keywords": keywords}
        ).on_conflict_do_nothing(index_elements=["source_id", "source_uri", "version"]))


def term_chunks(session):
    terms = [
        dict(term_type="mineral", entity_id=str(m.mineral_id), canonical_name=m.mineral_name,
             aliases=mineral_aliases(m), source="mineral_dictionary", description=m.description)
        for m in list_minerals(session)
    ]
    terms += [
        dict(term_type="business", entity_id=key, canonical_name=name, aliases=[], source="DrillCore",
             description=description)
        for key, name, description in [
            ("core", "岩心", "钻探取得的岩土样品；系统中的岩心解译记录由钻孔、箱号、扫描深度及解译版本标识。"),
            ("borehole", "钻孔", "钻探形成的孔，平台使用钻孔编号与来源标识钻孔。" + DEPTH_BASIS),
            ("box_code", "箱号", "岩心箱或组合箱的原始标识，用于查找解译记录。系统按字符串保存原始箱号，保留前导零及组合标记；数据库未提供具体编码规则，不能从数字自行推断箱数或顺序。"),
            ("depth", "深度区间", DEPTH_BASIS),
            ("mineral_area_pct", "主判矿物面积占比", AREA_BASIS),
            ("unclassified", "未定类", "岩心范围内未确定分类的像元，计入岩心面积分母。"),
            ("not_detected", "未检测", "该岩心没有对应矿物统计行，结果为未知；有统计行且像元数为零才表示零检出。"),
            ("primary_class", "主判矿物", "解译分类栅格中各像元的主要矿物分类；各类面积按岩心有效像元为分母计算，不能与含伴生矿物的重叠面积混算。"),
            ("spectral_interpretation", "高光谱解译", "利用光谱信息识别和区分矿物或类别。平台导入解译成果中的分类栅格、类别字典、矿物面积统计及叠加图像；具体原始解译算法与参数须参考原始解译资料。"),
            ("composition_similarity", "矿物组成相似度", "平台按照规范矿物 ID 比较主判面积占比向量，使用 Bray-Curtis 相似度。仅比较检测项目一致的岩心，缺失统计不补零；组成相似度与文本语义相似度分别计算。"),
            ("bray_curtis", "Bray-Curtis", "数据分析与智能查询共用 Bray-Curtis 方法，通过 1−各矿物面积占比绝对差之和/两条记录所有可比矿物面积占比之和计算组成相似度。任一记录无有效非零矿物组成或检测项目不一致时无可比结果。"),
            ("longitudinal", "纵向矿物分布", "岩心详情中的剖面功能按扫描图像的纵向位置展示矿物分类或面积比例的变化；数据分析页面可按钻孔深度排列多条解译记录，展示扫描覆盖和矿物组成变化。"),
            ("regional_statistics", "区域统计", "岩心详情支持矩形和多边形选区的矿物面积统计，分母采用同一区域的有效岩心像元。当前智能查询使用整条解译记录的矿物统计，不把整条记录的比例当成任意局部区域的比例。"),
            ("platform", "数字岩心平台", "提供钻孔总览、岩心解译详情、分类图像、选区矿物统计、钻孔纵向分布、多岩心对比、相似岩心查询，以及本地自然语言查询、知识问答和查询会话。"),
        ]
    ]
    live = set()
    for term in terms:
        statement = insert(DomainTerm).values(**term)
        session.execute(statement.on_conflict_do_update(
            index_elements=["term_type", "entity_id", "source"],
            set_={key: getattr(statement.excluded, key) for key in ("canonical_name", "aliases", "description")},
        ))
        live.add((term["term_type"], term["entity_id"], term["source"]))
    for row in session.scalars(select(DomainTerm)):
        if row.source in ("mineral_dictionary", "DrillCore") and (row.term_type, row.entity_id, row.source) not in live:
            session.delete(row)
            continue
        content = f"{row.canonical_name}。"
        if row.aliases:
            content += "已有别名：" + "、".join(row.aliases) + "。"
        if row.description:
            content += row.description
        yield Chunk("domain_term", str(row.term_id), "0", content,
                    {"term_type": row.term_type, "entity_id": row.entity_id, "source": row.source})


def analysis_chunk(record):
    attr = record.attributes
    parts = [
        f"钻孔 {record.borehole_code}（{record.borehole_name}），岩心解译 ID {record.record_id}，箱号 {attr['box_code']}。",
        f"扫描深度 {record.depth[0]:g} 至 {record.depth[1]:g} 米，深度基准 {record.depth_reference or '未记录'}。",
        f"解译版本 {attr['analysis_version']}，岩心像元 {attr['core_pixels']}，未定类像元 {attr['unclassified_pixels']}。",
    ]
    stats = {}
    for row in attr["minerals"]:
        entry = stats.setdefault(row["mineral_id"], {"name": row["mineral_name"], "area": Decimal(0), "pixels": 0})
        entry["area"] += Decimal(row["area_pct"])
        entry["pixels"] += row["pixel_count"]
    parts.append("矿物统计：" + ("；".join(
        f"{s['name']} {s['area']}%（{'检出' if s['pixels'] else '零检出'}）"
        for s in stats.values()) if stats else "缺失") + "。")
    parts += [AREA_BASIS, DEPTH_BASIS, f"来源：{attr['source_scope']}，{attr['source_path']}。"]
    return Chunk("analysis", record.record_id, "0", "".join(parts),
                 {"global_id": record.global_id, "detail_url": record.detail_url})


def document_chunks(session):
    for doc in session.scalars(select(KnowledgeDocument)):
        # 字符分块保留小幅重叠，便于跨段检索。
        for i, start in enumerate(range(0, len(doc.content), 900)):
            yield Chunk("knowledge_document", str(doc.document_id), str(i),
                        f"{doc.title}\n{doc.content[max(0, start-100):start+900]}",
                        {"title": doc.title, "source_uri": doc.source_uri, "version": doc.version,
                         "associations": doc.associations}, doc.source_id)


def capability_chunks():
    for operator, capability in ANALYSIS_CAPABILITIES.items():
        content = (
            f"{capability.name}。含义：{capability.meaning}。适用：{capability.suitable}；"
            f"字段 composition，算子 {operator.value}，软条件，无额外数值。"
            f"必要输入：{capability.inputs}。所需数据：{capability.data}。限制：{capability.limitation}"
            f"结果：{capability.metric}（{capability.unit}），按{'高到低' if capability.higher_first else '低到高'}排列。"
        )
        yield Chunk("query_capability", operator.value, "0", content,
                    {"source": "DrillCore", "field": "composition", "operator": operator.value,
                     "name": capability.name})
    for name, field in FIELDS.items():
        operators = [op.value for op in field.operators if op not in COLLECTIVE_OPERATORS]
        if not operators:
            continue
        content = (
            f"{field.meaning}。字段 {name}，类型 {field.data_type}，单位 {field.unit or '无'}，"
            f"适用算子：{'、'.join(operators)}。数据：{field.source}。统计口径及限制：{field.statistical_basis}。"
            "精确、数值和区间约束必须完整输入；相对排序需明确查询字段，矿物比例需明确矿物目标；"
            "参考相似度需指定参考记录或文本。结果保留实际业务值与匹配依据，缺失值按未知处理。"
        )
        yield Chunk("query_capability", f"field:{name}", "0", content,
                    {"source": "DrillCore", "field": name, "operators": operators, "name": field.meaning})


def sync(rebuild=False):
    summary = dict(updated=0, unchanged=0, deleted=0, failed=0)
    with SessionLocal.begin() as session:
        config.ensure_local_database(session)
        # 仅同步任务之间串行，避免并发覆盖索引或误删。
        session.execute(text("SELECT pg_advisory_xact_lock(60101)"))
        register(session)
        seed_knowledge_documents(session)
        source = LocalSource(session)
        existing = session.scalars(select(SemanticIndex).where(
            SemanticIndex.entity_type.in_(["domain_term", "analysis", "knowledge_document", "query_capability"]))).all()
        known = {row.entity_id for row in existing if row.source_id == "local" and row.entity_type == "analysis"}
        chunks = list(term_chunks(session))
        for change in source.iter_changed_records(known):
            if not change.deleted:
                chunks.append(analysis_chunk(change.record))
        chunks.extend(document_chunks(session))
        chunks.extend(capability_chunks())
        current = {(r.source_id, r.entity_type, r.entity_id, r.chunk_id): r for r in existing
                   if r.embedding_version == config.EMBEDDING_VERSION}
        live = {chunk.key for chunk in chunks}
        for row in existing:
            key = (row.source_id, row.entity_type, row.entity_id, row.chunk_id)
            if key not in live and (row.source_id == "local" or row.entity_type == "knowledge_document"):
                session.delete(row)
                summary["deleted"] += 1
        pending = []
        for chunk in chunks:
            row = current.get(chunk.key)
            if not rebuild and row is not None and row.content_hash == chunk.digest and row.embedding is not None and not row.error:
                summary["unchanged"] += 1
                continue
            if row is None:
                row = SemanticIndex(source_id=chunk.source_id, entity_type=chunk.entity_type,
                                    entity_id=chunk.entity_id, chunk_id=chunk.chunk_id,
                                    embedding_version=config.EMBEDDING_VERSION)
                session.add(row)
            row.content, row.attributes, row.content_hash = chunk.content, chunk.attributes, chunk.digest
            row.updated_at = func.now()
            pending.append(row)
        batch_size = max(1, config.EMBEDDING_BATCH_SIZE)
        for start in range(0, len(pending), batch_size):
            batch = pending[start:start+batch_size]
            try:
                vectors = embed_many([row.content for row in batch])
                for row, vector in zip(batch, vectors):
                    row.embedding, row.error = vector, None
                    summary["updated"] += 1
            except Exception as exc:
                for row in batch:
                    row.embedding, row.error = None, str(exc)
                    summary["failed"] += 1
        # 旧模型向量不参与检索，新版本成功后清理过时版本。
        ready = {chunk.key for chunk in chunks
                 if chunk.key in current and current[chunk.key].embedding is not None and not current[chunk.key].error}
        ready.update((row.source_id, row.entity_type, row.entity_id, row.chunk_id)
                     for row in pending if row.embedding is not None and not row.error)
        for row in existing:
            key = (row.source_id, row.entity_type, row.entity_id, row.chunk_id)
            if key in ready and row.embedding_version != config.EMBEDDING_VERSION:
                session.delete(row)
                summary["deleted"] += 1
    return summary


def retrieve(session, query, limit=5, source_ids=None, entity_types=None, entity_ids=None):
    vector = embed(query)
    distance = SemanticIndex.embedding.cosine_distance(vector)
    statement = select(SemanticIndex, (1 - distance).label("similarity")).join(DataSource).where(
        SemanticIndex.embedding_version == config.EMBEDDING_VERSION,
        SemanticIndex.embedding.is_not(None), DataSource.enabled.is_(True),
    )
    if source_ids is not None:
        statement = statement.where(SemanticIndex.source_id.in_(source_ids))
    if entity_types is not None:
        statement = statement.where(SemanticIndex.entity_type.in_(entity_types))
    if entity_ids is not None:
        statement = statement.where(SemanticIndex.entity_id.in_(entity_ids))
    results = []
    for row, similarity in session.execute(statement.order_by(distance, SemanticIndex.index_id).limit(limit)):
        record = LocalSource(session).get(row.entity_id) if row.entity_type == "analysis" and row.source_id == "local" else None
        if row.entity_type == "analysis" and record is None:
            continue
        results.append(dict(content=row.content, similarity=float(similarity), source_id=row.source_id,
                            entity_type=row.entity_type, entity_id=row.entity_id, metadata=row.attributes,
                            record=record.model_dump(mode="json") if record else None))
    return results


def import_document(title, source_uri, version, content, associations=None):
    if not all(value.strip() for value in (title, source_uri, version, content)):
        raise ValueError("标题、来源、版本及正文不得为空")
    with SessionLocal.begin() as session:
        config.ensure_local_database(session)
        register(session)
        statement = insert(KnowledgeDocument).values(source_id="local", title=title, source_uri=source_uri,
                    version=version, content=content, associations=associations or {})
        session.execute(statement.on_conflict_do_update(index_elements=["source_id", "source_uri", "version"],
                        set_={"title": title, "content": content, "associations": associations or {},
                              "updated_at": text("now()")}))
    return sync()


def main():
    parser = argparse.ArgumentParser(description="初始化或增量同步知识库")
    parser.add_argument("--rebuild", action="store_true", help="重新生成当前知识库全部向量")
    parser.add_argument("--document", type=Path)
    parser.add_argument("--title")
    parser.add_argument("--source-uri")
    parser.add_argument("--version")
    parser.add_argument("--associations", type=json.loads, default={})
    args = parser.parse_args()
    if args.document:
        if args.rebuild:
            parser.error("文档导入与全量重建请分别执行")
        if not all((args.title, args.source_uri, args.version)):
            parser.error("文档导入需要标题、来源及版本")
        if not isinstance(args.associations, dict):
            parser.error("关联信息必须为 JSON 对象")
        result = import_document(args.title, args.source_uri, args.version,
                                 args.document.read_text(encoding="utf-8"), args.associations)
    else:
        result = sync(rebuild=args.rebuild)
    print(json.dumps(result, ensure_ascii=False))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
