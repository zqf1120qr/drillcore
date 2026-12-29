# -*- coding: utf-8 -*-
"""补齐 catalog / core 的省份字段（平台接口未返回 sheng）。

规则：
  1) 数字化岩心优先取 core_detail.sheng（权威值）
  2) 其余按项目名称 xmmc 中的省级行政区名匹配
  3) 未匹配保留 NULL（页面显示“未标注”）
"""
import os
import sqlite3
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_d = Path(os.getenv("NDCP_DATA_DIR", "data"))
DB = (_d if _d.is_absolute() else HERE.parent / _d).resolve() / "ndcp_full.db"


def main():
    con = sqlite3.connect(DB)
    t0 = time.time()
    provs = [r[0] for r in con.execute("SELECT name FROM ndcp_admin_stat WHERE level='省'")]
    mapping = []
    for p in provs:
        short = (p.replace("特别行政区", "").replace("自治区", "").replace("省", "").replace("市", ""))
        if len(short) >= 2:
            mapping.append((short, p))
    # 长名优先
    mapping.sort(key=lambda x: -len(x[0]))
    case = "CASE " + " ".join(f"WHEN xmmc LIKE '%{s}%' THEN '{p}'" for s, p in mapping) + " ELSE NULL END"

    con.execute(f"UPDATE ndcp_catalog SET sheng = {case} WHERE sheng IS NULL")
    con.commit()
    print("catalog updated", round(time.time() - t0, 1), "s", flush=True)

    con.execute("""UPDATE ndcp_core SET sheng = (
        SELECT d.sheng FROM ndcp_core_detail d WHERE d.data_id = ndcp_core.data_id AND d.sheng IS NOT NULL
    )""")
    con.execute(f"UPDATE ndcp_core SET sheng = {case} WHERE sheng IS NULL")
    con.commit()

    for t in ["ndcp_catalog", "ndcp_core"]:
        print(t, "非空省份", con.execute(f"SELECT COUNT(sheng) FROM {t}").fetchone()[0],
              "/", con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    print("top", con.execute("SELECT sheng,COUNT(*) FROM ndcp_catalog GROUP BY sheng ORDER BY 2 DESC LIMIT 6").fetchall())
    con.close()


if __name__ == "__main__":
    main()
