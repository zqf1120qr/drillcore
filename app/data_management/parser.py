import hashlib
import re
from dataclasses import dataclass
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import TypeVar

import numpy as np
import pandas as pd
from PIL import Image
from spectral.io import envi

DATA_DIRECTORY = "解译后数据"
INTERPRETED_DIR = "02_解译后"
DEFAULT_ANALYSIS_VERSION = "未标注版本"
FILE_TYPES = {".dat": "DAT", ".hdr": "HDR", ".csv": "CSV", ".png": "RGB", ".webp": "RGB"}
DEPTH_PATTERN = r"(-?\d+(?:\.\d+)?)\s*(?:m|米)?\s*[-‐‑‒–—−－~～至]\s*(-?\d+(?:\.\d+)?)\s*(?:m|米)?"


@dataclass(frozen=True)
class ClassInfo:
    """ENVI 类别名称和 RGB 图例颜色。"""

    name: str
    color: tuple[int, int, int]


@dataclass(frozen=True)
class FileInfo:
    """原始文件索引字段。"""

    file_type: str
    file_name: str
    file_path: str
    file_size: int
    file_hash: str


@dataclass(frozen=True)
class MineralCount:
    """一种目标矿物对应的分类统计。"""

    class_code: int
    mineral_name: str
    english_name: str
    pixel_count: int
    area_pct: Decimal


@dataclass(frozen=True)
class ParsedAnalysis:
    """一组完成交叉校验的解译数据。"""

    borehole_name: str
    borehole_code: str
    box_code: str
    depth_from: Decimal
    depth_to: Decimal
    analysis_version: str
    image_width: int
    image_height: int
    core_pixels: int
    unclassified_pixels: int
    source_path: str
    overlay_size: tuple[int, int]
    minerals: list[MineralCount]
    files: list[FileInfo]


def read_text(path: Path) -> str:
    """按 BOM 识别 UTF-16，并兼容 UTF-8 与 GB18030。"""
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030")


def parse_depth(value: str) -> tuple[Decimal, Decimal]:
    match = re.fullmatch(DEPTH_PATTERN, value.strip(), re.IGNORECASE)
    if match is None:
        raise ValueError(f"无法识别深度区间：{value}")
    start, end = map(Decimal, match.groups())
    if start >= end:
        raise ValueError(f"起始深度须小于终止深度：{value}")
    return start, end


def discover_directories(root: Path) -> list[Path]:
    """在集中数据目录下查找包含解译后子目录的记录。"""
    data_root = root.resolve() / DATA_DIRECTORY
    if not data_root.is_dir() or data_root.resolve() != data_root:
        return []
    return sorted(path for path in data_root.iterdir() if (path / INTERPRETED_DIR).is_dir())


T = TypeVar("T")


def _only(paths: list[T], description: str) -> T:
    if len(paths) != 1:
        raise ValueError(f"{description}应有一个文件，实际找到 {len(paths)} 个")
    return paths[0]


def _analysis_files(interpreted: Path) -> dict[str, Path]:
    """优先按主判成果文件名选择，并兼容原有单一文件类型目录。"""
    paths = [path for path in interpreted.iterdir() if path.is_file()]
    stems = {"DAT": "矿物分类", "HDR": "矿物分类", "CSV": "矿物面积统计", "RGB": "矿物叠加RGB"}
    files = {}
    for kind, stem in stems.items():
        candidates = [path for path in paths if FILE_TYPES.get(path.suffix.lower()) == kind
                      and path.stem != "多矿物判识"]
        preferred = [path for path in candidates if path.stem == stem]
        files[kind] = _only(preferred or candidates, kind)
    return files


def _read_classes(header: dict) -> dict[int, ClassInfo]:
    # ENVI 标准按照 class names 和 class lookup 的顺序定义类别码。
    names = header["class names"]
    colors = list(map(int, header["class lookup"]))
    if len(names) != int(header["classes"]) or len(colors) != 3 * len(names):
        raise ValueError("HDR 类别数量与名称或颜色表不一致")
    # 新版 HDR 的 Outside 与旧版 Outside core 表示同一特殊类别。
    # 统一名称供既有可视化、剖面和区域统计识别，保持原始类别码及颜色。
    return {
        code: ClassInfo("Outside core" if name.casefold() == "outside" else name,
                        tuple(colors[3 * code:3 * code + 3]))
        for code, name in enumerate(names)
    }


def read_class_map(hdr_path: Path) -> dict[int, ClassInfo]:
    """读取 HDR 类别码到名称和颜色的映射。"""
    return _read_classes(envi.read_envi_header(str(hdr_path)))


def read_classification(hdr_path: Path, dat_path: Path | None = None) -> tuple[np.ndarray, dict[int, ClassInfo]]:
    """按 ENVI 元数据读取二维分类矩阵，数组索引为 [行, 列]。"""
    dat_path = dat_path if dat_path is not None else hdr_path.with_suffix(".dat")
    if hdr_path.stem != dat_path.stem or hdr_path.resolve().parent != dat_path.resolve().parent:
        raise ValueError("DAT 和 HDR 必须同目录且同名")
    raster = envi.open(str(hdr_path), str(dat_path))
    rows, columns, bands = raster.shape
    offset = int(raster.metadata.get("header offset", 0))
    if (
        rows <= 0 or columns <= 0 or bands != 1 or offset < 0
        or np.dtype(raster.dtype).kind not in "iu"
        or raster.metadata.get("interleave", "").lower() not in {"bsq", "bil", "bip"}
        or raster.metadata["byte order"] not in {"0", "1", 0, 1}
    ):
        raise ValueError("HDR 必须描述有效的单波段整数分类栅格")
    if dat_path.stat().st_size != offset + rows * columns * np.dtype(raster.dtype).itemsize:
        raise ValueError("DAT 大小与 HDR 描述不一致")
    classes = _read_classes(raster.metadata)
    matrix = raster.open_memmap(interleave="bip")[:, :, 0]
    if set(np.unique(matrix).tolist()) - classes.keys():
        raise ValueError("DAT 有 HDR 未定义的分类码")
    return matrix, classes


def _file_info(root: Path, path: Path, file_type: str) -> FileInfo:
    with path.open("rb") as stream:
        file_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    return FileInfo(file_type, path.name, path.relative_to(root).as_posix(), path.stat().st_size, file_hash)


def _read_statistics(
    csv_path: Path, matrix: np.ndarray, classes: dict[int, ClassInfo],
    names: dict[int, str], identity: tuple[str, str, Decimal, Decimal],
) -> tuple[int, int, list[MineralCount]]:
    # 两个特殊类别从名称识别，分类编码允许随解译版本变化。
    outside = _only(
        [code for code, info in classes.items()
         if names.get(code) == "岩心范围外" or info.name.casefold() == "outside core"],
        "岩心范围外类别",
    )
    unclassified = _only(
        [code for code, info in classes.items()
         if names.get(code) == "未定类" or info.name.casefold() == "unclassified"],
        "未定类类别",
    )
    values, frequencies = np.unique(matrix, return_counts=True)
    counts = dict(zip(values.tolist(), frequencies.tolist()))
    core_pixels = matrix.size - counts.get(outside, 0)
    if core_pixels <= 0 or outside == unclassified:
        raise ValueError("无法确定有效的岩心像元")
    csv = pd.read_csv(StringIO(read_text(csv_path)), dtype=str, keep_default_na=False)
    if "主判点数" in csv.columns:
        # 新版 CSV 不再重复钻孔身份；类别行只使用主判字段，页尾有效岩心作为分母。
        columns = ["类别码", "矿物或类别", "主判点数", "主判面积比例(%)"]
        core_row = _only(csv.loc[(csv["类别码"] == "") & (csv["矿物或类别"] == "有效岩心"),
                                 "主判点数"].tolist(), "CSV 有效岩心汇总")
        core_total = int(core_row)
        if core_total != core_pixels:
            raise ValueError("CSV 有效岩心汇总与 DAT 不一致")
        rows = ((code, name, pixels, core_total, percentage)
                for code, name, pixels, percentage in csv.loc[csv["类别码"] != "", columns]
                .itertuples(index=False, name=None))
    else:
        # 保留旧版逐行孔号、箱号和深度核验。
        for hole, box, depth in csv[["孔号", "箱号", "深度"]].itertuples(index=False, name=None):
            if (hole.strip(), box.strip(), *parse_depth(depth)) != identity:
                raise ValueError("CSV 与 TXT 的孔号、箱号或深度区间不一致")
        columns = ["类别码", "矿物类别", "像元数", "岩心像元数", "面积占比_pct"]
        rows = csv[columns].itertuples(index=False, name=None)
    seen = set()
    minerals = []
    for code_text, name, pixels, denominator, percentage in rows:
        code = int(code_text)
        name = name.strip()
        if code in seen or code not in classes or not name or names.get(code, name) != name:
            raise ValueError(f"CSV 类别 {code} 重复或与 TXT/HDR 定义不一致")
        seen.add(code)
        count = counts.get(code, 0)
        if int(pixels) != count or int(denominator) != core_pixels:
            raise ValueError(f"类别 {code} 的 CSV 像元数或岩心分母与 DAT 不一致")
        if code == outside:
            continue
        reported_area = Decimal(percentage)
        area = Decimal(count) * 100 / core_pixels
        # 使用 CSV 给出的精度计算半个末位单位的舍入容差。
        if not reported_area.is_finite() or not 0 <= reported_area <= 100:
            raise ValueError(f"类别 {code} 的 CSV 面积占比无效")
        rounding = Decimal("0.5").scaleb(min(reported_area.as_tuple().exponent, 0))
        if abs(reported_area - area) > rounding + Decimal("1e-20"):
            raise ValueError(f"类别 {code} 的 CSV 面积占比与 DAT 不一致")
        if code != unclassified:
            minerals.append(MineralCount(code, name, classes[code].name, count, area))
    if classes.keys() - {outside} - seen:
        raise ValueError("CSV 缺少 HDR 定义的岩心类别")
    return core_pixels, counts.get(unclassified, 0), sorted(minerals, key=lambda item: item.class_code)


def parse_analysis(directory: Path, root: Path) -> ParsedAnalysis:
    """解析集中数据目录下的一组数据，文件索引保留项目相对路径。"""
    root, directory = root.resolve(), directory.resolve()
    if directory.parent != root / DATA_DIRECTORY:
        raise ValueError(f"待导入目录须直接位于 {DATA_DIRECTORY} 下")
    interpreted = directory / INTERPRETED_DIR
    if interpreted.resolve() != interpreted:
        raise ValueError("解译子目录须位于对应的数据目录中")
    note = _only(
        [path for path in directory.iterdir() if path.is_file() and path.suffix.lower() == ".txt"],
        "数据说明 TXT",
    )
    if note.resolve() != note:
        raise ValueError("数据说明须位于对应的数据目录中")
    lines = [line.strip() for line in read_text(note).splitlines() if line.strip()]
    identity = re.fullmatch(
        r"(.+?)\s*[(（]([^()（）]+)[)）]\s*(\S+)\s*箱\s*(?:标称深度\s*[:：]?\s*)?(.+)",
        lines[0] if lines else "",
    )
    version = re.search(r"^解译版本(?:[^\S\n]*[:：][^\S\n]*|[^\S\n]+)(.+)$", "\n".join(lines), re.MULTILINE)
    if identity is None:
        raise ValueError("TXT 缺少可识别的钻孔、箱号或深度")
    analysis_version = version.group(1).strip() if version else DEFAULT_ANALYSIS_VERSION
    name, code, box, depth = (item.strip() for item in identity.groups())
    depth_from, depth_to = parse_depth(depth)
    class_line = next((line for line in lines if re.match(r"类别码\s*[:：]", line)), "")
    names = {int(key): label.strip() for key, label in re.findall(r"(\d+)\s+([^，,。；;]+)", class_line)}

    files = _analysis_files(interpreted)
    if any(path.resolve() != path for path in files.values()):
        raise ValueError("原始解译文件须位于对应的解译子目录中")
    matrix, classes = read_classification(files["HDR"], files["DAT"])
    core_pixels, unclassified, minerals = _read_statistics(
        files["CSV"], matrix, classes, names, (code, box, depth_from, depth_to),
    )
    with Image.open(files["RGB"]) as image:
        overlay_size = image.size
        image.verify()
    height, width = matrix.shape
    return ParsedAnalysis(
        name, code, box, depth_from, depth_to, analysis_version, width, height,
        core_pixels, unclassified, directory.relative_to(root).as_posix(),
        overlay_size, minerals, [_file_info(root, path, kind) for kind, path in files.items()],
    )

