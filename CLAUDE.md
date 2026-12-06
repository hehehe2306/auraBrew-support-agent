# 專案指示:美股 IBKR 個人財務分析助理(期末專題)+ AuraBrew 客服 Agent(課程基礎考核)

使用者是學生(趙若軒,中央大學 115-1「AI Agent」課)。這個 repo 同時放兩件事:
1. **期末專題(主線)**:美股 IBKR 個人財務分析助理。讀模擬帳戶的餘額與持倉,稽查保證金等數字彼此對不對得上,解釋風險。
2. **課程基礎考核(已大致完成)**:AuraBrew 客服 Agent,在 Coze 上做,每週一份學習文件。

通用偏好(先講推理再下結論、有不同意見直接講、改動小而聚焦、不編造指令或來源)在使用者全域的 `~/.claude/CLAUDE.md`,這裡不重複。

## 專題硬性限制(任何情況都不能破)

- **分成兩個 agent,下單功能只屬於第二個**(2026-12-05 使用者決定):
  - **稽查助理(主線:本 repo + `ibkr-agent`),給自己下單的人:**只讀、只分析、不下單,不呼叫任何下單、改單、撤單功能。
  - **LiquidityGuard AI(桌面 `美股 AI-agnet (antigravity)` 資料夾,獨立專案),給想要幫忙下單的人:**可以有下單功能。AI 只把委託放進待核准清單,由人按按鈕才送出;只用模擬帳戶,不設定 `ALLOW_REAL_TRADING`。下單功能不搬進本 repo 或 `ibkr-agent`。
  - 開發時 Claude 自己不送單、不按送單按鈕;下單與槓桿水位由人決定。使用者本人可以在 IBKR 模擬帳戶手動建立持倉(2026-11-10 的決定)。
- **不給個人化投資建議。** 可以解釋保證金、利差怎麼算、稽查數字有沒有算錯、描述官方定義;不說該買、該賣、該加碼。
- **帳戶資料不進 repo,也不進共用 Google Sheet。** 公開 repo。不放帳號、餘額、持倉標的與數量、真實信箱、API key、token。文件裡的帳戶數字優先用比例;測試只用假數字。截圖用前先看過內容。
- **模擬帳戶。** 目前資料來源是 IBKR 模擬帳戶,不要在文件裡把它說成真實資金帳戶。
- **不用 Coze 當期末主體。** 老師明講用 Coze 起始分數較低。Coze 只留在課程練習。

## 專題的核心思路

- 以**帳戶資金流動性**為中心(老師的指引):流動性 → 維持保證金 → 購買力是一條因果鏈,是最值得驗算的地方。
- 驗算程式只能證明「欄位彼此對得上」,不能證明 IBKR 的保證金比例本身正確。寫文件時不要說成「證明正確」。
- 壓力測試的模型是簡化假設(多頭、同比例下跌、維持保證金成正比),不是 IBKR 的演算法,結果是粗估,不是會不會被強平的預測。
- **維持率**(2026-12-01 使用者確認):ELV ÷ 維持保證金,在 `stress_margin.py`。網頁有用到(2026-12-01 部署並實測);每日排程的比例 JSON 2026-12-05 起也輸出(使用者決定),不列入互相稽查。不要寫成 IBKR 的欄位。
- **風險係數**(2026-12-01 使用者選定):Σ(持倉市值 × Beta)÷ 淨值 = 槓桿 × 持倉加權平均 Beta。老師對「帳戶指標還是 Beta」的回覆是「自己問ai」,所以這是使用者選的定義,不要寫成老師或 IBKR 的定義。只適用簡化模型(多頭、持倉跌幅 = Beta × 大盤跌幅)。**個股 Beta(2026-12-05 使用者定案):對 SPY、月報酬、最多 60 個月且至少 24 個月。**
- **缺 Beta 時(2026-12-06 使用者決定)**:不補預設值、不給單一數字,只給區間。下限 = 缺的 Beta 以 0 計(假設不為負);上限 = 「樣本內參考上限」(月報酬標準差比,至少 12 個月),只界住那段樣本的 Beta,**不要寫成「嚴格上界」或保證**。不取絕對值;加權 Beta 為負時標「超出簡化模型」。
- **使用者自己的警戒線(2026-12-05):在簡化模型下,大盤跌不到 20% 超額流動性就歸零時,回頭檢查。這是個人提醒,不是安全標準,程式不下判斷。**2026-12-06 起,風險係數是 `partial`(有股票缺 Beta、只給區間)時不套這條警戒線:缺 Beta 的上限很寬,最快端幾乎一定小於 1%,每天觸發沒有資訊量(使用者決定;假資料實測最快端 0.977%)。

## 資料夾

| 路徑 | 內容 |
| --- | --- |
| `experiments/check_margin.py`、`stress_margin.py` | IBKR 保證金欄位稽查與壓力測試(只用標準函式庫) |
| `experiments/risk_coefficient.py` | 風險係數(槓桿調整後 Beta)與大盤破線距離;Beta 由呼叫者給,程式不抓資料。練習網頁有用到(2026-12-01 部署並實測);每日排程 2026-12-05 起由 `private_app/daily_risk.py` 呼叫 |
| `experiments/portfolio_beta.py` | 持倉加權 Beta(占比分母是持倉總市值),以及從每月還原股價算個股 Beta;不抓資料。公開和私人網頁共用。2026-12-06 起(使用者決定)新增:Beta 算不出來(不足 24 個月)時不補值,改給「樣本內參考上限」(月報酬波動度比,至少 12 個月)並讓整體只給區間(`weighted_beta_range`);只有私人網頁和每日排程用,公開網頁的 `parse_holdings` 沒改 |
| `experiments/check_fx_margin.py` | 外匯餘額保證金驗算(照 IBKR 知識庫 KB970 範例;只驗官方範例那一種情況,折減率由呼叫者給) |
| `experiments/guardrail.py` | 程式版前端護欄(詞表比對、隨機標籤隔離、LLM 輸出格式錯誤時封鎖);不呼叫模型,詞表由呼叫者給 |
| `experiments/cross_check.py` | 兩個獨立算法互相稽查:把 Python 驗算的比例(只有比例與通過/不通過)和 ibkr-agent 的 metrics/stress JSON 逐項比對;容許差暫定 |
| `webapp/` | 期末練習網頁(Streamlit):同學輸入假數字 → 驗算 → 寫一列到 Google Sheet;寫入走 Apps Script(`apps_script.gs`);`logic.py` 有單元測試;2026-11-23 部署後用三組範例實測寫入測試 Sheet 成功(見 `webapp/README.md`) |
| `private_app/` | 私人網頁(使用者 2026-12-02 決定分成兩個 app):輸入代號和占比,抓股價算 Beta。來源啟動時選:直接按 Enter 用 Yahoo(非官方網址、標準函式庫、不用金鑰,2026-12-02 使用者問了之後加的),或輸入 Alpha Vantage 金鑰。**只在本機 `127.0.0.1` 執行,不能部署;金鑰只放在記憶體,不寫檔案或 Sheet。**用假股價測過;Yahoo 2026-12-02 用真實資料跑過(公開代號、測試占比),和 Yahoo 報價頁的 5 年月 Beta 差 0.02～0.03;Alpha Vantage 還沒用真實金鑰測(見 `private_app/README.md`) |
| `experiments/check_facts.py` | AuraBrew 手冊與事實表的一致性檢查 |
| `experiments/test_*.py` | 對應的單元測試(只用假數字) |
| `knowledge/` | AuraBrew 手冊與事實表(客服時期);課程列表 |
| `prompts/` | Coze 用的 Prompt 與 Chatflow 備份 |
| `docs/drafts/` | 各週學習文件、IBKR 學習方向綱要、IBKR 驗算結果 |
| `docs/老師評語_繳交檢核清單.md` | **老師評語統整與每次繳交前的檢核清單,寫文件前後都要對照** |
| `docs/assets/` | 學習文件截圖(依單元分資料夾) |

## 怎麼跑

```
python -m unittest experiments.test_check_margin experiments.test_stress_margin experiments.test_check_facts experiments.test_check_fx_margin experiments.test_guardrail experiments.test_cross_check experiments.test_risk_coefficient experiments.test_portfolio_beta webapp.test_logic private_app.test_private_app private_app.test_daily_risk -v
python experiments/check_margin.py summary.json
python experiments/check_facts.py
```

這台機器的 Python 在 `C:\Users\User\Tools\Python\python-3.15.2-embed\python.exe`(python.org 簽章的免安裝版、沒進 PATH、沒有 pip;跑測試的指令見該資料夾的 `README_請先看我.txt`)。機器上另有 uv 的 Python 3.15,但 **Windows 智慧型應用程式控制會擋它**(未簽章的 `python315.dll`,2026-11-22 查證),不要用。這個免安裝版不會把目前資料夾加進 import 路徑,用 `-m unittest` 時要先 `sys.path.insert(0, '.')`(見 README)。

從 repo 根目錄執行。只用標準函式庫,不需要安裝套件(`rag_retrieval.py` 例外,需要 sentence_transformers 與 bge-m3)。`summary.json` 是帳戶摘要,**不要 commit**。這台機器的 Python 路徑不固定,找不到 `python` 時先確認,不要假設。

## 寫學習文件時(對照 `docs/老師評語_繳交檢核清單.md`)

- **期末報告(2026-12-01 起)先放用途和實際畫面,再放真實用戶回饋,最後才寫技術設計。**老師說不要一開頭就講技術;沒有回饋就寫沒有,不要編。這一點優先於下面的「截圖放文末」。
- **結論放第一段**(3～5 句:做了什麼實驗、什麼反直覺的發現、最終結論),關鍵處粗體。
- **先思想、後求證**:截圖放文末附圖;開頭簡要重述期末專題目標。
- 專有名詞用自己的話定義,說明名詞關聯。標明**查證**(讀過來源)與**推論**(自己的判斷);沒讀過原文的不要寫成讀過。
- 缺點要追問「業界會不會碰到、怎麼解」;LLM 會錯,要談架構層面的容錯。
- 測試減量:每個測試先寫它要回答的觀念問題,答完就停;平台問題(Coze)只記一行。
- 要成本意識:Token 怎麼燒、誰付錢。
- 驗證要誠實:發現測試無效就寫出來;單次觀察不說成穩定。

## 展示要求(期末用 Claude Code 時,老師要看得到)

老師要求能展示**指示、背景資訊、記憶、排程**:
- 指示 = 本檔。
- 背景資訊 = `knowledge/` 與 `docs/drafts/IBKR*.md`(IBKR 背景檔尚未整理成一組)。
- 記憶 = Claude 的專案記憶(本專案與 `ibkr-agent` 各有一組)。
- 排程 = 兩個 Claude 排程任務:週二到週六 07:30 `ibkr-agent` 健檢→壓力測試→趨勢→Python 驗算讀同一份快照(只存比例到本專案 `data/margin_reports/`)→兩邊互相稽查、每週日對照檢核清單。原本 06:30 的 Python 驗算排程 2026-11-29 停用(兩邊各讀一次帳戶,讀到的不是同一份資料;快照由 `ibkr-agent` 的 hook 存,見其 README)。
- 另需:網頁互動 + 資料寫進老師給的 Google Sheet(2026-11-23 已部署並用自己的測試 Sheet 實測;老師的 Sheet 待問)。

## 還沒決定、不要自己決定

- (無)每日風險係數的資料來源已於 2026-12-05 決定:自動向 Yahoo 抓;`private_app/daily_risk.py` 已寫好,2026-12-05 已接上 07:30 排程,手動執行一次成功。
- 期末主體是否確定用 Claude Code(`ibkr-agent`)。
- 練習網頁寫進哪一份 Sheet、欄位格式(待問老師);每日比例能不能放進共用 Sheet。

## 已決定(補記)

- 2026-12-02:**分成兩個 app**(使用者決定)。公開網頁由使用者自己填 Beta,**不抓股價**;自動抓股價只放在私人網頁,因為沒有找到明確允許公開網頁共用的免費個股資料。
- 2026-11-19:**外匯可以納入專題**(使用者決定;老師 11/18 建議研究外匯)。範圍:**讀懂、驗算、當資料面三者都要**(2026-11-19 使用者決定);驗算程式與資料來源怎麼做還沒定。讀書筆記見 `docs/drafts/IBKR外匯保證金_讀書筆記.md`。主線的外匯下單仍由使用者本人手動,Agent 與程式不下單(第二個 agent 的換匯功能依上面的兩個 agent 規則)。
- 2026-11-23:**期末網頁採「練習型」+ Streamlit Community Cloud**(使用者決定)。同學輸入**假的**帳戶摘要數字,網頁用 `experiments/` 的驗算算出結果,寫一列到 Google Sheet;不碰真實帳戶、不呼叫模型。對話型(網頁上問 Agent)放第二階段。選項比較見 `docs/drafts/期末網頁與GoogleSheet_選項.md`。
