"""Build `supply_chain.json` (same-segment peers + reference links) from TPEx 產業價值鏈資訊平台.

Source: https://ic.tpex.org.tw/introduce.php?ic=XXXX (47 industry chains; each lists segments, and the
listed companies in each segment). We only keep what the platform really states:
  - peers: other listed companies in the SAME segment(s) (segments up to MAX_SEGMENT_SIZE names, and
    the same exchange 產業別), ranked by number of shared segments then
    market cap (top 6). Upstream/downstream are NOT derived: the platform lists stages per chain, not
    buy/sell relations between companies, so anything inferred would not be a real trading relation.
  - sources: the chain pages the stock is listed in (shown as reference links in the app).
Stocks listed in more than MAX_CHAINS chains (鴻海, 台達電…) have no single home chain and are skipped.

Usage: python scripts/fetch_tpex_chain.py --rank /tmp/mc.json [--cache /tmp/tpex]
rank file: {"rank": [codes by market cap, descending]}
"""
import argparse, json, os, re, time, urllib.request

BASE = "https://ic.tpex.org.tw/introduce.php?ic="
MAX_CHAINS = 3
MAX_PEERS = 6
MAX_SEGMENT_SIZE = 40  # bigger segments (e.g. IC設計 with 105 names) are too coarse to call "peers"
INDUSTRY_SOURCES = [
    ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "產業別"),
    ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", "SecuritiesCompanyCode", "SecuritiesIndustryCode"),
]
# Thematic chains whose segments are not product categories (checked by spot reading in 2026-12).
SKIP_CHAINS = {"5400", "5800", "6000", "C100", "C300", "C400", "4100"}

def get(url, cache, key, delay=0.5):
    path = os.path.join(cache, key + ".html")
    if os.path.exists(path):
        return open(path, encoding="utf-8").read()
    time.sleep(delay)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore")
    open(path, "w", encoding="utf-8").write(html)
    return html

def parse_segments(html):
    """-> [(segment_id, [codes])] for every segment of a chain page"""
    start = html.find('id="main_ic_panel"')
    ids = list(dict.fromkeys(re.findall(r'id="ic_link_([A-Z0-9]+)"', html[start:])))
    out = []
    for sid in ids:
        lm = re.search(r'id="companyList_%s"[^>]*>(.*?)<span class="company-number"' % sid, html, re.S)
        codes = re.findall(r"company_basic\.php\?stk_code=(\w+)", lm.group(1)) if lm else []
        out.append((sid, list(dict.fromkeys(codes))))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank", required=True)
    ap.add_argument("--cache", default="/tmp/tpex")
    args = ap.parse_args()
    os.makedirs(args.cache, exist_ok=True)
    rank = {c: i for i, c in enumerate(json.load(open(args.rank))["rank"])}
    intros = json.load(open("intros.json"))
    index = get("https://ic.tpex.org.tw/", args.cache, "index")
    ics = sorted(set(re.findall(r"introduce\.php\?ic=([A-Z0-9]+)", index)))
    # the chain-picker <select> on any chain page maps ic code -> chain name
    names = dict(re.findall(r"<option value='([A-Z0-9]+)'[^>]*>([^<]+)</option>",
                            get(BASE + "Q000", args.cache, "Q000")))

    industry = {}    # exchange 產業別 per code; peers must agree with TPEx's segment on this too
    for url, code_key, industry_key in INDUSTRY_SOURCES:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        for row in json.load(urllib.request.urlopen(req, timeout=60)):
            industry[row[code_key].strip()] = row[industry_key].strip()

    chains_of = {}   # code -> set of ic
    shared = {}      # code -> {peer: number of shared segments}
    for ic in [i for i in ics if i not in SKIP_CHAINS]:
        for _, codes in parse_segments(get(BASE + ic, args.cache, ic)):
            codes = [c for c in codes if c in intros]
            for code in codes:
                chains_of.setdefault(code, set()).add(ic)
                if len(codes) > MAX_SEGMENT_SIZE:
                    continue
                for peer in codes:
                    if peer != code and industry.get(peer) == industry.get(code):
                        shared.setdefault(code, {}).setdefault(peer, 0)
                        shared[code][peer] += 1

    result = {}
    for code, ics_of in chains_of.items():
        if len(ics_of) > MAX_CHAINS:
            continue
        peers = sorted(shared.get(code, {}), key=lambda p: (-shared[code][p], rank.get(p, 10**6)))
        if peers and shared[code][peers[0]] >= 2:  # strongest overlap only (e.g. 中華電 ~ 台灣大, 遠傳)
            peers = [p for p in peers if shared[code][p] >= 2]
        entry = {"sources": [{"name": names.get(ic, ic), "ic": ic} for ic in sorted(ics_of)]}
        if peers:
            entry["peers"] = peers[:MAX_PEERS]
        result[code] = entry
    with open("supply_chain.json", "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(len(result), "stocks;", sum("peers" in v for v in result.values()), "with peers")

main()
