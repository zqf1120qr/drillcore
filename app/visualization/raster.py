import re

import numpy as np
from PIL import Image
from spectral.io import envi

from app.data_management import repository
from app.data_management.parser import read_classification, read_text


def load_raster(session, analysis_id):
    """复用第一阶段的文件索引路径保护和 ENVI 读取函数。"""
    analysis = repository.get_analysis(session, analysis_id)
    if analysis is None:
        raise FileNotFoundError("解译记录不存在")
    files = {file.file_type: file for file in repository.list_files(session, analysis_id)}
    paths = {kind: repository.resolve_file_path(session, files[kind])
             for kind in ("HDR", "DAT", "RGB") if kind in files}
    if not paths.get("HDR") or not paths.get("DAT"):
        raise FileNotFoundError("分类文件不存在或不可访问")
    matrix, class_map = read_classification(paths["HDR"], paths["DAT"])
    return analysis, matrix, class_map, paths, files


def wire_dtype(class_map):
    """类别码为 ENVI 色表索引，按色表最大索引选择最小无损整数类型。"""
    max_code = max(class_map)
    if max_code <= np.iinfo(np.uint8).max:
        return "uint8", np.dtype("u1")
    if max_code <= np.iinfo(np.uint16).max:
        return "uint16", np.dtype("<u2")
    return "uint32", np.dtype("<u4")


def raster_metadata(session, analysis_id):
    _, matrix, class_map, paths, files = load_raster(session, analysis_id)
    header = envi.read_envi_header(str(paths["HDR"]))
    minerals = {row["class_code"]: row["mineral_name"] for row in repository.list_statistics(session, analysis_id)}
    source = paths["HDR"].parent.parent
    class_note = {}
    alignment_declared = False
    for note in source.glob("*.txt"):
        if note.resolve() != note:
            continue
        contents = read_text(note)
        legend = re.search(r"^类别码\s*[:：]\s*(.+)$", contents, re.MULTILINE)
        if legend:
            class_note = {int(code): label.strip() for code, label in re.findall(
                r"(\d+)\s+([^，,。；;]+)", legend.group(1),
            )}
        # 只有数据说明明确声明像元配准且尺寸匹配时才启用 RGB 联动。
        alignment_declared |= bool(re.search(
            r"^(?:RGB叠加图|矿物叠加(?:RGB)?图)与(?:分类栅格|矿物分类图)逐像元对齐[。.]?\s*$",
            contents, re.MULTILINE,
        ))
    classes = []
    for code, info in class_map.items():
        translated = class_note.get(code)
        if info.name.casefold() == "outside core" or translated == "岩心范围外":
            role, name = "outside", "岩心范围外"
        elif info.name.casefold() == "unclassified" or translated == "未定类":
            role, name = "unclassified", "未定类"
        else:
            role, name = "mineral", minerals.get(code, translated or info.name)
        classes.append({"code": code, "name": name, "envi_name": info.name, "rgb": info.color, "role": role})
    rgb = None
    if paths.get("RGB"):
        try:
            with Image.open(paths["RGB"]) as image:
                rgb = {"file_id": files["RGB"].file_id, "width": image.width, "height": image.height}
        except OSError:
            pass
    return {
        "width": matrix.shape[1], "height": matrix.shape[0], "dtype": wire_dtype(class_map)[0],
        "classes": classes, "rgb": rgb,
        "aligned": bool(alignment_declared and rgb and (rgb["height"], rgb["width"]) == matrix.shape),
        "parameters": {
            key: header[key] for key in (
                "file type", "samples", "lines", "bands", "data type", "interleave",
                "byte order", "header offset", "classes", "data ignore value",
            ) if key in header
        },
    }, matrix


def row_profile(matrix, classes):
    """按原始图像行累计分类比例，空岩心行使用 null。"""
    codes = [entry["code"] for entry in classes if entry["role"] != "outside"]
    if not any(entry["role"] == "outside" for entry in classes):
        raise ValueError("分类定义缺少岩心范围外类别")
    # 每个像元只累计一次，无需按类别重复扫描完整栅格。
    class_count = len(classes)
    shifted = matrix.astype(np.int64) + np.arange(matrix.shape[0], dtype=np.int64)[:, None] * class_count
    counts = np.bincount(shifted.ravel(), minlength=matrix.shape[0] * class_count)
    inside_counts = counts.reshape(matrix.shape[0], class_count)[:, codes]
    totals = inside_counts.sum(axis=1)
    fractions = np.zeros_like(inside_counts, dtype=np.float64)
    np.divide(inside_counts * 100, totals[:, None], out=fractions, where=totals[:, None] != 0)
    return {"codes": codes, "core_pixels": totals.tolist(),
            "rows": [row if total else None for row, total in zip(fractions.tolist(), totals)]}

