"""每日排程的風險係數：讀同一次取得的帳戶摘要和持倉快照，用 Yahoo 月股價算持倉加權 Beta，
把比例併進 data/margin_reports/ 的 JSON。只在本機執行；只讀、只算、不下單、不給買賣建議。

對外只送出持倉的美股代號和 SPY（使用者 2026-12-05 同意）；不送數量、金額、帳號。
輸出和畫面都不含代號和金額。代號無法辨識或任何一檔股價抓不到，整個風險係數標未取得（missing）。
有幾檔月數不足（沒有 Beta）時不補值，也不給單一數字，只給區間（partial，2026-12-06 使用者決定）；
加權 Beta 為負時標 out_of_model，係數照符號算、不輸出破線距離。

用法（repo 根目錄）：
  python private_app/daily_risk.py --summary 摘要快照 --positions 持倉快照 --out 比例.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import risk_coefficient, stress_margin  # noqa: E402
from private_app import app, market_data  # noqa: E402


def _result(status, note=None, beta=None, coefficient=None, drop=None, months=None, **extra):
    """extra：只有 status 是 partial 時才有值的欄位（欄位固定，沒有值就是 None）。"""
    r = {"risk_status": status, "risk_note": note, "weighted_beta": beta, "risk_coefficient": coefficient,
         "market_drop_pct": drop, "beta_min_months": months, "coverage_pct": None,
         "risk_coefficient_low": None, "risk_coefficient_high": None,
         "market_drop_pct_min": None, "market_drop_pct_max": None}
    r.update(extra)
    return r


def _pct(x):
    return None if x is None else round(x * 100, 4)


def _partial(summary, out):
    """有幾檔沒有 Beta：不給單一數字，只給區間。缺 Beta 的占比、區間都是比例，不含代號和金額。"""
    low, high = out["beta_range"]
    c_low, c_high = risk_coefficient.coefficient_range(summary, low, high)
    reason = risk_coefficient.out_of_model_reason(low)
    notes = [f"{len(out['missing'])} 檔沒有 Beta（不足 24 個月等），只給區間：下限以缺的 Beta = 0 計（假設不為負），"
             "上限是樣本內參考上限，不是保證"]
    drop_min = drop_max = None
    if reason:
        notes.append(reason)
    else:
        # 加權 Beta 越高，大盤越小的跌幅就讓超額流動性歸零；沒有上限時只有最快端不知道
        drop_min, _ = risk_coefficient.market_drop_to_zero(summary, high) if high is not None else (None, "")
        drop_max, _ = risk_coefficient.market_drop_to_zero(summary, low)
    return _result("partial", "；".join(notes),
                   months=min((r["months"] for r in out["rows"]), default=None),
                   coverage_pct=_pct(out["coverage"]),
                   risk_coefficient_low=None if c_low is None else round(c_low, 4),
                   risk_coefficient_high=None if c_high is None else round(c_high, 4),
                   market_drop_pct_min=_pct(drop_min), market_drop_pct_max=_pct(drop_max))


def risk(summary, positions, client, current_month):
    """positions：get_account_positions 的回傳（{"positions": [...]}），沒有快照就給 None。"""
    try:
        held = [p for p in positions["positions"] if p["position"] != 0]
        if not held:
            return _result("na", "沒有持倉")
        if any(p["asset_class"] != "STK" or p["currency"] != "USD" or p["position"] < 0 or p["market_value"] <= 0
               for p in held):
            return _result("na", "持倉含非美元股票或空頭部位，這個模型不適用")
        total = sum(p["market_value"] for p in held)
        rows = [(p["contract_description"], f"{p['market_value'] / total * 100:.8f}") for p in held]
        if stress_margin.leverage(summary) is None:
            return _result("na", "淨值不大於 0")
        out = app.calculate(client, rows, "", current_month)
        if out["errors"]:  # 原始訊息含代號，不寫出去
            return _result("missing", "持倉代號無法辨識或股價抓不到")
        if out["beta"] is None:
            return _partial(summary, out)
        beta = out["beta"]
        coefficient = risk_coefficient.coefficient(summary, beta)
        reason = risk_coefficient.out_of_model_reason(beta)
        drop, why = (None, reason) if reason else risk_coefficient.market_drop_to_zero(summary, beta)
    except (KeyError, TypeError):
        return _result("missing", "沒有持倉快照，或摘要、持倉缺欄位")
    return _result("out_of_model" if reason else "ok", why or None, round(beta, 4), round(coefficient, 4),
                   _pct(drop), min(r["months"] for r in out["rows"]))


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--positions", required=True)
    ap.add_argument("--out", required=True, help="cross_check.py export 寫出的比例 JSON，會在裡面加欄位")
    a = ap.parse_args(argv)
    ratios, summary = _load(a.out), _load(a.summary)
    if ratios is None or summary is None:
        print("未取得：找不到比例 JSON 或摘要快照")
        return 1
    added = risk(summary, _load(a.positions), market_data.YahooClient(), market_data.current_us_month())
    ratios.update(added)
    Path(a.out).write_text(json.dumps(ratios, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(added, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
