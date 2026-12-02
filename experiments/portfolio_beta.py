"""持倉加權 Beta，以及從每月股價算個股 Beta。只算數字，不抓資料、不下單、不給買賣建議。

加權 Beta = Σ(占持倉總市值的比例 × 個股 Beta)。占比的分母是持倉總市值，不是淨值；
用淨值當分母會把槓桿算兩次（風險係數已經乘過槓桿，見 risk_coefficient.py）。只適用多頭。

個股 Beta（2026-12-02 先採用的建議值，使用者之後可以改）= 共變異數(股票月報酬, 大盤月報酬) ÷ 變異數(大盤月報酬)
  - 月報酬用還原收盤價算；還沒結束的月份不用。
  - 看最近 60 個月，有幾個月用幾個月，但至少要 24 個月；不足就不算，不補值。
  - 股票和大盤只比較相同的月份；缺月份時不會把兩個月合成一個月。
  - 最新月份的日期要和大盤相同，避免用到已下市或沒更新的資料。
Beta 是歷史估計，換期間、指數或報酬頻率就會不同；月份越少越不穩定。
"""
import math

MIN_MONTHS = 24
MAX_MONTHS = 60
WEIGHT_TOLERANCE = 0.1  # 占比加總和 100% 最多差 0.1 個百分點（只容許四捨五入）


class BetaError(ValueError):
    """算不出可用的 Beta。訊息可以直接顯示給使用者。"""


def _number(text):
    try:
        x = float(text)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def parse_weights(raw_rows):
    """raw_rows：[(名稱, 占比文字), ...]。整列空白就略過。回傳 ([(名稱, 占比%)], 錯誤)；有錯誤時清單是空的。"""
    rows, errors, seen = [], [], set()
    for i, (name, weight) in enumerate(raw_rows, 1):
        name, weight = (name or "").strip(), (weight or "").strip()
        if not name and not weight:
            continue
        if not name:
            errors.append(f"第 {i} 檔：未填名稱")
        elif name in seen:
            errors.append(f"第 {i} 檔：{name} 重複了，請合併成一列")
        seen.add(name)
        w = _number(weight.removesuffix("%").strip())
        if w is None:
            errors.append(f"第 {i} 檔：占比未填或不是數字")
        elif w <= 0:
            errors.append(f"第 {i} 檔：占比要大於 0（只支援多頭）")
        rows.append((name, w))
    if not rows:
        errors.append("持倉明細：至少要填一檔")
    if errors:
        return [], errors
    total = sum(w for _, w in rows)
    if abs(total - 100) > WEIGHT_TOLERANCE + 1e-9:
        return [], [f"占比加總是 {total:.2f}%，要等於 100%。占比 = 這一檔市值 ÷ 持倉總市值（不是 ÷ 淨值）"]
    return rows, []


def parse_holdings(raw_rows):
    """raw_rows：[(名稱, 占比文字, Beta 文字), ...]。回傳 ([(名稱, 占比%, Beta)], 錯誤)；有錯誤時清單是空的。"""
    raw_rows = [tuple((x or "").strip() for x in row) for row in raw_rows]
    betas, errors = [], []
    for i, (name, weight, beta) in enumerate(raw_rows, 1):
        if not (name or weight or beta):
            continue
        b = _number(beta)
        if b is None:
            errors.append(f"第 {i} 檔：Beta 未填或不是數字")
        if not (name or weight):  # 只填了 Beta；parse_weights 會把這一列當成空白
            errors.append(f"第 {i} 檔：未填名稱和占比")
        betas.append(b)
    rows, weight_errors = parse_weights([(n, w) for n, w, _ in raw_rows])
    if errors or weight_errors:
        return [], weight_errors + errors
    return [(n, w, b) for (n, w), b in zip(rows, betas)], []


def weighted_beta(rows):
    """rows：parse_holdings 的結果。"""
    return sum(w / 100 * b for _, w, b in rows)


def complete_months(prices, current_month):
    """拿掉還沒結束的月份。prices：{'YYYY-MM-DD': 還原收盤價}；current_month：'YYYY-MM'。"""
    return {d: p for d, p in prices.items() if d[:7] < current_month}


def _month_index(date):
    return int(date[:4]) * 12 + int(date[5:7]) - 1


def beta_from_prices(stock, market, min_months=MIN_MONTHS, max_months=MAX_MONTHS):
    """stock、market：每月一筆的 {'YYYY-MM-DD': 還原收盤價}，先用 complete_months 處理過。

    回傳 {'beta', 'months', 'start', 'end'}；start、end 是第一筆和最後一筆報酬的月份。
    """
    if not stock or not market or max(stock) != max(market):
        raise BetaError("最新月份的資料和大盤對不上，可能已下市或資料還沒更新")
    last = _month_index(max(market))
    # 日期要完全相同才算同一個月底
    by_month = {_month_index(d): d for d in stock if d in market}
    pairs = []
    for m in range(last - max_months + 1, last + 1):
        if m in by_month and m - 1 in by_month:
            now, prev = by_month[m], by_month[m - 1]
            pairs.append((now[:7], stock[now] / stock[prev] - 1, market[now] / market[prev] - 1))
    n = len(pairs)
    if n < min_months:
        raise BetaError(f"只有 {n} 個月的報酬，至少要 {min_months} 個月")
    mean_s = sum(s for _, s, _ in pairs) / n
    mean_m = sum(m for _, _, m in pairs) / n
    var = sum((m - mean_m) ** 2 for _, _, m in pairs)
    if var < 1e-12:
        raise BetaError("大盤報酬沒有變化，算不出 Beta")
    cov = sum((s - mean_s) * (m - mean_m) for _, s, m in pairs)
    return {"beta": cov / var, "months": n, "start": pairs[0][0], "end": pairs[-1][0]}
