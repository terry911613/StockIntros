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
MAX_PEERS = 20
MAX_EVIDENCE_SEGMENT = 25  # peers from TPEx segments need a small segment AND revenue/intro evidence
MAX_SEGMENT_SIZE = 40  # bigger segments (e.g. IC設計 with 105 names) are too coarse to call "peers"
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
    """-> [(segment_name, [codes])] for every segment of a chain page"""
    start = html.find('id="main_ic_panel"')
    ids = list(dict.fromkeys(re.findall(r'id="ic_link_([A-Z0-9]+)"', html[start:])))
    out = []
    for sid in ids:
        lm = re.search(r'id="companyList_%s"[^>]*>(.*?)<span class="company-number"' % sid, html, re.S)
        codes = re.findall(r"company_basic\.php\?stk_code=(\w+)", lm.group(1)) if lm else []
        title = re.search(r'id="companyList_%s" title="([^"]*)"' % sid, html)
        out.append((title.group(1) if title else sid, list(dict.fromkeys(codes))))
    return out

def keywords(segment):
    """Keywords of a segment name, e.g. "硬板、軟板、IC載板製造" -> 硬板, 軟板, IC載板"""
    out = []
    for part in re.split(r"[、,/／及與和]|\(.*?\)", segment):
        part = re.sub(r"(製造|加工|代工|相關|業|產品)$", "", part.strip())
        if len(part) >= 2:
            out.append(part)
    return out

def note(code, segments, mixes):
    """The revenue item shown next to a peer: the best item matching the segment, else the largest item."""
    items = (mixes.get(code) or {}).get("items", [])
    kws = [k for seg in segments for k in keywords(seg)]
    matched = [i for i in items if any(k in i["item"] for k in kws)]
    # a matching item under 10% (e.g. 鋼胚 0.01%) says little about the business, so fall back to the largest item
    matched = [i for i in matched if i["percent"] >= 10]
    pick = max(matched or items, key=lambda i: i["percent"], default=None)
    return f"{pick['item']} {pick['percent']:g}%" if pick else ""

def relevance(code, segments, mixes, intros):
    """How much of `code`'s business falls under the given segment names (percent from revenue mix)."""
    kws = [k for seg in segments for k in keywords(seg)]
    pct = sum(i["percent"] for i in (mixes.get(code) or {}).get("items", []) if any(k in i["item"] for k in kws))
    hit = any(k in intros.get(code, "") for k in kws)
    return pct, hit

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank", required=True)
    ap.add_argument("--cache", default="/tmp/tpex")
    args = ap.parse_args()
    os.makedirs(args.cache, exist_ok=True)
    rank = {c: i for i, c in enumerate(json.load(open(args.rank))["rank"])}
    intros = json.load(open("intros.json"))
    mixes = json.load(open("revenue_mix.json"))
    # hand-curated product tags (product_tags.json): the exchange 產業別 is too coarse, e.g. every memory
    # maker is just "半導體業". Stocks with tags get peers = stocks sharing a tag (any industry).
    tags = json.load(open("product_tags.json"))
    holders = {}
    for code, ts in tags.items():
        for t in ts:
            holders.setdefault(t, []).append(code)
    index = get("https://ic.tpex.org.tw/", args.cache, "index")
    ics = sorted(set(re.findall(r"introduce\.php\?ic=([A-Z0-9]+)", index)))
    # the chain-picker <select> on any chain page maps ic code -> chain name
    names = dict(re.findall(r"<option value='([A-Z0-9]+)'[^>]*>([^<]+)</option>",
                            get(BASE + "Q000", args.cache, "Q000")))

    chains_of = {}   # code -> set of ic
    shared_size = {}  # code -> {peer: [sizes of the shared segments]}
    shared = {}      # code -> {peer: number of shared segments}
    for ic in [i for i in ics if i not in SKIP_CHAINS]:
        for seg_name, codes in parse_segments(get(BASE + ic, args.cache, ic)):
            codes = [c for c in codes if c in intros]
            for code in codes:
                chains_of.setdefault(code, set()).add(ic)
                if len(codes) > MAX_SEGMENT_SIZE:
                    continue
                for peer in codes:
                    if peer != code:
                        shared.setdefault(code, {}).setdefault(peer, []).append(seg_name)
                        shared_size.setdefault(code, {}).setdefault(peer, []).append(len(codes))

    result = {}
    for code, ics_of in chains_of.items():
        if len(ics_of) > MAX_CHAINS:
            continue
        def sort_key(peer):
            pct, hit = relevance(peer, shared[code][peer], mixes, intros)
            return (-pct, not hit, rank.get(peer, 10**6))
        # no curated tag: keep only peers from small segments that show revenue or intro evidence
        peers = sorted((p for p in shared.get(code, {})
                        if len(shared_size[code][p]) and min(shared_size[code][p]) <= MAX_EVIDENCE_SEGMENT
                        and (relevance(p, shared[code][p], mixes, intros)[0] > 0
                             or relevance(p, shared[code][p], mixes, intros)[1])), key=sort_key)
        entry = {"sources": [{"name": names.get(ic, ic), "ic": ic} for ic in sorted(ics_of)]}
        if peers:
            entry["peers"] = peers[:MAX_PEERS]
            notes = {p: note(p, shared[code][p], mixes) for p in entry["peers"]}
            entry["notes"] = {p: t for p, t in notes.items() if t}
        result[code] = entry
    for code, ts in tags.items():
        if code not in intros:
            continue
        overlap = {}
        for t in ts:
            for peer in holders[t]:
                if peer != code:
                    overlap.setdefault(peer, []).append(t)
        # most shared tags first, then the stock's own primary tag, then market cap
        peers = sorted(overlap, key=lambda p: (-len(overlap[p]), ts[0] not in overlap[p], rank.get(p, 10**6)))
        entry = result.setdefault(code, {"sources": []})
        entry["tags"] = ts
        entry["peers"] = peers[:MAX_PEERS]
        entry["notes"] = {p: note(p, overlap[p], mixes) for p in entry["peers"]}
        entry["notes"] = {p: t for p, t in entry["notes"].items() if t}
        entry["shared"] = {p: overlap[p] for p in entry["peers"]}
        if not entry["peers"]:
            entry.pop("peers"), entry.pop("notes"), entry.pop("shared")
    with open("supply_chain.json", "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(len(result), "stocks;", sum("peers" in v for v in result.values()), "with peers")

main()
