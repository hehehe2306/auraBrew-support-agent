"""daily_risk.py 的測試：全部假帳戶、假代號、假股價，不連網。
用法（repo 根目錄）：python -m unittest private_app.test_daily_risk -v
"""
import json
import unittest

from experiments.test_portfolio_beta import prices
from private_app import daily_risk, market_data

SUMMARY = {"net_liquidation": 100000.0, "equity_with_loan_value": 100000.0,
           "maintenance_margin": 85000.0, "excess_liquidity": 15000.0, "gross_position_value": 300000.0}


def position(symbol="ZZA", value=300000.0, **over):
    p = {"contract_description": symbol, "position": 10, "market_value": value,
         "currency": "USD", "asset_class": "STK"}
    p.update(over)
    return p


class Fake:
    name = "Fake"

    def __init__(self, data):
        self.data, self.calls = data, []

    def monthly(self, symbol):
        self.calls.append(symbol)
        if symbol not in self.data:
            raise market_data.DataError(f"{symbol}：查不到")
        return self.data[symbol]


def fake_market(**over):
    """大盤和股票 ZZA 的月報酬相同 → Beta = 1。"""
    series = prices(30)
    data = {"SPY": series, "ZZA": series}
    data.update(over)
    return Fake(data)


def run(positions, client=None):
    return daily_risk.risk(SUMMARY, positions, client or fake_market(), "2099-01")


class Risk(unittest.TestCase):
    def test_matches_hand_calculation(self):
        r = run({"positions": [position()]})
        self.assertEqual(r["risk_status"], "ok")
        self.assertEqual(r["weighted_beta"], 1.0)
        self.assertEqual(r["risk_coefficient"], 3.0)  # 槓桿 3 × Beta 1
        self.assertEqual(r["market_drop_pct"], round(15000 / 215000 * 100, 4))  # EL / (V − MM) / Beta

    def test_output_has_no_symbols_or_amounts(self):
        for positions in ({"positions": [position()]}, {"positions": [position("QQFAKE")]}):
            text = json.dumps(run(positions), ensure_ascii=False)
            for secret in ("ZZA", "QQFAKE", "300000"):
                self.assertNotIn(secret, text)

    def test_lookup_failure_is_missing_not_filled_in(self):
        r = run({"positions": [position("QQFAKE")]})
        self.assertEqual(r["risk_status"], "missing")
        self.assertIsNone(r["risk_coefficient"])

    def test_unsupported_holdings_are_not_applicable_and_not_sent_out(self):
        for bad in (position(asset_class="OPT"), position(position=-1, value=-5.0), position(currency="JPY")):
            client = fake_market()
            r = run({"positions": [position(), bad]}, client)
            self.assertEqual(r["risk_status"], "na")
            self.assertEqual(client.calls, [])

    def test_no_positions_is_not_applicable_and_no_file_is_missing(self):
        self.assertEqual(run({"positions": []})["risk_status"], "na")
        self.assertEqual(run(None)["risk_status"], "missing")


if __name__ == "__main__":
    unittest.main()
