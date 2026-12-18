#!/usr/bin/env python3
"""找出每檔股票在指定日期範圍內最新一份法說會簡報 PDF 的日期。
PDF 網址 https://mopsov.twse.com.tw/nas/STR/{代號}{yyyymmdd}M001.pdf,日期無法預測,
所以從 --end 往前逐個平日探測(Range 只取前 5 bytes 檢查 %PDF-)。
用法: scan_ir_dates.py --start 2027-01-15 --end 2027-03-31 [--out ir_dates.json]
可中斷重跑(已掃過的代號會跳過)。約 80 分鐘 / 1,998 檔,請用 nohup 背景執行。
"""
import argparse, datetime, json, os, urllib.request
from concurrent.futures import ThreadPoolExecutor

ap = argparse.ArgumentParser()
ap.add_argument("--start", required=True)
ap.add_argument("--end", required=True)
ap.add_argument("--out", default="ir_dates.json")
ap.add_argument("--intros", default="../../intros.json")  # 代號清單
a = ap.parse_args()

codes = sorted(json.load(open(a.intros)))
res = json.load(open(a.out)) if os.path.exists(a.out) else {}
codes = [c for c in codes if c not in res]

d, start = datetime.date.fromisoformat(a.end), datetime.date.fromisoformat(a.start)
days = []
while d >= start:
    if d.weekday() < 5:
        days.append(d.strftime("%Y%m%d"))
    d -= datetime.timedelta(1)

def probe(code, day):
    u = f"https://mopsov.twse.com.tw/nas/STR/{code}{day}M001.pdf"
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            u, headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-4"}), timeout=15)
        return r.read(5) == b"%PDF-"
    except Exception:
        return False

def find(code):
    for day in days:
        if probe(code, day):
            return code, day
    return code, None

with ThreadPoolExecutor(8) as ex:
    for i, (c, day) in enumerate(ex.map(find, codes)):
        res[c] = day
        if i % 100 == 0:
            json.dump(res, open(a.out, "w"))
            print(i, len(codes), sum(1 for v in res.values() if v), flush=True)
json.dump(res, open(a.out, "w"))
print("done", sum(1 for v in res.values() if v))
