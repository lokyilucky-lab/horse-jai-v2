# libby-horsejai（沙田心水機）

兩件相關、但唔係同一個模型嘅工具，用嚟研究 2026-11-08 沙田賽事同香港賽馬會歷史賽果。

> ⚠️ 只供研究同娛樂。模型未用歷史賽果擬合，冇證明過有長期優勢；市場長期預期虧損約等於抽水。唔係投資或投注建議。

網頁入面嘅條件 logit 仍然係上面呢句講嘅手設權重，未用歷史賽果擬合。`regression/` 係另一個用歷史賽果擬合三甲概率嘅 logistic 模型，同樣冇證明過跑贏抽水。上面嘅免責兩套都適用。

## 兩套模型點樣分

| | 網頁 `index.html` | 迴歸 `regression/` |
|---|---|---|
| 預測 | 同場**勝出**概率（加總為 1） | 每匹馬**入三甲**概率（各自一條二元分類，唔保證一場加總等於 3） |
| 點嚟 | 專家共識、狀態分、檔位統計、負磅、今季騎師／練馬師、旗標、可選市場賠率 | 用 `data/hist.csv` 擬合。特徵見下面 |
| 權重 | 滑桿，人手設定 | L2 logistic，`C=1`，特徵先用訓練集平均同標準差標準化 |

迴歸特徵（同原腳本一樣）：

| 特徵 | 點計 |
|---|---|
| `lip` | `log(同場歸一化 1/odds)` |
| `drawr` | 檔位 / 場內馬數 |
| `wt` | 負磅 |
| `jockey_r` / `trainer_r` | 該人**嚴格早過當日**嘅三甲率，向全體平均收窄，`k=20` |
| `l3` | 之前最多三仗名次平均（訓練時唔包括本場）。冇紀錄填 7 |
| `l3na` | 冇近績就係 1 |
| `dist` | 途程（米），空白當 1400 |
| `cls` | 班次數字 |
| `fs` | 場內馬數（歷史用 `no` 有值嘅行數；評今日卡用該場人數） |
| `hv` | `venue==HV` 先係 1 |

時間切分：將唔同日期排序，切喺 `dates[int(日數 × 0.75)]`。切分日同之後歸測試集（`date >= cut`），之前先係訓練集。報告嘅 logloss／AUC 用呢個訓練集擬合。印出嚟嘅係數，同埋寫去網頁嘅今日概率，係用**成個 hist 再擬合一次**（原腳本咁做，因為張卡理論上係檔案之後）。對照模型係只用 `lip` 同 `fs` 嘅 odds-only。

收窄用嘅全體三甲率係成個 hist 嘅平均。所以評估 logloss 嗰陣，早段日期嘅騎師／練馬師先驗有少少用到未來日期嘅**總體平均**（個別勝出次數仍然只用當日之前）。呢個係原腳本嘅做法，呢度冇改。

## 點樣接埋

1. 開 `index.html`，喺「模型設定 → 迴歸三甲」撳「匯出今日排位 JSON」。檔案係 `libby-horsejai-card.json`，`venue` 係 `ST`，賠率用你最新嘅快照。
2. 倉庫已經有 `data/hist.csv`。喺專案根目錄：

```bash
pip install -r regression/requirements.txt
python -m regression --card libby-horsejai-card.json --export regression.json
```

3. 喺同一個面板載入 `regression.json`。逐場表會多一欄「迴歸三甲」。滑桿「迴歸三甲權重」預設 **0**，所以載入本身唔會改勝率；調高之後，先將該場 `p_top3` 做標準分，加落條件 logit 嘅效用，再 softmax。連贏、位置Q、三重彩、四重彩仍然用網頁嘅**勝率**做 Harville，唔係直接用迴歸概率。

`p_top3` 先係模型概率。`pm`／`po` 係再乘 `3 / 合計` 之後嘅質量（一場加總大約等於 3），`edge = pm / po`。網頁只讀 `p_top3`。

迴歸自己評位置Q 嗰陣，沿用原腳本：對縮放後嘅 `pm` 加 Gumbel 噪音，抽 20000 次前三名，計兩兩同時入三甲嘅比例。呢個唔係網頁嗰個 Harville。第 4、8、9 場仲會額外印原腳本寫死嘅馬號配對，只係抽查，唔係自動心水。

馬名、騎師、練馬師要同 `hist.csv` 完全一致（馬名係括號前嗰截）。對唔上就當冇近績（`l3=7`），騎師／練馬師就退返去全體平均。

## 網頁用法

直接用瀏覽器打開 `index.html`（無需 build、無需伺服器）。

- **賽前時間表**：每場 T-6／T-2 倒數。
- **逐場模型 → 快照面板**：貼上 HKJC 獨贏賠率頁文字（全選複製），按「加入快照」；表內顯示各時間賠率、升跌百分比（±20% 標色）。
- **旗標**：每匹馬可標「試閘／晨操佳、傷後復出、長休首戰、有傷患疑慮」。
- **模型設定**：權重滑桿、騎師先驗可調，設定同載入咗嘅迴歸概率存喺瀏覽器 localStorage。

每場 conditional logit（softmax）：

`u = temp × (bCons·z(共識) + bForm·z(狀態分) + bDraw·檔位 + bWt·負磅 + 騎師 + bTrn·練馬師 + 旗標)`，有齊賠率時再加 `bMkt·ln(市場隱含概率)`。載入迴歸而且 `bReg>0` 時再加 `bReg·z(p_top3)`。

| 因子 | 來源 |
|---|---|
| 共識 | on.cc 貼士、HKDN 專家面板、節節領先專欄 |
| 檔位 | HKJC 檔位統計（同跑道同途程三季，向平均收窄 k=40） |
| 騎師／練馬師 | HKJC 今季榜（截至 2026-11-04，向平均收窄 k=30） |
| 賠率 | HKJC 獨贏（10:30 快照，可貼新快照） |
| 迴歸三甲 | 可選。`regression/` 匯出嘅 `p_top3` |

連串彩池用 Harville 模型估算；派彩 = 注額 × (1 − 抽水) / 組合概率，抽水預設 17.5%（假設，未核實）。

## 迴歸用法

```bash
python -m regression --columns
python -m regression
python -m regression --tips-dir data/tips --venue HV
python -m regression --card libby-horsejai-card.json --export regression.json
python -m regression.sanity_check
```

`--hist` 預設係 `data/hist.csv`（由專案根目錄執行）。`--columns` 會再印一次欄位說明。評估完會印 odds-only 同 full 模型喺測試集（全部同只限 HV）嘅 logloss、AUC，以及用全部數據再擬合嘅係數。

### 實測（`data/hist.csv`）

檔案係 2025-09-07 至 2026-10-14，11,583 行、99 個賽日。跑完之後留下 11,410 行：44 行 `8 平頭馬` 呢類平頭馬讀成該名次，173 行 WV／UR／PU／DNF／DISQ／WX 因為冇名次而丟棄。成個檔有 917 場，其中跑馬地 351 場。

時間切分切喺排序後 `dates[74]`（`int(99 × 0.75)`），即 2026-05-27。之前 74 個賽日（9,005 行）訓練，當日同之後 25 個賽日（2,405 行）做測試。下面係呢個測試集嘅結果，唔係用全數據擬合再自己評自己。

| 模型 | 範圍 | 行數 | logloss | AUC |
|---|---|---:|---:|---:|
| odds-only（`lip`、`fs`） | 全部 | 2,405 | 0.4638 | 0.7723 |
| odds-only | 只限 HV | 973 | 0.4852 | 0.7600 |
| full | 全部 | 2,405 | 0.4646 | 0.7717 |
| full | 只限 HV | 973 | 0.4856 | 0.7599 |

用全部 11,410 行再擬合嘅標準化係數（即係寫去網頁嗰套，四捨五入到小數三位）：

| 特徵 | 係數 | 特徵 | 係數 |
|---|---:|---|---:|
| `lip` | 1.217 | `l3` | -0.012 |
| `fs` | -0.088 | `l3na` | 0.026 |
| `hv` | -0.053 | `dist` | -0.017 |
| `cls` | -0.032 | `drawr` | -0.015 |
| `jockey_r` | -0.032 | `wt` | -0.008 |
| `trainer_r` | 0.003 | | |

測試集上 full 冇跑贏 odds-only，logloss 同 AUC 都差一點點。係數幾乎全部落喺 `lip`。其他特徵出樣本幫唔到手，所以唔好靠調高網頁「迴歸三甲權重」當佢有優勢。另外有 423 行班次係 0 而且途程空白，模型照原腳本填 1400 米。

原腳本一開啟就會讀當前目錄 `tp4.html` 至 `tp10.html`。而家要明示 `--tips-dir`，冇呢啲檔都唔會中途退出。`--venue` 預設 `HV`（`hv=1`，同原腳本評貼士頁一樣）。網頁匯出嘅卡已經寫 `venue: ST`，會用檔入面嗰個，沙田就係 `hv=0`。

貼士頁檔名係場次：`tp4.html` 當第 4 場。剝咗 HTML 之後要搵到途程（例如 `1200米`）、班次（例如 `第四班`，一二三四五對 1–5，其他字當 0），以及標記 `初步貼士指數 賽日貼士指數`。標記之後每一行係空白分隔嘅七欄：`馬號 馬名 負磅 練馬師 騎師 檔位 賠率`。馬名、騎師、練馬師中間唔可以有空格。網頁 JSON 冇呢個限制。

### hist.csv

UTF-8，第一行係欄名。多出嚟嘅欄會忽略。

| 欄 | 說明 |
|---|---|
| `date` | 賽事日期。必須可以按時間排序。`YYYY-MM-DD` 或 `YYYYMMDD`（例如 `20250907`）都可以；唔好用 `DD/MM/YYYY`。 |
| `venue` | 馬場代碼。`HV` 先會當跑馬地（`hv=1`）；沙田請用 `ST`。 |
| `race` | 當日場次，同 `date`、`venue` 一齊識別一場。 |
| `no` | 馬號（當日出馬編號）。只用嚟數場內馬數，唔係註冊編號。 |
| `horse` | `馬名 (註冊編號)`，例如 `金鎗六十 (E486)`。括號前可以係普通空格或不斷行空格。括號前嘅名用來對近績；註冊編號唔入模。 |
| `pos` | 名次。`1` 係冠軍。`8 平頭馬` 會讀做 8。`WV`、`UR`、`PU`、`DNF`、`DISQ`、`WX` 等冇名次嘅代號會整行丟棄。三甲標籤係 `pos<=3`。 |
| `odds` | 獨贏小數賠率，必須大過 0。`odds<=0` 當缺值丟棄。 |
| `draw` | 檔位，數字。 |
| `wt` | 負磅（磅），數字。 |
| `jockey` | 騎師名。 |
| `trainer` | 練馬師名。 |
| `dist` | 途程（米）。空白當 1400。 |
| `cls` | 班次數字。空白會令擬合失敗。 |

例子：

```csv
date,venue,race,no,horse,pos,odds,draw,wt,jockey,trainer,dist,cls
2024-09-08,ST,1,1,金鎗六十 (E486),1,2.5,3,126,潘頓,蔡約翰,1600,1
```

`data/hist.csv` 會提交。其他賽果 CSV 唔提交，例外係 `data/incidents/` 競賽事件 CSV、`data/results/hkjc_results.csv` 同 `data/betsdb/betsdb_horses.csv`。`tp*.html` 同匯出嘅 `regression.json` 仍然忽略。

## 競賽事件報告

`scripts/incidents.py` 抓香港賽馬會「競賽事件報告」，一個賽日一頁，輸出一行一匹馬嘅 CSV。呢個只係資料工具，`regression/` 暫時未讀呢啲欄。

來源：

- 官方報告：`https://racing.hkjc.com/zh-hk/local/information/racereportfull?Date=YYYY/MM/DD`
- 有報告嘅賽日清單 JSON：`https://racing.hkjc.com/racing/information/json/DateList/RacingIncidentReport.aspx?lang=zh-hk`

依賴 `beautifulsoup4` 同 `lxml`。由 repo 根目錄：

```bash
pip install beautifulsoup4 lxml
python3 scripts/incidents.py 2026-11-11 HV -o out.csv
python3 scripts/incidents.py --list-dates
python3 scripts/incidents.py --hist data/hist.csv -o data/incidents/incidents_hist.csv
```

即係腳本自己嘅用法 `python3 incidents.py 2026-11-11 HV -o out.csv`（日期 `YYYY-MM-DD` 或 `YYYYMMDD`，馬場 `HV` 或 `ST`）。`--list-dates` 印官方賽日清單。`--hist` 按 `hist.csv` 每個 `date`+`venue` 逐個賽日抓，請求之間停 1–3 秒，逾時、連線失敗、HTTP 429／5xx 會以 2s、4s、8s、16s 加少少隨機時間再試。可選 `--source betsdb --horse 馬名` 或 `--code K028` 係按馬搜尋，冇賽日清單。

`2026-11-11` 跑馬地樣本：`data/incidents/incidents_20261111_HV.csv`（108 行，9 場）。

`data/hist.csv` 覆蓋 2025-09-07 至 2026-10-14，99 個賽日（沙田 58、跑馬地 41）。呢 99 日全部喺官方 DateList（清單共 107 日，由 2025-09-07 至 2026-11-11）；範圍內冇 DateList 有而 hist 冇嘅日期。抓取 99 日、0 失敗，合併檔 `data/incidents/incidents_hist.csv` 有 12213 行。旗標合計：trouble=5498、wide=1076、vet=785、nil=1902。逐日數字同對唔上嘅鍵喺 `data/incidents/coverage.md`。

旗標係 0/1，對住該行 `incident` 文字：

| 欄 | 點樣標 1 |
|---|---|
| `flag_trouble` | 受困、未能望空、受阻、擠迫、碰撞、失蹄、收慢避開等行程受阻 |
| `flag_wide` | 沒有遮擋、走外疊、走大外疊、走第三疊 |
| `flag_vet` | 必須通過獸醫檢驗、必須試閘、閘廂測試、不良於行、心律不正常、氣管內有很多血、流鼻血、喘鳴、獸醫報告增補 |
| `flag_nil` | 寫明「無特別報告」，而且上面三個旗標都係 0 |

### 接合 hist.csv（未接入模型）

事件 CSV 同 `data/hist.csv` 用 `date` + `venue` + `race` + 馬匹註冊編號接合。`hist.csv` 嘅 `horse` 係 `馬名 (註冊編號)`，例如 `電路一百 (K308)`；括號入面就係編號，馬名同括號之間可以係普通空格或者 NBSP。`regression` 已經用 `horse.str.extract(r"\((\w+)\)")` 拆成 `hcode`。事件 CSV 有獨立欄 `hcode`。呢份 hist 嘅 `date` 係 `YYYYMMDD`，事件 CSV 係 `YYYY-MM-DD`，接合前兩邊轉成同一格式，`race` 轉成整數字串。

實測（`data/incidents/incidents_hist.csv` 對 `data/hist.csv`）：

| | 對上 | 比率 |
|---|---:|---:|
| hist 全部行 | 11502 / 11583 | 99.30% |
| hist 有名次（`pos` 係數字） | 11366 / 11366 | 100% |
| 事件報告行 | 11502 / 12213 | 94.18% |

對唔上嘅 81 行 hist 全部係 `pos=WV`（賽前退出，報告冇獨立一行）。事件報告多出嘅 711 行係 hist 冇收嘅場：2025-11-15 沙田第 8 場整場 VOID，以及 2026-09-06 至 2026-10-14 其中 11 個賽日 hist 只得頭幾場。鍵冇重複。

報告寫嘅係呢一仗已經發生嘅事。入模用上一仗嘅旗標：按馬號時間序 `groupby(hcode).shift(1)`，避免本仗報告洩漏入當列。第一仗係缺值。模型暫時未讀 `prev_flag_*`。

```python
flag_cols = ["flag_trouble", "flag_wide", "flag_vet", "flag_nil"]
keys = ["date", "venue", "race", "hcode"]
merged = hist.merge(inc[keys + flag_cols], on=keys, how="left")
merged = merged.sort_values(["hcode", "date", "race"])
for col in flag_cols:
    merged[f"prev_{col}"] = merged.groupby("hcode")[col].shift(1)
```

`race` 接合前兩邊都轉成同一類型（事件 CSV 讀入係字串）。模型暫時未讀 `prev_flag_*`。

## 官方賽果（沿途走位、完成時間）

`scripts/hkjc_results.py` 對 `hist.csv` 每一場抓官方賽果頁（舊賽事會轉去 archive）：

`https://racing.hkjc.com/zh-hk/local/information/localresults?RaceNo=N&Racecourse=HV|ST&racedate=YYYY/MM/DD`

逐場請求，間隔 1–3 秒；逾時、連線失敗、HTTP 429／5xx 會再試。輸出 `data/results/hkjc_results.csv`，一行一匹馬，欄位有 `margin`（頭馬距離）、`running_pos`（沿途走位）、`finish_time`（完成時間）、`going`。用 `date` + `venue` + `race` + `hcode` 接合 hist。括號入面係編號；hist 日期 `YYYYMMDD` 要轉成 `YYYY-MM-DD`。唔會改寫 `hist.csv`，亦未接入模型。

```bash
python3 scripts/hkjc_results.py --hist data/hist.csv -o data/results/hkjc_results.csv
```

`data/hist.csv` 有 917 場。全部抓到，0 失敗，`data/results/hkjc_results.csv` 有 11583 行（同 hist 行數一樣）。每一行都有沿途走位、完成時間、頭馬距離。接合 `date`+`venue`+`race`+`hcode`：hist 11583/11583（100%），賽果行 11583/11583（100%）。退出馬（`pos=WV`）都在表入面，走位同時間係 `---`。逐場冇缺。詳情 `data/results/coverage.md`。

## betsdb 馬匹紀錄

`scripts/betsdb_horses.py` 對 hist 每個馬匹編號做一次唯讀搜尋：

`GET https://www.betsdb.com/hkjc-racing/public/?type=code&search=<CODE>`

只係呢個 GET。唔會 POST，唔會打開 `fetch.php`，亦唔會跟 `update_*`、training、keyword 連結。頁面張 23 欄表寫入 `data/betsdb/betsdb_horses.csv`（日期、馬場、場次、班次、途程、賽道、場地、馬名同編號、名次、評分、騎師、練馬師、檔位、負磅、排位體重、沿途走位、時間、獨贏賠率、prediction、result、競賽事件、parameters、confidence）。進度喺 `data/betsdb/fetch_log.csv`，再跑會跳過已抓嘅馬。每隻馬之間停 3–4.5 秒。遇到 HTTP 403、429 或 captcha 就停，唔會繼續打。

```bash
python3 scripts/betsdb_horses.py --hist data/hist.csv -o data/betsdb/betsdb_horses.csv
```

hist 有 1481 個馬匹編號。全部 GET 成功，0 失敗、0 被擋、冇空結果。`data/betsdb/betsdb_horses.csv` 有 13144 行。接合 `date`+`venue`+`race`+`hcode`：hist 11583/11583（100%）；betsdb 行 11583/13144（88.12%）；1481 隻馬都至少對上一次。多出嘅 1561 行係 hist 冇嘅出賽：100 行早過 2025-09-07，786 行遲過 2026-10-14，675 行日子喺範圍內但該場唔喺 hist。鍵冇重複。詳情 `data/betsdb/coverage.md`。模型未讀呢啲欄。

## 已知限制

- 網頁無法自己抓 HKJC 賠率（跨域／CSP），要貼上或另行更新。
- 連串彩池真實賠率冇抓，派彩係模型估算。
- 傷患旗標、跑道狀態（好地／黏地）要手動，網頁權重為手設。
- 小樣本檔位（例如 1800 米每檔僅 23 次）噪音大。
- 迴歸嘅三甲概率係獨立二元分類，未強制一場剛好三匹入三甲。`pm` 只係事後縮放。
- 騎師、練馬師、馬名對唔上字串就用後備值，模型唔會話你知邊個對唔上（網頁若果該場一個馬號都砌唔中，會喺表下面講）。
- 貼士 HTML 係原腳本指定嘅版面，唔係通用網頁。
- 全體三甲率有上面講嘅輕微時間洩漏。
- `data/hist.csv` 有 423 行班次 0 而且途程空白，擬合時當 1400 米。

## 開發

```bash
npm test
python -m regression.sanity_check
```

`npm test` 唔使安裝依賴。Python 檢查用合成賽果，唔使真 `hist.csv`，並且會對住原腳本嘅特徵算法對一次數。

網頁資料更新：直接改 `index.html` 內 `RACES`、`ONCC`、`PANEL`、`RA`、`JSTAT`、`TSTAT`、`DRAWTAB`、`SNAP`。

### 賽日賠率（每 5 分鐘）

```bash
node scripts/update_odds.mjs --date 2026-11-14 --venue ST
```

腳本向 `https://info.cld.hkjc.com/graphql/base/` POST `horseOddsQuery`（WIN、PLA、QIN、QPL，欄位同 hkjc-api 原文）同 `horsePoolQuery`。回應係 gzip。已開跑嘅場唔改賠率。結果查詢如果被 API 白名單拒絕，會寫一行說明，唔當失敗。成功會改 `index.html` 嘅 `/*ODDS_START*/` 區塊並重寫 `api/latest.json`。失敗 exit code 唔係 0。同一分鐘再跑會覆蓋同一個快照時間，唔會重複加一行。

賽事當日要把同一對檔案 commit 上 `main` 同 `claude/auto-flags`（bot 讀後者）。用 Git Data API，每個 branch 一個 commit：

1. `GET /repos/lokyilucky-lab/libby-horcejai/git/ref/heads/<branch>` 拿目前 commit SHA。
2. `GET /repos/.../git/commits/<sha>` 拿 `tree` SHA。
3. `POST /repos/.../git/blobs` 兩次，分別係 `index.html` 同 `api/latest.json` 嘅 base64 內容。
4. `POST /repos/.../git/trees`，`base_tree` 用第 2 步嘅 tree，加上兩個 blob（path 同 mode `100644`）。
5. `POST /repos/.../git/commits`，`parents` 係第 1 步嘅 SHA，`tree` 係新 tree。
6. `PATCH /repos/.../git/refs/heads/<branch>`，`sha` 係新 commit。唔好 force。

`main` 同 `claude/auto-flags` 各做一次。兩條 branch 如果 tree 唔同，就要各自用自己嘅 parent，唔好把其中一條 force 去另一條。

## 參考（只借方法，未複製代碼）

`Bobosky2005/hkjc-api`、`stevw-repo/HKJC-Horse-Racing-ML-Research-Project`、`sleepingarhat/tianxi-racing`。

## API（俾 bot 讀）

`npm run api` 由 index.html 生成 `api/latest.json`：當日每場嘅最新賠率快照、模型勝率、變動最大、大額資金排名、投注建議（位置Q、四連環排先，冇獨贏）、賽果同反思。每次更新賠率或賽果後都要重新生成並 commit。

repo 係 private，bot 要用 GitHub fine-grained token（只開呢個 repo 嘅 Contents: Read-only）讀：

```
GET https://api.github.com/repos/lokyilucky-lab/libby-horcejai/contents/api/latest.json?ref=claude/auto-flags
Authorization: Bearer <token>
Accept: application/vnd.github.raw+json
```
