"""從股東會年報抓「主要產品營業比重」,輸出 revenue_mix.json。

流程:
1. 從證交所/櫃買中心 OpenAPI 取得所有上市櫃公司代號
2. 到 doc.twse.com.tw 找該年度的股東會年報 PDF(檔名結尾 F04.pdf)
3. 擷取年報中「營業比重」附近的文字,存到 cache/snippets/<代號>.txt(PDF 不保留)
4. 解析表格成 [{item, percent}],合計不在 95~105% 的列入 review.txt 人工檢查

可以中斷後重跑,已經抓過的公司會跳過。

用法:
    python scripts/fetch_revenue_mix.py --year 2025            # 全部
    python scripts/fetch_revenue_mix.py --year 2025 2330 2383  # 指定代號
    python scripts/fetch_revenue_mix.py --year 2025 --parse-only
"""

import argparse
import http.client
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import logging

from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parent.parent
SNIPPETS = ROOT / "cache" / "snippets"
OUTPUT = ROOT / "revenue_mix.json"
REVIEW = ROOT / "review.txt"
UA = {"User-Agent": "Mozilla/5.0 (StockIntros; +https://github.com/terry911613/StockIntros)"}
DOC = "https://doc.twse.com.tw/server-java/t57sb01"
KEYWORDS = ("營業比重", "營收比重", "營業收入比重", "銷售比重", "業務比重", "產品比重", "營收比例", "收入比例")


def get(url, data=None, timeout=120):
    request = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def company_codes():
    listed = json.loads(get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L"))
    otc = json.loads(get("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"))
    codes = [row["公司代號"].strip() for row in listed]
    codes += [row["SecuritiesCompanyCode"].strip() for row in otc]
    return sorted(set(codes))


class Throttled(Exception):
    pass


def doc_page(params):
    """查詢 doc.twse.com.tw;查詢太頻繁時伺服器會回傳沒有檔案清單的頁面,視為被限流"""
    page = get(f"{DOC}?{urllib.parse.urlencode(params)}&").decode("big5", errors="ignore")
    if "readfile" not in page and "/pdf/" not in page:
        raise Throttled()
    return page


def annual_report_pdf(code, year):
    """回傳年報 PDF 的下載網址;找不到回傳 None。year 是西元的報告年度,股東會在隔年。"""
    roc_meeting_year = year + 1 - 1911
    page = doc_page({"step": 1, "colorchg": 1, "co_id": code, "year": roc_meeting_year, "mtype": "F"})
    names = re.findall(rf"{year}_{code}_\d+F04\.pdf", page)
    if not names:
        return None
    time.sleep(1)
    page = doc_page({"step": 9, "kind": "F", "co_id": code, "filename": names[-1]})
    link = re.search(r"href='(/pdf/[^']+\.pdf)'", page)
    return f"https://doc.twse.com.tw{link.group(1)}" if link else None


def extract_snippet(pdf_bytes):
    """回傳 (snippet, 狀態)。逐一嘗試出現營業比重關鍵字的頁面,採用第一個能解析出合計約 100% 的表格。"""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    texts = [page.extract_text() or "" for page in reader.pages]
    full = "".join(texts)
    if not full or sum("一" <= ch <= "鿿" for ch in full) / len(full) < 0.2:
        return None, "garbled"  # 美編排版的 PDF 字型沒有對應表,抽出來是亂碼
    # 有些年報的中文字之間夾空白(例如「營業 比重」),先拿掉才找得到關鍵字
    texts = [CJK_SPACE.sub("", text) for text in texts]
    candidates = []
    for index, text in enumerate(texts):
        position = min((text.find(k) for k in KEYWORDS if k in text), default=-1)
        if position < 0:
            continue
        following = texts[index + 1] if index + 1 < len(texts) else ""
        snippet = (text[max(0, position - 400):] + "\n" + following[:1500]).strip()
        total = sum(entry["percent"] for entry in parse_mix(snippet))
        if 95 <= total <= 105:
            return snippet, "ok"
        candidates.append(snippet)
    if candidates:
        return candidates[0], "unparsed"
    return None, "no-section"


NUMBER = re.compile(r"^(NT)?\$?\(?-?[\d,]+(\.\d+)?%?\)?$")
CJK_GAP = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
CJK_SPACE = re.compile(r"(?<=[\u4e00-\u9fff])[ \t\u3000]+(?=[\u4e00-\u9fff])")
PROSE = re.compile(r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9&/()（） ]{0,24}?)\s*(?:約|占|佔)?\s*(\d{1,2}(?:\.\d+)?|100)\s*%")


def parse_prose(text):
    """解析「雲端與網路產品 40%、消費智能產品 38%」這種寫在句子裡的比重"""
    items = []
    # 句子可能在詞中間換行(「消費智\n能產品」),先接起來
    text = CJK_GAP.sub("", text[:500])
    for name, percent in PROSE.findall(text):
        name = re.sub(r"^(\d+\s*年\S*?[:：]|.*?[:：])", "", CJK_GAP.sub("", name)).strip()
        if name:
            items.append({"item": name, "percent": float(percent)})
        if 95 <= sum(entry["percent"] for entry in items) <= 105:
            return items
    return []


def columns_newest_first(text):
    """表頭年度(民國或西元)先出現較新的年度,代表欄位由新到舊。"""
    years = [int(y) for y in re.findall(r"(?<!\d)(\d{3}|20\d{2})\s*年", text[:400])]
    years = [y for y in years if 100 <= y <= 130 or 2011 <= y <= 2030]
    return len(years) >= 2 and years[0] > years[1]


def drop_total_row(items):
    """表格的「銷貨淨額/營業收入淨額」等總計列沒被辨識時,以「等於其他列合計」判斷並移除。"""
    for index, entry in enumerate(items):
        rest = sum(other["percent"] for i, other in enumerate(items) if i != index)
        if len(items) >= 3 and entry["percent"] >= 98 and abs(entry["percent"] - rest) <= 1.5:
            return items[:index] + items[index + 1:]
    return items


def parse_mix(snippet):
    """解析「品名 金額 比例」的表格列,遇到合計/總計就停。"""
    start = min((snippet.find(k) for k in KEYWORDS if k in snippet), default=0)
    items = []
    newest_first = columns_newest_first(snippet[start:])
    for raw in snippet[start:].splitlines():
        line = raw.replace("％", "%").strip()
        tokens = line.split()
        if len(tokens) < 2:
            continue
        numbers = [t for t in tokens if NUMBER.match(t)]
        if not numbers:
            continue
        name_tokens = []
        for token in tokens:
            if NUMBER.match(token):
                break
            name_tokens.append(token)
        name = CJK_GAP.sub("", " ".join(name_tokens))
        if not name:
            continue
        if re.match(r"^(合\s*計|總\s*計|小\s*計)", name):
            break
        percents = [float(t.strip("()%NT$").replace(",", "")) for t in numbers if "." in t or "%" in t]
        percents = [p for p in percents if 0 <= p <= 100]
        if not percents:
            continue
        # 多年度並列時,依表頭年度順序決定取第一欄(新→舊)或最後一欄(舊→新)
        pick = percents[0] if newest_first else percents[-1]
        items.append({"item": name, "percent": round(pick, 2)})
    items = drop_total_row(items)
    if not 95 <= sum(entry["percent"] for entry in items) <= 105:
        prose = parse_prose(snippet[start:])
        if prose:
            return prose
    # 同名的列(例如跨頁重複)只留第一個
    seen, unique = set(), []
    for entry in items:
        if entry["item"] not in seen:
            seen.add(entry["item"])
            unique.append(entry)
    return unique


def fetch(codes, year, delay):
    SNIPPETS.mkdir(parents=True, exist_ok=True)
    for number, code in enumerate(codes, 1):
        target = SNIPPETS / f"{code}.txt"
        missing = SNIPPETS / f"{code}.missing"
        if target.exists() or missing.exists():
            continue
        for attempt in range(4):
            try:
                url = annual_report_pdf(code, year)
                if not url:
                    snippet, status = None, "no-report"
                    break
                pdf = get(url, timeout=300)
                if not pdf.startswith(b"%PDF"):
                    raise Throttled()  # 被限流時下載連結會回傳 HTML 錯誤頁
                snippet, status = extract_snippet(pdf)
                break
            # 限流時伺服器也可能直接斷線,或回傳沒有 HTTP 狀態列的 HTML
            except (Throttled, http.client.HTTPException, ConnectionError, urllib.error.URLError):
                wait = 30 * (attempt + 1)
                print(f"[{number}/{len(codes)}] {code} 被限流,等 {wait} 秒", flush=True)
                time.sleep(wait)
            except Exception as error:  # 網路錯誤先跳過,下次重跑再試
                print(f"[{number}/{len(codes)}] {code} 失敗:{error}", flush=True)
                status = None
                break
        else:
            status = None
        if status is None:
            time.sleep(delay * 3)
            continue
        if snippet:
            target.write_text(snippet, encoding="utf-8")
        else:
            missing.write_text(status + "\n", encoding="utf-8")
        print(f"[{number}/{len(codes)}] {code} {status}", flush=True)
        time.sleep(delay)


def labels_look_clean(items):
    """項目名稱常會夾到年報的句子片段(例如「本公司一一四年度…總營業額約」),這類不收。"""
    for entry in items:
        label = entry["item"]
        if not 2 <= len(label) <= 18:
            return False
        if re.search(r"本公司|年度|營業額|百分|合計|說明|\d{3}|約$|^[務品入]", label):
            return False
        # 句子殘渣:「營收比重」「占整體營收比例」「…佔」「以及…」「…為」「平板玻璃 59.」「(1)」開頭編號
        if re.search(r"比重|營收|營業比|比率|比例|占|佔|[%％]|^(以及|及|和)|[為達約]$|\.$|^[\(（]?\d+[\)）.、]|[\(（][^\)）]*$", label):
            return False
    return True


def build(year):
    result, review = {}, []
    if OUTPUT.exists():
        result = json.loads(OUTPUT.read_text(encoding="utf-8"))
    for path in sorted(SNIPPETS.glob("*.txt")):
        code = path.stem
        if result.get(code, {}).get("verified"):
            continue  # 人工修正過的不覆蓋
        items = parse_mix(path.read_text(encoding="utf-8"))
        total = sum(entry["percent"] for entry in items)
        if len(items) >= 1 and 95 <= total <= 105 and labels_look_clean(items):
            result[code] = {"year": year, "source": f"{year} 年度股東會年報", "items": items}
        else:
            result.pop(code, None)
            review.append(f"{code}\t合計 {total:.1f}%\t{len(items)} 項")
    OUTPUT.write_text(json.dumps(dict(sorted(result.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    REVIEW.write_text("\n".join(review) + "\n", encoding="utf-8")
    print(f"解析成功 {len(result)} 檔,需人工檢查 {len(review)} 檔")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("codes", nargs="*")
    parser.add_argument("--year", type=int, required=True, help="報告年度(西元),例如 2025")
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--parse-only", action="store_true")
    args = parser.parse_args()
    if not args.parse_only:
        fetch(args.codes or company_codes(), args.year, args.delay)
    build(args.year)


if __name__ == "__main__":
    sys.exit(main())
