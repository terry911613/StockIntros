# 營收比重更新流程

營收比重有兩層來源,**法說會優先,年報墊底**:

1. **法說會簡報**(最新一季、有產品別點值才採用)→ 手動寫入,標 `"verified": true`
2. **股東會年報**(`scripts/fetch_revenue_mix.py`)→ 沒有法說會資料的股票用這個

## 多久更新一次

| 時間 | 做什麼 | 日期範圍(`--start`~`--end`) |
|---|---|---|
| 每年 2 月中 | 法說會(Q4/全年) | 前一年 1/15 → 3/31 |
| 5 月中 | 法說會(Q1) | 4/15 → 5/31 |
| 8 月中 | 法說會(Q2) | 7/15 → 8/31 |
| 11 月中 | 法說會(Q3) | 10/15 → 11/30 |
| 每年 6 月 | 年報(股東會後) | `fetch_revenue_mix.py --year <今年>` |

只想追熱門股:跑完 `extract_snippets.py` 後只讀市值前 200 檔(`next_batch.py` 本來就由大到小),約 1 小時。
完整 1,998 檔:掃描約 80 分鐘、抽取約 1 小時、人工讀約 100 份 snip 一批 12 檔,耗時最多的是人工讀。

## 一、法說會流程

工作目錄:`scripts/ir/`(`ir_dates.json`、`mc.json`、`snip/`、`seen.txt` 都是暫存檔,不要 commit)。
需要 Python 3 與 `pypdf`(`pip install pypdf`,可沿用 `requirements.txt` 的 venv)。

```sh
cd scripts/ir

# 1. 市值排名(讀 TWSE/TPEx openapi:實收資本額/10 × 收盤價)
python3 build_mc.py mc.json

# 2. 掃每檔在日期範圍內最新的法說會 PDF 日期(背景執行,可中斷重跑)
nohup python3 scan_ir_dates.py --start 2027-01-15 --end 2027-03-31 > scan.log 2>&1 &

# 3. 抽文字:依市值由大到小,把含營收比重的頁面存到 snip/{代號}.txt
#    scan 還在跑時也能先跑(只處理已掃到的);scan 結束後再跑一次補齊
nohup python3 extract_snippets.py > extract.log 2>&1 &

# 4. 列出下一批要讀的(跳過已 verified 與 seen.txt 內的)
python3 next_batch.py 12
```

PDF 網址是 `https://mopsov.twse.com.tw/nas/STR/{代號}{yyyymmdd}M001.pdf`,不需登入,日期猜錯會回 HTML 而不是 PDF。約 58% 的股票在範圍內有簡報。

### 人工讀 snip 的規則

寫入條件:**最新一季、點值(非區間)、能分出產品別/應用別/部門別,合計約 100**。

採用:
- 季度單季、或「前三季累計」皆可,`source` 要寫清楚是哪一期
- 簡報只有金額時,自己算比重(`source` 註明「依金額計算」)
- 其他為推算(100 減其餘)時,項目命名「其他(推算)」並在 `source` 註明

不採用,保留年報資料:
- 只給區間(30–35%)、預估(E)、單月資料、只有年度資料
- 圖表是堆疊柱狀圖,文字抽出後無法確定項目與數字的對應順序
- 金融股(子公司淨利占比與營收比重不同概念,需另外處理)
- 兩期並排的圖,**不要靠版面順序猜哪個是本期**:用年增率交叉驗證(例:某項年增 +532%,占比就應該變大)

### 寫入與推送

```sh
# entries.json: {"代號": {"year": 2027, "source": "2027 年第一季法說會簡報(第一季產品別)", "items": [["項目", 比重], ...]}}
cd ../..                                      # add_verified.py 要在 repo 根目錄執行
python3 scripts/add_verified.py /tmp/entries.json   # 會檢查合計,偏離 100 超過 1.5 會警告
git add revenue_mix.json && git commit -m "UPDATED: ..." && git push
echo "2330 2317" | tr ' ' '\n' >> scripts/ir/seen.txt   # 讀過的代號(不論有沒有採用)
```

`seen.txt` 每行一個代號,務必以換行結尾,否則代號會黏在一起。

## 二、年報流程(每年 6 月)

見 `README.md`「更新營收比重」。`verified` 的項目不會被覆蓋,所以法說會資料不會被年報蓋掉;
但跑完年報後,**法說會資料可能比新年報舊**,需要再確認一次哪個比較新。

## 三、注意事項

- 推送前確認 `sum ≈ 100`、`source` 有寫期間、項目名稱讀得懂。
- 公司結構、集團關係的說法要上網查證再寫(曾查出聯華食品不屬聯華實業)。
- 伺服器對 `fetch_revenue_mix.py` 會限速(約 30–60 秒/檔),不要平行跑第二個,限速是每 IP。
- `/tmp` 可能被清掉:`mc.json`、venv 要重建。

## Same-segment peers (`supply_chain.json`)

- `scripts/fetch_tpex_chain.py --rank mc.json` rebuilds the whole file from TPEx 產業價值鏈資訊平台 (ic.tpex.org.tw): `peers` = other listed companies in the same segment (segment ≤ 40 names, same exchange 產業別, top 6) and `sources` = the chain pages the stock is listed in (reference links in the app).
- Upstream/downstream are deliberately NOT included: the platform gives stages per chain, not real buy/sell relations. Only add such relations with a named, citable source (年報 named customers, 財報關係人交易, Apple supplier list).

### Product tags (`product_tags.json`)
Hand-curated per stock (currently all 203 半導體業 stocks; read intro + revenue mix before tagging). Stocks with tags get peers = any stock sharing a tag (most shared tags first, then cap) and the tags are shown on the card. Untagged stocks fall back to TPEx same-segment peers, only from segments ≤ 25 names and with revenue/intro evidence. To cover another industry, add its stocks to `product_tags.json` and rerun the script.

### Product tags (`product_tags.json`)
Hand-curated per stock (currently all 203 半導體業 stocks; read intro + revenue mix before tagging). Stocks with tags get peers = any stock sharing a tag (most shared tags first, then cap) and the tags are shown on the card. Untagged stocks fall back to TPEx same-segment peers, only from segments ≤ 25 names and with revenue/intro evidence. To cover another industry, add its stocks to `product_tags.json` and rerun the script.
