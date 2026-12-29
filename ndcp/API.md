# 系统D（全国数字岩心平台）数据模块 · 接口说明

本模块把全国数字岩心平台 2.0 的公开数据采集、入库（PostgreSQL schema `ndcp`），并以 `/api/ndcp/*` 提供只读接口 + Vue 3 可视化页面。

## 目录

```
ndcp/
  .env / .env.example        # 沿用 drillcore 的 DB_* 变量 + NDCP_* 配置
  app/
    main.py                  # FastAPI 入口
    config.py                # .env 查找：ndcp/.env → ../.env → ../drillcore/.env
    database.py              # SQLAlchemy（postgresql+psycopg，client_encoding=utf8）
    ndcp/
      models.py              # catalog / core / core_detail / yanxin / admin_stat / thematic / crawl_log
      repository.py          # 只读查询（图表与统计由 PostgreSQL 实时聚合）
      samples.py             # 平台原始响应样例（精简内嵌，供 /raw/{name}）
      api.py                 # /api/ndcp 路由
  frontend/                  # Vue 3 + Vite + Element Plus + ECharts
  scripts/                   # 采集 / 入库 / 离线构建脚本（生成物写入 data/，该目录不入库）
    crawl_full.py            # 全量采集（匿名公开接口）
    resume_details.py        # 续采缺失详情
    fix_provinces.py         # 回填省份字段
    build_fts.py             # SQLite FTS 索引（离线快照用）
    build_full_data.py       # 离线快照（旧版，运行时不再需要）
    ingest_pg.py             # 全量导入 PostgreSQL schema ndcp
  requirements.txt
```

> 运行时不需要 `data/` 目录：业务数据全部来自 PostgreSQL schema `ndcp`，总览图表由 `/api/ndcp/charts` 实时聚合，原始响应样例内嵌在 `app/ndcp/samples.py`。`data/` 仅为采集/离线脚本的本地中间产物，已在 `.gitignore` 中排除。

## 运行（独立）

```powershell
# 后端（默认读取 ndcp/.env，端口 8124）
cd ndcp
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8124

# 前端（端口 5174，/api 代理到 8124）
cd frontend
npm install
npm run dev
```

- 前端：http://127.0.0.1:5174/
- Swagger：http://127.0.0.1:8124/docs
- 代理目标可用 `VITE_API_TARGET=http://127.0.0.1:8000` 覆盖。

## 放入 drillcore 子目录

把整个 `ndcp/` 放到 `drillcore/ndcp/` 即可，代码无需改动：

- `.env` 查找顺序为 `ndcp/.env` → `../.env`（即 `drillcore/.env`）→ `../drillcore/.env`，可删除 `ndcp/.env` 直接复用 drillcore 配置。
- **方式 A（推荐，零侵入）**：`ndcp` 独立运行（8124 + 5174），与 drillcore 并列展示。
- **方式 B（合并为一个服务）**：在 `drillcore/app/main.py` 增加两行：

```python
try:
    from ndcp.app.ndcp.api import router as ndcp_router
    app.include_router(ndcp_router)
except ImportError:
    pass
```

  然后只运行 drillcore（8000），前端以 `VITE_API_TARGET=http://127.0.0.1:8000 npm run dev` 启动，或把 `frontend/src/views` 页面迁入 drillcore 前端路由。

## 数据表（PostgreSQL schema `ndcp`，由 `scripts/ingest_pg.py` 建立）

| 表 | 行数 | 说明 |
|---|---:|---|
| `catalog` | 1,208,344 | 全国钻孔目录（含 `search_text` 检索列 + pg_trgm GIN 索引） |
| `core` | 9,898 | 数字化岩心钻孔 |
| `core_detail` | 9,896 | 数字化岩心详情（`raw jsonb` 完整 70+ 字段） |
| `yanxin` | 9,816 | 岩心钻孔空间点 |
| `admin_stat` | 3,084 | 省 / 市 / 县三级统计 |
| `thematic` | 5 | 青藏高原专题标本 / 剖面 |
| `crawl_log` | 3,816 | 采集调用日志 |

## REST API

统一前缀 `/api/ndcp`。分页参数 `limit`（1–200，默认 50）、`offset`（默认 0）。参数无效返回 `422`，对象不存在返回 `404`。

### GET `/api/ndcp/summary` — 数据总量与采集元信息

```json
{
  "backend": "postgres",
  "counts": {
    "ndcp_catalog": 1208344, "ndcp_core": 9898, "ndcp_core_detail": 9896,
    "ndcp_yanxin": 9816, "ndcp_admin_stat": 3084, "ndcp_thematic": 5, "ndcp_crawl_log": 3816
  },
  "crawl": {
    "finished_at": "2026-12-29 09:34:20",
    "calls": 3816,
    "base_url": "https://ndcp.cgsi.cn/SWZX/onemap/prod-api",
    "auth": "anonymous",
    "scope": "全部匿名公开 JSON：…"
  }
}
```

`counts` 由 7 张表主键计数合成一条 SQL（带 300s 内存缓存）；`crawl` 的 `finished_at` / `calls` 取自 `crawl_log`。

### GET `/api/ndcp/charts` — 总览聚合数据

全部由 PostgreSQL 实时聚合（带 300s 内存缓存；首次约 2–3s，缓存命中约 80ms），返回：

| 字段 | 内容 |
|---|---|
| `counts` | 7 张表行数 |
| `provinces` | 省级统计（`admin_stat`，按 total 降序，34 条） |
| `depth_labels` / `depth_hist` | 钻孔深度 11 段分布（`catalog.zksd`） |
| `zklx` / `zklb` | 数字化岩心类型 Top12 / 岩心类别（`core_detail`） |
| `years` | 开孔年份（从 `core_detail.zkrq` 提取） |
| `grid_bins` | 0.5° 网格气泡 Top1500（`catalog`） |
| `yanxin` / `core_pts` | 地图采样点各 4000（`yanxin` / `core`） |
| `log_summary` | 按接口+状态的调用次数/行数/均耗时 |

供总览页 ECharts、SVG 地图及钻孔目录/数字化岩心页的省份下拉使用。

### GET `/api/ndcp/catalog` — 全国钻孔目录检索

| 查询参数 | 含义 |
|---|---|
| `q` | 孔号 / 项目 / 位置 / dataId 关键词（`search_text ILIKE %q%`） |
| `sheng` | 省级行政区全称，如 `四川省` |
| `zklx` | 钻孔类型（目录表该字段多为空，主要用 `q`、`sheng`） |
| `limit`, `offset` | 分页 |

```json
{
  "total": 563,
  "items": [
    {
      "data_id": "006f32f92abb4ea48b1011774407d5ed", "zkbh": "ZK3201", "zkmc": null,
      "xmmc": "福建省上杭县紫金山铜金矿区西北矿段铜矿勘探", "zklx": null, "zklb": null,
      "zksd": 345.6, "zkwz": null, "sheng": "福建省", "shi": null, "xian": null,
      "xzqhdm": null, "lon": 116.405, "lat": 25.185, "bgdwmc": null, "swdzldh": null,
      "kkgch": null, "zkrq": null, "xmid": null
    }
  ]
}
```

### GET `/api/ndcp/catalog/{data_id}` — 钻孔详情

依次查 `core_detail`（含 `raw` 完整 JSON）→ `core` → `catalog`。

```json
{
  "data_id": "0F6DC67874BB4F36B6E38A0AB38654B3", "zkbh": "ZK305", "zkmc": null,
  "xmmc": "福建省上杭紫金山铜金矿勘探", "zklx": "矿产勘查", "zklb": "Ⅰ类",
  "zksd": 573.65, "zkwz": null, "sheng": "福建省", "shi": "龙岩市", "xian": "上杭县",
  "lon": 116.405783, "lat": 25.185628, "bgdwmc": "...", "swdzldh": null,
  "kkgch": "220", "zkrq": "2012/6/20 0:00:00", "xmid": "...", "data_kind": "...",
  "zklll": 560.5, "data_extend": "geosite...", "raw": { "...": "完整 83 字段" }
}
```

### GET `/api/ndcp/core` — 数字化岩心列表

参数 `q`（孔号 / 项目）、`sheng`、`limit`、`offset`。返回字段：`data_id, zkbh, zkmc, xmmc, zklx, zklb, zksd, zkwz, sheng, shi, xian, lon, lat, bgdwmc, kkgch, zkrq`。

```json
{ "total": 333, "items": [{ "data_id": "00a2...", "zkbh": "ZK905", "xmmc": "四川省南江县尖山铜矿、石墨矿勘探", "zksd": 420.5, "sheng": "四川省", "zklb": "Ⅰ类" }] }
```

### GET `/api/ndcp/admin` — 行政统计

`level` ∈ `省 | 市 | 县`（默认 `省`），`q` 名称关键词，`limit` 1–1000。

```json
[{ "level": "市", "name": "上海市", "total": 67812, "lon": 121.373237, "lat": 31.273094, "abbr": "上海" }]
```

### GET `/api/ndcp/logs` — 采集调用日志

`limit`（1–500）。返回 `name, method, url, status, rows, ms, err, at`。

### GET `/api/ndcp/raw/{name}` — 平台原始响应样例

`name` ∈ `prov_stat | shi_stat | specimen | profile`，返回内嵌在 `app/ndcp/samples.py` 的精简样例（`shi_stat` 的 `data` 仅保留 3 条）；`yanxin` 大样例（1.8 MB）已移除。

## 数据说明

- 平台“钻孔目录”总量 1,208,353，已入库 1,208,344（99.999%）；“数字化岩心”9,899，已入库 9,898。
- 目录/岩心接口未返回省份，`sheng` 由 `scripts/fix_provinces.py` 回填（岩心优先取详情表 `sheng`，其余按项目名称匹配省级行政区名），目录覆盖 899,827 / 1,208,344。
- 数据库为 `SQL_ASCII`，连接串已强制 `client_encoding=utf8`。
- 仅匿名公开接口，不登录、不绕过验证码；采集间隔 0.05s、4 线程。
- 采集/离线脚本默认读写 `ndcp/data/`（已 `.gitignore`，运行时不需要）；如需指向旧数据目录，设置 `NDCP_DATA_DIR`（相对 `ndcp/` 或绝对路径），例如 `NDCP_DATA_DIR=../调研/system_d python scripts/ingest_pg.py`。
