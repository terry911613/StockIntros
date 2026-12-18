"""Generate same-industry peers into supply_chain.json (keeps hand-written upstream/downstream).

Usage: python scripts/gen_peers.py --rank /tmp/mc.json
rank file: {"rank": [codes by market cap, descending]}
Industries 24-31 (electronics) are too broad to call "peers", so they are skipped.
"""
import argparse, json, urllib.request

SKIP = {"24", "25", "26", "27", "28", "29", "30", "31", "91", "99"}
SOURCES = [
    ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "產業別"),
    ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", "SecuritiesCompanyCode", "SecuritiesIndustryCode"),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank", required=True)
    ap.add_argument("--n", type=int, default=6)
    args = ap.parse_args()
    rank = {c: i for i, c in enumerate(json.load(open(args.rank))["rank"])}
    intros = json.load(open("intros.json"))
    industry = {}
    for url, ck, ik in SOURCES:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        for row in json.load(urllib.request.urlopen(req)):
            industry[row[ck].strip()] = row[ik].strip()
    groups = {}
    for code, ind in industry.items():
        if code in intros and ind not in SKIP:
            groups.setdefault(ind, []).append(code)
    try:
        chains = json.load(open("supply_chain.json"))
    except FileNotFoundError:
        chains = {}
    for ind, codes in groups.items():
        codes.sort(key=lambda c: rank.get(c, 10**6))
        for code in codes:
            peers = [c for c in codes if c != code][: args.n]
            if peers:
                chains.setdefault(code, {})["peers"] = peers
    with open("supply_chain.json", "w") as f:
        json.dump(chains, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(len(chains), "entries")

main()
