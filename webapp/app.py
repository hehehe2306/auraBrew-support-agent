"""期末練習網頁（Streamlit）：同學輸入假的帳戶摘要數字 → 驗算 → 顯示結果 → 寫一列到 Google Sheet。

計算與資料整理都在 logic.py（有單元測試）；這個檔只負責畫面與寫 Sheet。
本機沒有可用的 Streamlit（見 webapp/README.md），這個檔案沒有在本機跑過。
"""
import streamlit as st

import logic

st.set_page_config(page_title="保證金欄位驗算練習", page_icon="🧮")
st.title("保證金欄位驗算練習")
st.caption("中央大學 AI Agent 課期末專題「美股 IBKR 個人財務分析助理」的練習頁。")
st.warning("**請只輸入假的數字**。不要輸入真實帳戶的金額；你按下驗算後，帳戶數字、暱稱和加權 Beta 會記錄到課程的 Google Sheet（持倉明細不會）。")

st.markdown(
    "這一頁檢查幾個保證金欄位**彼此對不對得上**（依 IBKR 官方定義），並用簡化模型估算持倉同比例下跌多少時，"
    "超額流動性會降到 0。它只能說明欄位之間的關係，**不能證明任何券商的數字正確，也不是投資建議**。"
)

example = st.selectbox("帶入範例（都是假數字）", ["（自己填）"] + list(logic.EXAMPLES))
preset = logic.EXAMPLES.get(example, {})
# 放在表單外面，切換後下面的欄位才會馬上改變
beta_mode = st.radio("Beta 的輸入方式", [logic.MODE_DIRECT, logic.MODE_HOLDINGS], horizontal=True)

with st.form("inputs"):
    raw = {}
    cols = st.columns(2)
    for i, (name, label, helptext) in enumerate(logic.FIELDS):
        default = "" if name not in preset else f"{preset[name]:,.0f}"
        raw[name] = cols[i % 2].text_input(label, value=default, help=helptext, key=f"{example}-{name}")
    beta_raw, holdings = "", []
    if beta_mode == logic.MODE_DIRECT:
        beta_default = str(logic.EXAMPLE_BETAS[example]) if example in logic.EXAMPLE_BETAS else ""
        beta_raw = st.text_input(
            "持倉加權平均 Beta（選填）", value=beta_default, key=f"{example}-beta",
            help="模型假設：大盤漲跌 1% 時，持倉平均漲跌幾 %（以持倉市值加權）。沒填就不算風險係數。請填假設值。")
    else:
        st.markdown(
            f"**持倉明細（最多 {logic.MAX_HOLDINGS} 檔）**：請用假名稱和假數字，不要填真實持倉。"
            "占比 = 這一檔市值 ÷ **持倉總市值**（不是 ÷ 淨值），加總要是 100%。"
            "明細只用來計算，不會寫進 Google Sheet；Sheet 只記錄算出來的加權 Beta。")
        for i in range(logic.MAX_HOLDINGS):
            c = st.columns(3)
            # 標題每一列都不同，用螢幕閱讀器也分得出是第幾檔
            holdings.append((
                c[0].text_input(f"第 {i + 1} 檔名稱", placeholder="例：股票甲", key=f"holding-name-{i}", max_chars=20),
                c[1].text_input(f"第 {i + 1} 檔占比（%）", placeholder="例：60", key=f"holding-weight-{i}", max_chars=12),
                c[2].text_input(f"第 {i + 1} 檔 Beta", placeholder="例：1.8", key=f"holding-beta-{i}", max_chars=12),
            ))
    nickname = st.text_input("暱稱（選填，不要填信箱或真名）", max_chars=logic.NICKNAME_MAX)
    submitted = st.form_submit_button("驗算")

if submitted:
    values, errors = logic.parse_inputs(raw)
    beta, beta_steps, beta_errors = logic.resolve_beta(beta_mode, beta_raw, holdings)
    errors += beta_errors
    if errors:
        st.error("有欄位需要修正，沒有計算也沒有記錄：\n\n" + "\n".join("- " + e for e in errors))
    else:
        result = logic.run(values, beta)
        for step in beta_steps:
            st.text(step)  # 名稱是使用者輸入的文字，用純文字顯示，不當成 Markdown
        for line in logic.summary_lines(result):
            st.write(line)
        st.caption("簡化模型：所有持倉同比例下跌、維持保證金與持倉市值成正比；風險係數另外假設持倉跌幅 = Beta × 大盤跌幅。不是券商的演算法，也不能預測會不會被強制平倉。")

        # 寫入走 Apps Script 網頁應用程式（webapp/apps_script.gs），不需要服務帳戶金鑰。
        try:
            cfg = st.secrets["sheet"]
            url, token = cfg["webapp_url"], cfg["token"]
        except Exception:
            cfg = None
        if not cfg:
            st.info("尚未設定 Google Sheet，這次沒有記錄。")
        else:
            try:
                import json
                import urllib.request

                body = json.dumps(logic.sheet_payload(values, result, nickname, token), ensure_ascii=False).encode("utf-8")
                req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    answer = json.loads(resp.read().decode("utf-8"))
                if answer.get("ok"):
                    st.success("已記錄到 Google Sheet。")
                else:
                    st.error(f"記錄到 Google Sheet 失敗：{answer.get('error', '未知原因')}")
            except Exception as exc:  # 寫不進去時不影響驗算結果，只提示
                st.error(f"記錄到 Google Sheet 失敗：{type(exc).__name__}")
