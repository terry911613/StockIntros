#!/usr/bin/env python3
"""手動加入法說會營收比重(標記 verified,年報腳本重跑不會覆蓋)。
用法:add_verified.py entries.json
entries.json: {"2317": {"year": 2026, "source": "...", "items": [["雲端網路產品", 54], ...]}}
"""
import json, sys
p = "revenue_mix.json"
d = json.load(open(p))
for code, e in json.load(open(sys.argv[1])).items():
    total = sum(v for _, v in e["items"])
    if abs(total - 100) > 1.5:
        print(f"WARN {code}: 合計 {total}")
    d[code] = {"year": e["year"], "source": e["source"], "verified": True,
               "items": [{"item": k, "percent": v} for k, v in e["items"]]}
json.dump(dict(sorted(d.items())), open(p, "w"), ensure_ascii=False, indent=2)
print("total entries", len(d))
