"""Build upstream/downstream for every stock from TPEx 產業價值鏈資訊平台 (ic.tpex.org.tw).

Each of the 47 industry chains lists segments under 上游/中游/下游 with the listed companies per
segment. For a stock in segment S:
  upstream = segments of the nearest earlier stage, downstream = segments of the nearest later stage,
  in the same chain. Stocks in more than MAX_CHAINS chains are skipped (no single home chain).
Segments are sorted by cap rank, max CODES_PER_SEGMENT codes, max GROUPS_PER_SIDE groups per side.
Hand-written entries already in supply_chain.json (flagged "manual": true) are never overwritten.

Usage: python scripts/fetch_tpex_chain.py --rank /tmp/mc.json [--cache /tmp/tpex]
"""
import argparse, json, os, re, time, urllib.request

BASE = "https://ic.tpex.org.tw/introduce.php?ic="
CODES_PER_SEGMENT = 8
GROUPS_PER_SIDE = 8
STAGES = ("上游", "中游", "下游")
# Chains whose 上/中/下游 are not a real supply pipeline (thematic or stage labels that read wrongly
# as "upstream supplier"), checked by spot reading in 2026-12.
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

def clean(s):
    text = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", s))
    return re.split(r"[(（]", text)[0]  # drop "(例如…)" notes, which are sometimes cut off

def parse_chain(html):
    """-> [(stage, segment_id, segment_name, [codes])]"""
    start = html.find('id="main_ic_panel"')
    body = html[start:]
    tokens = re.finditer(
        r'chain-title-panel">(上游|中游|下游)<|id="ic_link_([A-Z0-9]+)"[^>]*>(.*?)</div>(?=\s*(?:<i |</div>|<div))',
        body, re.S)
    stage, segs, seen = None, [], set()
    for m in tokens:
        if m.group(1):
            stage = m.group(1)
        elif m.group(2) not in seen:
            seen.add(m.group(2))
            segs.append((stage or "", m.group(2), clean(m.group(3))))
    out = []
    for stage, sid, name in segs:
        lm = re.search(r'id="companyList_%s"[^>]*>(.*?)<span class="company-number"' % sid, html, re.S)
        codes = re.findall(r"company_basic\.php\?stk_code=(\w+)", lm.group(1)) if lm else []
        out.append((stage, sid, name, list(dict.fromkeys(codes))))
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
    ic_names = dict(re.findall(r"<option value='([A-Z0-9]+)'[^>]*>([^<]+)</option>", get(BASE + "Q000", args.cache, "Q000")))

    MAX_CHAINS = 3  # a stock in more chains than this (鴻海, 台達電…) has no single "home" chain
    flat = {}  # code -> {"ics", "peers"} from charts without stages
    per_stock = {}  # code -> {ic: {"up": {seg: codes}, "down": {seg: codes}}}
    for ic in [i for i in ics if i not in SKIP_CHAINS]:
        html = get(BASE + ic, args.cache, ic)
        segs = [(st, n, [c for c in cs if c in intros]) for st, _, n, cs in parse_chain(html)]
        if segs and all(x[0] == "" for x in segs):
            # flat chart (航運, 軟體, 其他…): categories only, no upstream/downstream.
            # Same-category companies are real peers, so keep those and the reference link.
            for _, n, cs in segs:
                for code in cs:
                    flat.setdefault(code, {"ics": set(), "peers": set()})
                    flat[code]["ics"].add(ic)
                    flat[code]["peers"].update(m for m in cs if m != code)
            continue
        by_stage = {s: [x for x in segs if x[0] == s] for s in STAGES}
        print(ic, {s: len(v) for s, v in by_stage.items()}, sum(len(x[2]) for x in segs), "stocks")
        stages_of = {}
        for st, _, cs in segs:
            for c in cs:
                stages_of.setdefault(c, set()).add(STAGES.index(st))
        filled = [i for i, s in enumerate(STAGES) if by_stage[s]]
        for code, idx in stages_of.items():
            before = [i for i in filled if i < min(idx)]
            after = [i for i in filled if i > max(idx)]
            entry = per_stock.setdefault(code, {}).setdefault(ic, {"up": {}, "down": {}})
            # only the adjacent stage on each side
            for key, picked in (("up", before[-1:]), ("down", after[:1])):
                for i in picked:
                    for _, n, cs in by_stage[STAGES[i]]:
                        members = [m for m in cs if m != code]
                        if members:
                            entry[key].setdefault(n, set()).update(members)

    result = {}
    sources = {}  # code -> [{"name", "ic"}] chain pages the stock is listed in, shown as references in the app
    for code, chains_of in per_stock.items():
        if len(chains_of) > MAX_CHAINS:
            continue
        sources[code] = [{"name": ic_names.get(ic, ic), "ic": ic} for ic in chains_of]
        sides = {"upstream": {}, "downstream": {}}
        for entry in chains_of.values():
            for key, side in (("up", "upstream"), ("down", "downstream")):
                for n, ms in entry[key].items():
                    sides[side].setdefault(n, set()).update(ms)
        result[code] = sides

    try:
        chains = json.load(open("supply_chain.json"))
    except FileNotFoundError:
        chains = {}
    added = 0
    for code, f in flat.items():
        if code not in intros or len(f["ics"]) > MAX_CHAINS:
            continue
        entry = chains.setdefault(code, {})
        refs = [{"name": ic_names.get(ic, ic), "ic": ic} for ic in sorted(f["ics"])]
        entry["sources"] = list({r["ic"]: r for r in entry.get("sources", []) + refs}.values())
        peers = sorted((p for p in f["peers"] if p in intros), key=lambda c: rank.get(c, 10**6))[:6]
        if peers and not entry.get("manual"):
            entry["peers"] = peers
    for code, sides in result.items():
        entry = chains.setdefault(code, {})
        if code in sources:
            entry["sources"] = sources[code]
        if entry.get("manual"):
            continue
        for side, segs in sides.items():
            groups = []
            for seg, members in segs.items():
                ordered = sorted(members, key=lambda c: rank.get(c, 10**6))[:CODES_PER_SEGMENT]
                if ordered:
                    groups.append({"segment": seg, "codes": ordered})
            groups.sort(key=lambda g: min(rank.get(c, 10**6) for c in g["codes"]))
            if groups:
                entry[side] = groups[:GROUPS_PER_SIDE]
            else:
                entry.pop(side, None)
        added += "upstream" in entry or "downstream" in entry
    with open("supply_chain.json", "w") as f:
        json.dump(chains, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(added, "stocks with chains from TPEx;", len(chains), "entries total")

main()
