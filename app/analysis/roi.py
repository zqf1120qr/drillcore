import numpy as np


def region_statistics(matrix, classes, shape, points):
    """将原始图像边界坐标转换为像元中心掩膜，再按类别计数。"""
    vertices = np.asarray(points)
    height, width = matrix.shape
    if np.any(vertices < 0) or np.any(vertices > [width, height]):
        raise ValueError("选区顶点超出分类图范围")
    left, top = vertices.min(axis=0)
    right, bottom = vertices.max(axis=0)
    if left == right or top == bottom:
        raise ValueError("选区需要覆盖二维区域")
    # 整数表示像元边界，半整数为像元中心。边界上的中心也纳入统计。
    x0, y0 = np.ceil([left - .5, top - .5]).astype(int).clip(min=0)
    x1, y1 = (np.floor([right - .5, bottom - .5]).astype(int) + 1).clip(max=[width, height])
    pixels = matrix[y0:y1, x0:x1]
    if shape == "polygon":
        y, x = np.ogrid[y0:y1, x0:x1]
        x, y = x + .5, y + .5
        inside = np.zeros(pixels.shape, dtype=bool)
        boundary = np.zeros_like(inside)
        for (ax, ay), (bx, by) in zip(vertices, np.roll(vertices, -1, axis=0)):
            dx, dy = bx - ax, by - ay
            if dx == 0 and dy == 0:
                continue
            on_line = np.abs((x - ax) * dy - (y - ay) * dx) <= 1e-9 * max(abs(dx), abs(dy))
            boundary |= on_line & (x >= min(ax, bx)) & (x <= max(ax, bx)) & (y >= min(ay, by)) & (y <= max(ay, by))
            if dy:
                inside ^= ((ay > y) != (by > y)) & (x < ax + (y - ay) * dx / dy)
        pixels = pixels[inside | boundary]
    counts = np.bincount(pixels.ravel().astype(np.int64), minlength=len(classes))
    outside = sum(int(counts[item["code"]]) for item in classes if item["role"] == "outside")
    unclassified = sum(int(counts[item["code"]]) for item in classes if item["role"] == "unclassified")
    core = pixels.size - outside
    return {
        "shape": shape, "total_pixels": pixels.size, "core_pixels": core, "outside_pixels": outside,
        "unclassified_pixels": unclassified, "unclassified_pct": unclassified * 100 / core if core else None,
        "statistics": [
            {"class_code": entry["code"], "mineral_name": entry["name"], "role": entry["role"],
             "pixel_count": int(counts[entry["code"]]),
             "area_pct": int(counts[entry["code"]]) * 100 / core if core else None}
            for entry in classes if entry["role"] != "outside"
        ],
    }

