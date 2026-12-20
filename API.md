# DrillCore 接口说明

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

## 第二阶段 · 钻孔可视化

### 启动前后端

在项目根目录启动 FastAPI：

```powershell
conda activate drillcore
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另开终端启动前端。当前项目使用支持 Vite 7 的 Node.js（20.19+ 或 22.12+，本地验收使用 24.14），Vite 将 `/api` 代理到上述后端地址。

```powershell
cd frontend
npm ci
npm run dev
```

打开 [数字岩心平台](http://127.0.0.1:5173)。执行 `npm run build` 生成 `frontend/dist`，可用 `npm run preview` 在本机验收构建产物。

### 页面操作

- 总览按钻孔聚合和分页。扫描长度为每个钻孔的扫描深度区间并集之和，区间相接可合并。展开钻孔可查看当前筛选命中的解译记录，打开详情时继承记录筛选。
- 详情可切换 RGB、分类及并排模式。滚轮缩放，拖动平移，点击像元可锁定或解除锁定。点击图例、统计图或使用矿物选择器可联动高亮。左侧记录筛选为空时清空查看区域。
- 分布剖面按原始图像行展示。点击分类图后，剖面标记对应行。分类面积比例的分母包括未定类像元并排除岩心范围外像元。没有岩心像元的行留空。
- RGB 叠加图可独立浏览。跨图联动需文件尺寸与分类图一致，并且数据说明中有独立的 `RGB叠加图与分类栅格逐像元对齐` 声明。当前数据的 RGB 配准、原行与真实钻孔深度的对应关系及可用反射率光谱待核验。

### 新增 REST API

以下接口的统一前缀为 `/api/visualization`。深度为 m，类别码取自 ENVI 色表。原始 RGB 和解译文件继续使用 `GET /api/files/{file_id}`。

| 方法与路径 | 参数 | 响应 |
| --- | --- | --- |
| `GET /summary` | 无 | `borehole_count`、`analysis_count`、`mineral_count`、`scanned_length` 与来源数组 `source_scopes` |
| `GET /boreholes` | 支持 `keyword`、`source_scope`、`box_code`、`depth_from`、`depth_to`、`mineral_id`、`min_area_pct`、`sort`、`order`、`offset`、`limit` | `borehole_count` 为匹配钻孔总数，`analysis_count` 为匹配解译总数。`items` 为当前页钻孔，含 `borehole_id`、`borehole_name`、`borehole_code`、`source_scope`、`analysis_count`、`match_count`、`intervals` |
| `GET /boreholes/{borehole_id}/analyses` | 箱号、深度、矿物和面积占比筛选，支持 `offset`、`limit` 及可选的 `locate_id` | `match_count` 为当前筛选的记录总数，`analysis_count` 为该钻孔记录总数，`offset` 为实际偏移，`items` 含记录 ID、箱号、深度和版本。选择矿物时额外返回该项的 `mineral_name` 和 `area_pct` |
| `GET /analyses/{analysis_id}/raster` | 解译 ID | `width`、`height`、矩阵 `dtype`、`classes`（`code`、`name`、`envi_name`、`rgb`、`role`）、RGB 资源及尺寸 `rgb`、配准状态 `aligned`、ENVI 分类参数 `parameters` |
| `GET /analyses/{analysis_id}/matrix` | 解译 ID | `application/octet-stream`。零起始行列顺序，无额外文件头。按色表选择 `uint8`、小端 `uint16` 或小端 `uint32`，以 `/raster` 给出的尺寸及类型解码 |
| `GET /analyses/{analysis_id}/profile` | 解译 ID | `codes` 为各列的类别码，`core_pixels` 为各行岩心像元数，`rows` 为 0～100 的占比矩阵。无岩心像元的行为 `null` |

`keyword` 对钻孔名称或编号做字面关键词匹配。仅端点相接的深度区间不匹配。面积占比阈值要求先选目标矿物，且矿物必须实际检出。分页默认 `offset=0&limit=50`，单页最大 200。总览排序键为 `borehole_name`、`borehole_code`、`source_scope`、`analysis_count`、`first_depth` 或 `match_count`，默认按钻孔名称升序，`order` 可取 `asc` 或 `desc`。`locate_id` 在目标解译符合筛选时返回包含该记录的分页。分类角色取 `mineral`、`unclassified` 或 `outside`。

真实数据概况示例：

```json
{
  "borehole_count": 1,
  "analysis_count": 3,
  "mineral_count": 9,
  "scanned_length": 20.0,
  "source_scopes": ["DrillCore"]
}
```

## 第三阶段 · 扩展数据分析（v0.3.0）

在钻孔详情的矿物分类图中选择矩形或多边形。矩形通过拖动绘制，多边形通过依次点击顶点绘制。矩形松开鼠标立即统计，多边形双击或点击「完成选区」更新右侧信息和下方统计。绘制多边形时可撤销顶点，按 Esc 取消。滚轮可以缩放，选区工具启用时按住 Shift 拖动可平移。清除选区或切换解译记录会恢复整图统计。

在顶部打开「数据分析」，选择钻孔纵向分布、多岩心对比或相似岩心查询。纵向分布可切换紧凑拼接和真实深度比例，并将所选区段加入对比。多岩心对比至少选择两条记录，最多八条。相似查询另需指定参考记录。启动方式见「启动前后端」。

| 接口 | JSON 请求体 | 主要返回字段 |
| --- | --- | --- |
| `POST /api/analysis/analyses/{analysis_id}/roi` | `shape` 为 `rectangle` 或 `polygon`，`points` 为 `[column,row]` 数组。矩形传两个对角点，多边形传至少三个顶点 | `shape`、`total_pixels`、`core_pixels`、`outside_pixels`、`unclassified_pixels`、`unclassified_pct` 和 `statistics`。统计项包含 `class_code`、`mineral_name`、`role`、`pixel_count` 和 `area_pct` |
| `POST /api/analysis/boreholes/{borehole_id}/longitudinal` | 可选 `depth_from`、`depth_to`、`version`、`excluded_ids`。`threshold` 范围 0～1，默认 0.2 | `record_count`、`covered_length`、`missing_length`、`versions`、`segments`。区段包含 `kind`（`record`、`gap`、`conflict`）、`from`、`to`，有数据时包含 `records`。连续区段可包含 `transition`，给出前段 ID、差异度、阈值判定、不可比原因及前三项绝对百分点变化 |
| `POST /api/analysis/compare` | `analysis_ids` 含 2～8 个不同解译记录 ID | `records` 按请求顺序返回。`minerals` 按标准矿物 ID 对齐，`values` 与记录顺序对应 |
| `POST /api/analysis/similar` | `reference_id`、可选 `scope`（`all`、`same` 或 `borehole`）、`borehole_id`（指定钻孔时必填）、`depth_from`、`depth_to`、`limit`（1～100，默认 10） | `reference`、`candidate_count`、`comparable_count`、`incomparable_count`、`items`。每项包含 `record`、`similarity`、`reason`、`different_version` |

区域坐标从原始分类矩阵左上角的边界 `[0,0]` 起算。像元中心位于半整数坐标，落在选区边界上的中心计入统计。多边形内部按奇偶规则判定。岩心范围外像元从分母扣除，未定类仍计入分母。选区内无有效岩心时，各类占比为 `null`。

纵向查询使用严格区间重叠规则。显示范围按所选深度裁切，统计和差异仍按原解译记录计算。真实深度比例只用于区段和缺口的布局，图像保留原始宽高比。重叠区段须通过版本筛选或显式排除记录处理。只有实际端点连续、同版本且深度参考一致的区段才进入组成差异计算。

比较和相似查询均以标准矿物 ID 对齐，面积占比为 0～100，未定类单列。分析记录的 composition 各矿物项另包含 pixel_count（对应标准矿物的分类像元数），供详细对比查看。矿物已参与解译但未检出时保留 0，未参与解译或缺失时为 `null`。Bray–Curtis 差异度为 `sum(abs(x-y)) / sum(x+y)`，相似度为 `1-D`，两者范围均为 0～1。只有目标矿物集合相同且双方具有有效非零组成时才计算。相似查询排除参考记录，按相似度降序排列，不可比项以 `null` 排在后面。未定类达到 50% 时提示数据质量，不同解译版本提示方法可比性待核验。
