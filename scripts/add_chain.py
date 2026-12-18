"""Merge hand-researched upstream/downstream into supply_chain.json.

Usage: python scripts/add_chain.py entries.json
entries.json: {"2330": {"upstream": [{"segment": "矽晶圓", "codes": ["6488"]}], "downstream": [...]}}
Codes must exist in intros.json; segments with no valid code are dropped.
"""
import json, sys

intros = json.load(open("intros.json"))
entries = json.load(open(sys.argv[1]))
try:
    chains = json.load(open("supply_chain.json"))
except FileNotFoundError:
    chains = {}
for code, e in entries.items():
    assert code in intros, code
    for side in ("upstream", "downstream"):
        groups = []
        for g in e.get(side, []):
            codes = [c for c in g["codes"] if c in intros and c != code]
            bad = set(g["codes"]) - set(codes)
            if bad:
                print(f"{code} {g['segment']}: dropped {sorted(bad)}")
            if codes:
                groups.append({"segment": g["segment"], "codes": codes})
        if groups:
            chains.setdefault(code, {})[side] = groups
with open("supply_chain.json", "w") as f:
    json.dump(chains, f, ensure_ascii=False, indent=1, sort_keys=True)
print(len(chains), "entries;", sum(1 for v in chains.values() if "upstream" in v or "downstream" in v), "with chains")
