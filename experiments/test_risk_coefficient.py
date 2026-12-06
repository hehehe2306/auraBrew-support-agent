"""risk_coefficient.py 的測試：全部使用假數字，預期值是手算的。
用法：python -m unittest experiments.test_risk_coefficient -v
"""
import unittest

from experiments import risk_coefficient as rc


def near_break(**over):
    """假帳戶：淨值 100000、持倉 300000、維持保證金 85000、超額流動性 15000。"""
    s = {
        "net_liquidation": 100000.0,
        "equity_with_loan_value": 100000.0,
        "maintenance_margin": 85000.0,
        "excess_liquidity": 15000.0,
        "gross_position_value": 300000.0,
    }
    s.update(over)
    return s


class Coefficient(unittest.TestCase):
    def test_is_leverage_times_beta(self):
        # 300000 * 1.5 / 100000 = 4.5
        self.assertAlmostEqual(rc.coefficient(near_break(), 1.5), 4.5)

    def test_equals_nlv_loss_per_market_move(self):
        # 不靠公式：大盤跌 1%，持倉跌 1.5%，損失 300000 * 0.015 = 4500，占淨值 4.5%
        loss = 300000 * (0.01 * 1.5)
        self.assertAlmostEqual(rc.coefficient(near_break(), 1.5) * 0.01, loss / 100000)

    def test_same_beta_different_leverage_gives_different_coefficient(self):
        low = near_break(gross_position_value=30000.0)
        self.assertAlmostEqual(rc.coefficient(low, 1.5), 0.45)

    def test_non_positive_nlv_is_none(self):
        self.assertIsNone(rc.coefficient(near_break(net_liquidation=0.0), 1.5))


class Range(unittest.TestCase):
    def test_range_is_leverage_times_each_end(self):
        # 槓桿 3：Beta 0.6 ～ 1.4 → 1.8 ～ 4.2
        low, high = rc.coefficient_range(near_break(), 0.6, 1.4)
        self.assertAlmostEqual(low, 1.8)
        self.assertAlmostEqual(high, 4.2)

    def test_no_upper_limit_stays_none(self):
        low, high = rc.coefficient_range(near_break(), 0.6, None)
        self.assertAlmostEqual(low, 1.8)
        self.assertIsNone(high)

    def test_non_positive_nlv_is_none_for_both(self):
        self.assertEqual(rc.coefficient_range(near_break(net_liquidation=0.0), 0.6, 1.4), (None, None))

    def test_negative_beta_is_out_of_model_but_zero_and_positive_are_not(self):
        self.assertIn("超出簡化模型", rc.out_of_model_reason(-0.2))
        for beta in (0.0, 0.3, 2.0):
            self.assertIsNone(rc.out_of_model_reason(beta))

    def test_negative_beta_keeps_its_sign(self):
        self.assertAlmostEqual(rc.coefficient(near_break(), -0.5), -1.5)


class MarketDrop(unittest.TestCase):
    def test_matches_hand_calculation(self):
        # 持倉跌 15000/215000 = 6.98% 歸零；Beta 1.5 時大盤跌 4.65% 就到
        d, _ = rc.market_drop_to_zero(near_break(), 1.5)
        self.assertAlmostEqual(d, 15000 / 215000 / 1.5)

    def test_excess_is_zero_when_recomputed_from_market_drop(self):
        # 不靠公式，從大盤跌幅重算持倉、ELV、維持保證金
        m, _ = rc.market_drop_to_zero(near_break(), 1.5)
        v = 300000 * (1 - 1.5 * m)
        elv = 100000 - (300000 - v)
        mm = 85000 * v / 300000
        self.assertAlmostEqual(elv - mm, 0.0, places=6)

    def test_low_beta_beyond_100_percent_is_not_applicable(self):
        # 持倉跌 6.98%，Beta 0.05 → 大盤要跌 139.5%，沒有意義
        d, why = rc.market_drop_to_zero(near_break(), 0.05)
        self.assertIsNone(d)
        self.assertIn("100%", why)

    def test_zero_or_negative_beta_is_not_applicable(self):
        for beta in (0.0, -0.5):
            d, why = rc.market_drop_to_zero(near_break(), beta)
            self.assertIsNone(d)
            self.assertIn("Beta", why)

    def test_already_below_zero_stays_zero_whatever_beta(self):
        # 超額流動性已經 <= 0 是現況，和 Beta 無關，不能因為 Beta <= 0 變成「不適用」
        for beta in (1.5, 0.0, -0.5):
            d, why = rc.market_drop_to_zero(near_break(excess_liquidity=-1.0), beta)
            self.assertEqual(d, 0.0)
            self.assertIn("已經", why)

    def test_position_model_reason_is_passed_through(self):
        s = near_break(gross_position_value=0.0, maintenance_margin=0.0)
        d, why = rc.market_drop_to_zero(s, 1.5)
        self.assertIsNone(d)
        self.assertIn("沒有持倉", why)


if __name__ == "__main__":
    unittest.main()
