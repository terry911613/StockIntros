# StockIntros

股偵探 App 使用的台股公司簡介與營收比重資料。App 直接從 raw.githubusercontent.com 讀取,更新這裡的檔案就能更新 App 內容,不需要重新上架。

## 檔案

| 檔案 | 內容 |
|---|---|
| `intros.json` | 公司簡介,`{ "股票代號": "簡介" }`。兩句話、白話、只陳述事實 |
| `revenue_mix.json` | 主要產品營收比重,來源為各公司股東會年報 |
| `scripts/fetch_revenue_mix.py` | 從年報擷取營收比重的腳本 |
| `scripts/add_verified.py` | 手動寫入法說會等已驗證的營收比重 |
| `scripts/ir/` | 法說會 PDF 掃描與抽取腳本 |
| `UPDATING.md` | **更新流程**(法說會每季、年報每年) |

### revenue_mix.json 格式

```json
{
  "2383": {
    "year": 2025,
    "source": "2025 年度股東會年報",
    "items": [
      { "item": "銅箔基板", "percent": 56.24 },
      { "item": "黏合片", "percent": 42.85 }
    ]
  }
}
```

手動修正過的資料加上 `"verified": true`,腳本重跑時不會覆蓋。

## 更新營收比重

每年股東會(約 5～6 月)後年報上傳完畢,再跑一次:

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/fetch_revenue_mix.py --year 2026
```

腳本會逐一下載年報、擷取「營業比重」段落存到 `cache/`,解析不出來的列在 `review.txt`。可以中斷後重跑。

## 簡介撰寫原則

- 兩句話,約 40～55 字:第一句說公司做什麼,第二句補充品牌、產品或特色
- 只寫事實,不寫「龍頭」「看好」等評價或投資意見
- 集團持股、母子公司關係要查證後再寫
