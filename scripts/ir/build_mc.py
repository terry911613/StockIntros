#!/usr/bin/env python3
"""建立市值排名 mc.json(實收資本額/10 × 收盤價),供 extract_snippets.py 由大到小處理。
輸出: mc.json {"rank": [代號...], "mc": {代號: 市值}, "name": {代號: 簡稱}}
"""
import json, sys, urllib.request

def get(url):
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(r, timeout=60))

def num(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return 0.0

shares, names, price = {}, {}, {}
for r in get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L"):
    shares[r["公司代號"]] = num(r["實收資本額"]) / 10
    names[r["公司代號"]] = r["公司簡稱"]
for r in get("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
    shares[r["SecuritiesCompanyCode"]] = num(r["Paidin.Capital.NTDollars"]) / 10
    names[r["SecuritiesCompanyCode"]] = r["CompanyAbbreviation"]
for r in get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"):
    price[r["Code"]] = num(r["ClosingPrice"])
for r in get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"):
    price[r["SecuritiesCompanyCode"]] = num(r["Close"])

mc = {c: shares[c] * price.get(c, 0) for c in shares}
rank = sorted(mc, key=lambda c: -mc[c])
out = sys.argv[1] if len(sys.argv) > 1 else "mc.json"
json.dump({"rank": rank, "mc": mc, "name": names}, open(out, "w"), ensure_ascii=False)
print(f"{len(rank)} 檔 → {out}")
