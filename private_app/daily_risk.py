"""每日排程的風險係數：讀同一次取得的帳戶摘要和持倉快照，用 Yahoo 月股價算持倉加權 Beta，
把比例併進 data/margin_reports/ 的 JSON。只在本機執行；只讀、只算、不下單、不給買賣建議。

對外只送出持倉的美股代號和 SPY（使用者 2026-12-05 同意）；不送數量、金額、帳號。
輸出和畫面都不含代號和金額。任何一檔抓不到或月數不足，整個風險係數標未取得，不補值。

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


def _result(status, note=None, beta=None, coefficient=None, drop=None, months=None):
    return {"risk_status": status, "risk_note": note, "weighted_beta": beta, "risk_coefficient": coefficient,
            "market_drop_pct": drop, "beta_min_months": months}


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
            return _result("missing", "持倉代號無法辨識、股價抓不到或月數不足")
        beta = out["beta"]
        coefficient = risk_coefficient.coefficient(summary, beta)
        drop, why = risk_coefficient.market_drop_to_zero(summary, beta)
    except (KeyError, TypeError):
        return _result("missing", "沒有持倉快照，或摘要、持倉缺欄位")
    return _result("ok", why or None, round(beta, 4), round(coefficient, 4),
                   None if drop is None else round(drop * 100, 4), min(r["months"] for r in out["rows"]))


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
