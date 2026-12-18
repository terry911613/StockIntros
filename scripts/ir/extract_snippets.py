#!/usr/bin/env python3
"""依市值由大到小下載法說會 PDF,抽出含營收比重的頁面文字到 snip/{代號}.txt。
需要 pypdf。用法: extract_snippets.py [--dates ir_dates.json] [--mc mc.json] [--out snip]
已存在的 snip 檔會跳過,所以 scan 全部完成後可以再跑一次補齊。
"""
import argparse, io, json, logging, os, re, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)
KEY = re.compile(r"應用別|產品別|營收比重|營收占比|營收佔比|營收組成|營收結構|產品組合|Revenue (?:by|Mix|Breakdown)|Product Mix|by Application|by Product|by Platform|Sales Mix|Segment|營業比重|銷售比重|事業別|部門別|應用分布|市場別", re.I)

ap = argparse.ArgumentParser()
ap.add_argument("--dates", default="ir_dates.json")
ap.add_argument("--mc", default="mc.json")
ap.add_argument("--out", default="snip")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

def work(item):
    code, d = item
    out = f"{a.out}/{code}.txt"
    if os.path.exists(out):
        return
    try:
        data = urllib.request.urlopen(urllib.request.Request(
            f"https://mopsov.twse.com.tw/nas/STR/{code}{d}M001.pdf",
            headers={"User-Agent": "Mozilla/5.0"}), timeout=90).read()
        r = PdfReader(io.BytesIO(data))
        pages = []
        for i, p in enumerate(r.pages[:60]):
            t = p.extract_text() or ""
            n = len(re.findall(r"\d+(?:\.\d+)?\s*%", t))
            if n >= 3 and KEY.search(t):
                pages.append((n, i + 1, t))
        pages.sort(key=lambda x: -x[0])
        with open(out, "w") as f:
            f.write(f"DATE {d} PAGES {len(r.pages)}\n")
            for n, i, t in pages[:3]:
                f.write(f"\n#### page {i} ({n} pct)\n{t[:1800]}\n")
    except Exception as e:
        open(out, "w").write(f"ERR {e!r}\n")

dates = {c: d for c, d in json.load(open(a.dates)).items() if d}
order = json.load(open(a.mc))["rank"]
with ThreadPoolExecutor(4) as ex:
    list(ex.map(work, [(c, dates[c]) for c in order if c in dates]))
print("done")
