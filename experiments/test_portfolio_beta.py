"""portfolio_beta.py 的測試：全部使用假數字。
用法：python -m unittest experiments.test_portfolio_beta -v
"""
import unittest

from experiments import portfolio_beta as pb


def month_ends(n, last=(2026, 11)):
    """n 個連續月份的假月底日期（都用 28 日），由舊到新，最後一個是 last。"""
    y, m = last
    total = y * 12 + (m - 1)
    return [f"{t // 12:04d}-{t % 12 + 1:02d}-28" for t in range(total - n + 1, total + 1)]


def market_return(i):
    return (0.02, -0.01, 0.03, -0.02, 0.01)[i % 5]


def prices(n_returns, beta=1.0, alpha=0.0, last=(2026, 11)):
    """股票報酬剛好等於 alpha + beta × 大盤報酬，所以正確的 Beta 就是 beta。"""
    dates = month_ends(n_returns + 1, last)
    out, p = {dates[0]: 100.0}, 100.0
    for i, d in enumerate(dates[1:]):
        # 用「距離最後一個月幾個月」編號，長短不同的資料在同一個月份才會有相同的大盤報酬
        p *= 1 + alpha + beta * market_return(n_returns - 1 - i)
        out[d] = p
    return out


class Weighted(unittest.TestCase):
    def test_matches_hand_calculation(self):
        # 60% × 1.8 + 40% × 0.9 = 1.44；直接平均會是 1.35
        rows, errors = pb.parse_holdings([("甲", "60", "1.8"), ("乙", "40%", "0.9")])
        self.assertEqual(errors, [])
        self.assertAlmostEqual(pb.weighted_beta(rows), 1.44)

    def test_blank_rows_are_ignored_but_partial_rows_are_errors(self):
        rows, errors = pb.parse_holdings([("甲", "100", "1.2"), ("", " ", "")])
        self.assertEqual((len(rows), errors), (1, []))
        for partial in (("", "40", "0.9"), ("乙", "", "0.9"), ("乙", "40", "")):
            rows, errors = pb.parse_holdings([("甲", "60", "1.8"), partial])
            self.assertEqual(rows, [])
            self.assertTrue(errors)

    def test_no_holdings_is_error(self):
        rows, errors = pb.parse_holdings([("", "", "")])
        self.assertEqual(rows, [])
        self.assertEqual(len(errors), 1)

    def test_total_must_be_100_within_tolerance(self):
        for weights, ok in ((("33.3", "33.3", "33.3"), True), (("60", "39.8", "0.1"), True),
                            (("60", "39", "0.8"), False), (("180", "60", "60"), False)):
            rows, errors = pb.parse_holdings([(n, w, "1") for n, w in zip("甲乙丙", weights)])
            self.assertEqual(errors == [], ok, weights)
            self.assertEqual(rows != [], ok, weights)

    def test_weight_must_be_positive_but_beta_may_be_zero_or_negative(self):
        rows, errors = pb.parse_holdings([("甲", "50", "0"), ("乙", "50", "-0.4")])
        self.assertEqual(errors, [])
        self.assertAlmostEqual(pb.weighted_beta(rows), -0.2)
        for bad in ("0", "-10"):
            self.assertTrue(pb.parse_holdings([("甲", "100", "1"), ("乙", bad, "1")])[1])

    def test_non_numeric_and_non_finite_are_errors(self):
        for bad in ("很多", "nan", "inf"):
            self.assertTrue(pb.parse_holdings([("甲", bad, "1")])[1])
            self.assertTrue(pb.parse_holdings([("甲", "100", bad)])[1])

    def test_duplicate_names_are_errors(self):
        self.assertTrue(pb.parse_holdings([("甲", "50", "1"), (" 甲 ", "50", "2")])[1])


class StockBeta(unittest.TestCase):
    def test_recovers_known_beta_and_ignores_constant_alpha(self):
        r = pb.beta_from_prices(prices(60, beta=1.5, alpha=0.004), prices(60))
        self.assertAlmostEqual(r["beta"], 1.5)
        self.assertEqual(r["months"], 60)

    def test_small_example_matches_hand_calculation(self):
        # 大盤報酬 10%、-10%、20%；股票報酬 20%、-20%、10%
        # 大盤平均 1/15，離差平方和 = 0.06 - 3×(1/15)^2 = 0.0466667
        # 股票平均 1/30，離差乘積和 = 0.06 - 3×(1/15)(1/30) = 0.0533333；Beta = 8/7
        d = month_ends(4)
        market = dict(zip(d, (100, 110, 99, 118.8)))
        stock = dict(zip(d, (100, 120, 96, 105.6)))
        r = pb.beta_from_prices(stock, market, min_months=3)
        self.assertAlmostEqual(r["beta"], 8 / 7)

    def test_uses_only_latest_60_returns(self):
        # 60 個月以前的股票報酬和大盤相反，若不小心算進去，Beta 就不會是 1.5
        market, stock = prices(80), prices(80, beta=1.5)
        dates = sorted(market)
        for i, d in enumerate(dates[:20]):
            stock[d] *= 3 if i % 2 else 1
        r = pb.beta_from_prices(stock, market)
        self.assertEqual(r["months"], 60)
        self.assertAlmostEqual(r["beta"], 1.5)
        self.assertEqual(r["start"], dates[-60][:7])
        self.assertEqual(r["end"], dates[-1][:7])

    def test_24_returns_is_enough_but_23_is_not(self):
        r = pb.beta_from_prices(prices(24, beta=0.7), prices(60))
        self.assertEqual(r["months"], 24)
        self.assertAlmostEqual(r["beta"], 0.7)
        with self.assertRaisesRegex(pb.BetaError, "23"):
            pb.beta_from_prices(prices(23), prices(60))

    def test_missing_month_is_not_bridged(self):
        # 少一個月的價格會少兩個月報酬，不能把兩個月合成一個月
        stock = prices(60, beta=1.5)
        del stock[sorted(stock)[30]]
        r = pb.beta_from_prices(stock, prices(60))
        self.assertEqual(r["months"], 58)
        self.assertAlmostEqual(r["beta"], 1.5)

    def test_delisted_or_stale_stock_is_rejected(self):
        with self.assertRaisesRegex(pb.BetaError, "最新月份"):
            pb.beta_from_prices(prices(50, last=(2026, 10)), prices(60))

    def test_latest_date_must_match_market_exactly(self):
        stock = prices(60)
        last = sorted(stock)[-1]
        stock[last[:8] + "15"] = stock.pop(last)
        with self.assertRaisesRegex(pb.BetaError, "最新月份"):
            pb.beta_from_prices(stock, prices(60))

    def test_flat_market_is_rejected(self):
        flat = {d: 100.0 for d in month_ends(61)}
        with self.assertRaisesRegex(pb.BetaError, "大盤"):
            pb.beta_from_prices(prices(60), flat)

    def test_current_month_is_dropped(self):
        p = {"2026-10-30": 1.0, "2026-11-30": 2.0, "2026-12-01": 3.0}
        self.assertEqual(sorted(pb.complete_months(p, "2026-12")), ["2026-10-30", "2026-11-30"])

    def test_r2_is_one_for_exact_relation_and_lower_with_noise(self):
        self.assertAlmostEqual(pb.beta_from_prices(prices(60, beta=1.5), prices(60))["r2"], 1.0)
        # 大盤報酬 10%、-10%、20%；股票報酬 20%、-20%、10%：r2 = cov² / (var_m × var_s)
        d = month_ends(4)
        market = dict(zip(d, (100, 110, 99, 118.8)))
        stock = dict(zip(d, (100, 120, 96, 105.6)))
        r2 = pb.beta_from_prices(stock, market, min_months=3)["r2"]
        mean_s = (0.2 - 0.2 + 0.1) / 3
        var_s = (0.2 - mean_s) ** 2 + (-0.2 - mean_s) ** 2 + (0.1 - mean_s) ** 2
        self.assertAlmostEqual(r2, (0.0533333333 ** 2) / (0.0466666667 * var_s), places=6)
        self.assertLess(r2, 1.0)

    def test_r2_is_none_when_stock_never_moves(self):
        flat = {d: 100.0 for d in month_ends(61)}
        self.assertIsNone(pb.beta_from_prices(flat, prices(60))["r2"])


class VolRatio(unittest.TestCase):
    def test_equals_abs_beta_when_returns_are_exact_multiples(self):
        # 股票報酬 = Beta × 大盤報酬，所以標準差比 = |Beta|；18 個月不夠算 Beta，但夠算上限
        with self.assertRaises(pb.BetaError):
            pb.beta_from_prices(prices(18, beta=-1.5), prices(60))
        r = pb.vol_ratio_from_prices(prices(18, beta=-1.5), prices(60))
        self.assertAlmostEqual(r["ratio"], 1.5)
        self.assertEqual(r["months"], 18)

    def test_bounds_beta_inside_the_same_sample_even_when_not_exact(self):
        # 小例子：Beta = 8/7，相關係數 < 1，所以波動度比一定 >= |Beta|
        d = month_ends(4)
        market = dict(zip(d, (100, 110, 99, 118.8)))
        stock = dict(zip(d, (100, 120, 96, 105.6)))
        beta = pb.beta_from_prices(stock, market, min_months=3)["beta"]
        ratio = pb.vol_ratio_from_prices(stock, market, min_months=3)["ratio"]
        self.assertGreaterEqual(ratio, abs(beta))

    def test_12_returns_is_enough_but_11_is_not(self):
        self.assertEqual(pb.vol_ratio_from_prices(prices(12), prices(60))["months"], 12)
        with self.assertRaisesRegex(pb.BetaError, "11"):
            pb.vol_ratio_from_prices(prices(11), prices(60))

    def test_stale_stock_and_flat_market_are_rejected(self):
        with self.assertRaisesRegex(pb.BetaError, "最新月份"):
            pb.vol_ratio_from_prices(prices(40, last=(2026, 10)), prices(60))
        with self.assertRaisesRegex(pb.BetaError, "大盤"):
            pb.vol_ratio_from_prices(prices(30), {d: 100.0 for d in month_ends(61)})


class Range(unittest.TestCase):
    def test_complete_holdings_give_one_number_and_full_coverage(self):
        r = pb.weighted_beta_range([("甲", 60, 1.8, None), ("乙", 40, 0.9, None)])
        self.assertTrue(r["complete"])
        self.assertAlmostEqual(r["low"], 1.44)
        self.assertAlmostEqual(r["high"], 1.44)
        self.assertAlmostEqual(r["coverage"], 1.0)

    def test_missing_beta_counts_as_zero_at_the_low_end_and_upper_bound_at_the_high_end(self):
        # 低：60% × 1.0 + 40% × 0 = 0.6；高：0.6 + 40% × 2.0 = 1.4
        r = pb.weighted_beta_range([("甲", 60, 1.0, None), ("乙", 40, None, 2.0)])
        self.assertFalse(r["complete"])
        self.assertAlmostEqual(r["low"], 0.6)
        self.assertAlmostEqual(r["high"], 1.4)
        self.assertAlmostEqual(r["coverage"], 0.6)
        self.assertEqual(r["missing"], 1)

    def test_any_missing_upper_bound_means_no_upper_limit(self):
        r = pb.weighted_beta_range([("甲", 50, None, 2.0), ("乙", 30, None, None), ("丙", 20, 1.0, None)])
        self.assertAlmostEqual(r["low"], 0.2)
        self.assertIsNone(r["high"])
        self.assertAlmostEqual(r["coverage"], 0.2)

    def test_nothing_known_is_zero_coverage(self):
        r = pb.weighted_beta_range([("甲", 100, None, 1.5)])
        self.assertEqual((r["low"], r["coverage"]), (0.0, 0.0))
        self.assertAlmostEqual(r["high"], 1.5)


if __name__ == "__main__":
    unittest.main()
