# DrillCore 第一阶段接口说明

## 运行

在项目根目录执行下列命令。沿用本机已有的 `drillcore` Conda 环境、PostgreSQL 服务及项目根目录的 `.env`。连接配置包括 `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER`、`DB_PASSWORD`。同名的进程环境变量优先于 `.env`。

```powershell
conda activate drillcore
alembic upgrade head
python -m app.data_management.importer
uvicorn app.main:app --reload
```

Swagger UI 位于 [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)。初始迁移为 `0001`。

### 批量导入

```powershell
python -m app.data_management.importer
python -m app.data_management.importer --directory "解译后数据/茶洛深2孔_1112箱_24–30m_解译后数据"
python -m app.data_management.importer --source-scope "采集批次A"
```

- 省略 `--directory` 时，扫描项目内 `解译后数据/` 下各个包含 `02_解译后` 的数据目录。单组导入可传入目录名、项目相对路径或绝对路径。
- `--source-scope` 默认为 `DrillCore`。同一个来源范围中的原始孔号对应同一个本地钻孔；更改来源范围会使用另一组钻孔身份。
- 每个目录独立提交。身份、版本及四类文件的 SHA256 相同时，路径有变则更新索引并保留原 ID，路径相同则跳过。同身份同版本的文件内容有变化时报告冲突。不同版本可独立入库。命令输出新增、更新路径、跳过和失败计数，有失败或未找到可扫描目录时返回退出码 `1`。

## REST API

以下响应取自三个真实样例；数组示例可节选一条元素。JSON 中的深度单位为 m，面积比例采用 `0～100`。无匹配的列表返回 `[]`。指定对象或原始文件无法读取时返回 HTTP `404`；参数值无效时返回 `422`。

### 钻孔列表

`GET /api/boreholes` 无请求参数，按本地 ID 返回钻孔数组。对象包含本地 ID、原始孔号及名称、来源范围、外部 ID 与核验状态。

```json
[
  {
    "borehole_id": 1,
    "borehole_code": "DZ-CL-S-02",
    "borehole_name": "茶洛深2孔",
    "source_scope": "DrillCore",
    "external_borehole_id": null,
    "verification_status": "unverified"
  }
]
```

### 钻孔详情

`GET /api/boreholes/{borehole_id}` 的路径参数是本地钻孔 ID。以下为 `GET /api/boreholes/1` 的响应。

```json
{
  "borehole_id": 1,
  "borehole_code": "DZ-CL-S-02",
  "borehole_name": "茶洛深2孔",
  "source_scope": "DrillCore",
  "external_borehole_id": null,
  "verification_status": "unverified"
}
```

### 解译列表

`GET /api/analyses` 返回包含钻孔信息和来源的解译记录数组。按 `analysis_id` 升序排列。

| 查询参数 | 含义 |
| --- | --- |
| `borehole_id` | 本地钻孔 ID，正整数 |
| `borehole_code` | 原始孔号，精确匹配 |
| `box_code` | 原始箱号，按字符串精确匹配 |
| `depth_from` | 区间起点，记录的终点必须大于该值 |
| `depth_to` | 区间终点，记录的起点必须小于该值 |
| `mineral_id` | 标准矿物 ID，正整数 |
| `mineral_name` | 中文标准名称，精确匹配 |
| `min_area_pct` | 最低分类面积比例，含阈值，范围 0～100 |
| `offset` | 分页偏移量，默认 0 |
| `limit` | 返回数量，默认 50，范围 1～200 |

各条件可组合。深度区间只在一个端点相接时不匹配；两个深度参数均提供时，起点须小于终点。只要使用任一矿物条件，所有矿物条件均应用于同一条正像元统计记录。

请求示例为 `GET /api/analyses?borehole_code=DZ-CL-S-02&depth_from=24&depth_to=36&mineral_name=石英&min_area_pct=40`。响应包含区间、栅格宽高、岩心及未定类像元、版本、项目相对目录和入库时间。岩心像元数包含未定类像元，排除岩心范围外像元。深度基准未知时返回 `null`。

```json
[
  {
    "analysis_id": 1,
    "borehole_id": 1,
    "borehole_code": "DZ-CL-S-02",
    "borehole_name": "茶洛深2孔",
    "source_scope": "DrillCore",
    "box_code": "1112",
    "depth_from": 24,
    "depth_to": 30,
    "depth_reference": null,
    "image_width": 384,
    "image_height": 789,
    "core_pixels": 137522,
    "unclassified_pixels": 49536,
    "analysis_version": "2026-12-01 三箱调整版",
    "source_path": "解译后数据/茶洛深2孔_1112箱_24–30m_解译后数据",
    "created_at": "2026-12-14T22:41:45.996464+08:00"
  }
]
```

### 解译详情

`GET /api/analyses/{analysis_id}` 的路径参数是解译 ID。以下为 `GET /api/analyses/1` 的响应。

```json
{
  "analysis_id": 1,
  "borehole_id": 1,
  "borehole_code": "DZ-CL-S-02",
  "borehole_name": "茶洛深2孔",
  "source_scope": "DrillCore",
  "box_code": "1112",
  "depth_from": 24,
  "depth_to": 30,
  "depth_reference": null,
  "image_width": 384,
  "image_height": 789,
  "core_pixels": 137522,
  "unclassified_pixels": 49536,
  "analysis_version": "2026-12-01 三箱调整版",
  "source_path": "解译后数据/茶洛深2孔_1112箱_24–30m_解译后数据",
  "created_at": "2026-12-14T22:41:45.996464+08:00"
}
```

### 解译矿物统计

`GET /api/analyses/{analysis_id}/minerals` 的路径参数是解译 ID。返回按原始类别码排列的统计数组，包括零像元的目标矿物。每条统计同时提供标准矿物 ID、名称和原始类别码。面积比例由矿物分类像元除以岩心区域像元数后乘以 100，含义为扫描表面的分类面积比例。

以下为 `GET /api/analyses/1/minerals` 的响应节选。

```json
[
  {
    "statistics_id": 3,
    "analysis_id": 1,
    "mineral_id": 3,
    "mineral_name": "石英",
    "english_name": "Quartz",
    "class_code": 1,
    "pixel_count": 63415,
    "area_pct": 46.11262198048312
  }
]
```

### 解译文件列表

`GET /api/analyses/{analysis_id}/files` 的路径参数是解译 ID。返回文件 ID、所属记录、类型、文件名、项目相对路径、字节大小和 SHA256。DAT 和 HDR 依文件名配套。

以下为 `GET /api/analyses/1/files` 的响应节选。

```json
[
  {
    "file_id": 1,
    "analysis_id": 1,
    "file_type": "DAT",
    "file_name": "矿物分类.dat",
    "file_path": "解译后数据/茶洛深2孔_1112箱_24–30m_解译后数据/02_解译后/矿物分类.dat",
    "file_size": 302976,
    "file_hash": "be75c8b82ac58f62211b2404b97ff1367806452b4464afb79a64962d13761bfd"
  }
]
```

### 下载原始文件

`GET /api/files/{file_id}` 的路径参数是文件 ID。成功时以附件返回原始字节，文件解析限制于数据库索引关联的 `02_解译后` 目录。

实际示例 `GET /api/files/1` 返回 HTTP `200`、文件名 `矿物分类.dat` 和 302976 字节的原始栅格。可对照上面的文件 SHA256 校验下载内容。

### 矿物字典

`GET /api/minerals` 无请求参数，按标准矿物 ID 返回矿物数组。中文名来自 CSV，英文名来自 HDR。未初始化的同义词、矿物类别和描述为 `null`。

```json
[
  {
    "mineral_id": 3,
    "mineral_name": "石英",
    "english_name": "Quartz",
    "synonyms": null,
    "mineral_category": null,
    "description": null,
    "knowledge_source": "矿物面积统计 CSV / ENVI HDR"
  }
]
```

## Python 复用接口

### `app/data_management/parser.py`

| 函数 | 参数 | 返回 |
| --- | --- | --- |
| `read_classification(hdr_path, dat_path=None)` | `Path` 类型的 HDR 和可选同目录同名 DAT，默认使用 `.dat` 后缀 | `(matrix, classes)`，二维 NumPy 整数数组和 `dict[int, ClassInfo]`。矩阵以 `[行, 列]` 取分类码，坐标从 0 开始 |
| `read_class_map(hdr_path)` | HDR 的 `Path` | `dict[int, ClassInfo]`。每项的 `name` 为 ENVI 类别名，`color` 为 RGB 三元组 |
| `parse_analysis(directory, root)` | 解译数据目录与项目根目录的 `Path` | `ParsedAnalysis`，含钻孔、箱号、深度、版本、分类栅格尺寸、像元统计、叠加图尺寸 `overlay_size`（宽、高）及文件索引 |

### `app/data_management/repository.py`

函数的第一个参数 `session` 为 SQLAlchemy 会话。`AnalysisFilters` 来自同目录的 `schemas.py`。

| 函数 | 其余参数 | 返回 |
| --- | --- | --- |
| `list_boreholes` | 无 | `Borehole` 对象序列 |
| `get_borehole` | `borehole_id: int` | `Borehole` 或 `None` |
| `list_analyses` | `filters: AnalysisFilters` | 含解译和钻孔来源字段的行映射序列 |
| `get_analysis` | `analysis_id: int` | 含解译和钻孔来源字段的行映射或 `None` |
| `list_statistics` | `analysis_id: int` | 含矿物名称和统计字段的行映射序列 |
| `list_files` | `analysis_id: int` | `AnalysisFile` 对象序列 |
| `get_file` | `file_id: int` | `AnalysisFile` 或 `None` |
| `resolve_file_path` | `file: AnalysisFile` | 通过目录和文件类型检查的绝对 `Path` 或 `None` |
| `list_minerals` | 无 | `Mineral` 对象序列 |

## 数据库关联

| 业务表 | 标识及关系 | 字段及数据来源 |
| --- | --- | --- |
| `borehole_index` | 主键 `borehole_id`，`(source_scope, borehole_code)` 唯一 | TXT 的原始孔号与名称，导入参数的来源范围，以及外部钻孔映射字段 |
| `hyperspectral_analysis` | 主键 `analysis_id`，`borehole_id` 指向钻孔 | TXT 和 CSV 确认箱号与深度，TXT 提供版本，HDR 和 DAT 提供栅格尺寸与像元统计。保存原始目录和入库时间 |
| `mineral_dictionary` | 主键 `mineral_id`，标准中文名唯一 | CSV 和 HDR 提供中文与英文名，预留同义词、类别、描述与知识来源 |
| `mineral_statistics` | 主键 `statistics_id`，`analysis_id` 指向解译记录，`mineral_id` 指向矿物字典 | CSV、HDR 和 DAT 交叉校验原始类别、像元数和面积比例 |
| `analysis_file` | 主键 `file_id`，`analysis_id` 指向解译记录 | 从现有文件取得类型、名称、相对路径、尺寸（字节）及 SHA256 |

甲方钻孔身份核验后，可在 `borehole_index` 对应记录上填入 `external_borehole_id`，并按集成约定更新 `verification_status`。现阶段外部 ID 为 `null`，状态为 `unverified`。关联数据继续使用稳定的本地 `borehole_id`，需要跨系统匹配时结合来源范围与深度基准。

