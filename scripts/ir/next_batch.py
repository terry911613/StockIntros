#!/usr/bin/env python3
"""列出下一批要人工讀的 snip(市值由大到小,跳過已 verified 與已讀過的)。
用法: next_batch.py [N=12]   已讀名單存在 seen.txt(每行一個代號,讀完請加進去)
"""
import json, os, sys
n = int(sys.argv[1]) if len(sys.argv) > 1 else 12
mix = json.load(open("../../revenue_mix.json"))
seen = set(open("seen.txt").read().split()) if os.path.exists("seen.txt") else set()
todo = [c for c in json.load(open("mc.json"))["rank"]
        if os.path.exists(f"snip/{c}.txt") and c not in seen
        and not mix.get(c, {}).get("verified") and "####" in open(f"snip/{c}.txt").read()]
print(len(todo), "份待讀")
for c in todo[:n]:
    print("=======", c)
    print(open(f"snip/{c}.txt").read()[:900])
