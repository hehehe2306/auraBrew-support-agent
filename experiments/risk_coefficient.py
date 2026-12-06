"""風險係數（槓桿調整後 Beta）：大盤變動時，淨值大約放大幾倍。只讀、只算、不下單、不給買賣建議。

定義（使用者 2026-12-01 選定；不是 IBKR 的欄位，也不是唯一的定義）：
  風險係數 = Σ(持倉市值 × 各持倉 Beta) ÷ 淨值 = 槓桿 × 持倉加權平均 Beta
  加權方式是「持倉市值占持倉總市值」。例：係數 4.5，在模型下大盤跌 1%，淨值約跌 4.5%。

為什麼不用維持保證金比例：老師把風險係數和流動性、維持率、槓桿分開列，
用保證金比例會和維持率重複；只用 Beta 又看不到槓桿。

模型限制（疊在 stress_margin 的假設上）：
  1. 只看大盤這一個因素、線性：持倉跌幅 = Beta × 大盤跌幅，不含個股自己的漲跌。
  2. Beta 由呼叫者提供，程式不抓、不驗證；它來自歷史資料，會隨期間與基準指數改變。
  3. 只適用多頭；維持保證金仍假設與持倉總市值成正比（各持倉 Beta 與保證金比例不同時只是近似）。
  所以結果是粗估，不能當作會不會被強制平倉的預測。多高算太高由人決定，程式不下判斷。

部分持倉沒有 Beta（不足 24 個月）時，不給單一數字，只給區間（coefficient_range）；不取絕對值，
加權 Beta 為負時標示超出模型（out_of_model_reason）。2026-12-06 使用者決定。
"""
from experiments import stress_margin


def coefficient(s, beta):
    """槓桿 × 持倉加權平均 Beta。淨值 <= 0 時沒有意義，回 None。"""
    lev = stress_margin.leverage(s)
    return None if lev is None else lev * beta


def coefficient_range(s, beta_low, beta_high):
    """部分持倉沒有 Beta 時的風險係數區間 (低, 高)。beta_high 是 None（沒有上限）時，高也是 None。
    淨值 <= 0 時兩個都是 None。低端假設缺的 Beta >= 0，見 portfolio_beta.weighted_beta_range。"""
    lev = stress_margin.leverage(s)
    if lev is None:
        return None, None
    return lev * beta_low, None if beta_high is None else lev * beta_high


def out_of_model_reason(beta):
    """持倉加權 Beta 為負時，持倉會在大盤上漲時虧損，超出「持倉跌幅 = Beta × 大盤跌幅、只看下跌」的簡化模型。
    回傳原因文字；沒問題回 None。係數仍照符號算，不取絕對值。"""
    if beta < 0:
        return "持倉加權 Beta 為負，超出簡化模型（多頭、跟大盤同向），不輸出大盤破線距離"
    return None


def market_drop_to_zero(s, beta):
    """大盤跌多少，超額流動性會降到 0。回傳 (跌幅, 說明)；跌幅為 0~1 的小數，或 None（不適用）。"""
    d, why = stress_margin.drop_to_zero_excess(s)
    if d is None or d == 0.0:
        return d, why
    if beta <= 0:
        return None, "Beta 不大於 0，在這個模型下大盤下跌不會讓持倉下跌"
    m = d / beta
    if m >= 1:
        return None, "即使大盤跌 100%，在這個模型下超額流動性仍不會低於 0"
    return m, ""
