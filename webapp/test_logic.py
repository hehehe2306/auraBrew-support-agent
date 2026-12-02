"""webapp/logic.py 的測試：全部假數字，不需要 Streamlit。
用法（repo 根目錄）：python -m unittest webapp.test_logic -v
"""
import unittest
from datetime import datetime

from webapp import logic


class Examples(unittest.TestCase):
    def test_consistent_example_passes(self):
        r = logic.run(logic.EXAMPLES["全部對得上"])
        self.assertEqual(r["problems"], [])
        self.assertAlmostEqual(r["leverage"], 1.5)
        self.assertAlmostEqual(r["cushion"], 0.625)
        self.assertAlmostEqual(r["drop_to_zero"], 62500 / 112500)

    def test_mismatch_example_flags_only_excess_liquidity(self):
        r = logic.run(logic.EXAMPLES["超額流動性對不上"])
        self.assertEqual(len(r["problems"]), 1)
        self.assertTrue(r["problems"][0].startswith("[超額流動性]"))

    def test_near_break_example(self):
        # 手算：EL=ELV−MM=15000、AF=ELV−IM=10000、BP=AF×4=40000，欄位一致；
        # 槓桿 300000/100000=3；破線距離 15000/(300000−85000)
        r = logic.run(logic.EXAMPLES["離破線很近"])
        self.assertEqual(r["problems"], [])
        self.assertAlmostEqual(r["leverage"], 3.0)
        self.assertAlmostEqual(r["drop_to_zero"], 15000 / 215000)


class ParseInputs(unittest.TestCase):
    def test_strings_with_commas_are_parsed(self):
        raw = {n: f"{v:,}" for n, v in logic.EXAMPLES["全部對得上"].items()}
        values, errors = logic.parse_inputs(raw)
        self.assertEqual(errors, [])
        self.assertEqual(values["buying_power"], 220000.0)

    def test_blank_and_non_numeric_are_errors_not_filled(self):
        raw = dict(logic.EXAMPLES["全部對得上"])
        raw["initial_margin"] = ""
        raw["buying_power"] = "很多"
        values, errors = logic.parse_inputs(raw)
        self.assertEqual(len(errors), 2)
        self.assertNotIn("initial_margin", values)
        self.assertNotIn("buying_power", values)

    def test_negative_excess_liquidity_is_allowed_and_warned(self):
        raw = dict(logic.EXAMPLES["全部對得上"], excess_liquidity=-100, equity_with_loan_value=37400,
                   available_funds=37400 - 45000, buying_power=(37400 - 45000) * 4)
        values, errors = logic.parse_inputs(raw)
        self.assertEqual(errors, [])
        r = logic.run(values)
        self.assertTrue(r["warnings"])


class Display(unittest.TestCase):
    def test_summary_has_no_judgement_or_advice_words(self):
        for ex in logic.EXAMPLES.values():
            text = "\n".join(logic.summary_lines(logic.run(ex)))
            for w in ("安全", "危險", "建議", "應該", "該買", "該賣"):
                self.assertNotIn(w, text)


class Sheet(unittest.TestCase):
    def test_row_matches_header_and_values(self):
        ex = logic.EXAMPLES["超額流動性對不上"]
        row = logic.sheet_row(ex, logic.run(ex), " 小明 ", now=datetime(2026, 11, 23, 9, 30))
        self.assertEqual(len(row), len(logic.SHEET_HEADER))
        self.assertEqual(row[0], "2026-11-23 09:30:00")
        self.assertEqual(row[1], "小明")
        self.assertEqual(row[2 + len(logic.FIELDS)], "不通過")
        self.assertEqual(row[3 + len(logic.FIELDS)], "超額流動性")

    def test_email_like_nickname_is_dropped(self):
        self.assertEqual(logic.clean_nickname("someone@example.com"), "")

    def test_long_nickname_is_truncated(self):
        self.assertEqual(len(logic.clean_nickname("a" * 50)), logic.NICKNAME_MAX)


class Payload(unittest.TestCase):
    def test_payload_has_token_header_and_row_of_same_length(self):
        ex = logic.EXAMPLES["全部對得上"]
        p = logic.sheet_payload(ex, logic.run(ex), "", "secret", now=datetime(2026, 11, 23))
        self.assertEqual(p["token"], "secret")
        self.assertEqual(len(p["header"]), len(p["row"]))
        import json
        json.dumps(p, ensure_ascii=False)  # 要能轉成 JSON 送出


class MaintenanceRatio(unittest.TestCase):
    def test_examples_match_hand_calculation_even_without_beta(self):
        # 100000/37500 = 266.7%；100000/85000 = 117.6%
        for name, want in (("全部對得上", "266.7%"), ("離破線很近", "117.6%")):
            text = "\n".join(logic.summary_lines(logic.run(logic.EXAMPLES[name])))
            self.assertIn("維持率（ELV ÷ 維持保證金）：" + want, text)

    def test_zero_margin_is_not_applicable_and_blank_in_sheet(self):
        ex = dict(logic.EXAMPLES["全部對得上"], maintenance_margin=0, excess_liquidity=100000)
        r = logic.run(ex)
        self.assertIn("維持率（ELV ÷ 維持保證金）：不適用", "\n".join(logic.summary_lines(r)))
        self.assertEqual(logic.sheet_row(ex, r)[15], "")


class RiskCoefficient(unittest.TestCase):
    def test_near_break_example_with_its_beta(self):
        # 槓桿 3 × Beta 1.5 = 4.5；大盤破線距離 = 15000/215000/1.5 = 4.65%
        name = "離破線很近"
        r = logic.run(logic.EXAMPLES[name], logic.EXAMPLE_BETAS[name])
        self.assertAlmostEqual(r["risk_coefficient"], 4.5)
        self.assertAlmostEqual(r["market_drop"], 15000 / 215000 / 1.5)
        text = "\n".join(logic.summary_lines(r))
        self.assertIn("4.50", text)
        self.assertIn("4.7%", text)

    def test_every_example_has_a_beta(self):
        self.assertEqual(set(logic.EXAMPLE_BETAS), set(logic.EXAMPLES))

    def test_blank_beta_is_not_filled_in(self):
        self.assertEqual(logic.parse_beta("  "), (None, []))
        r = logic.run(logic.EXAMPLES["全部對得上"])
        self.assertIsNone(r["risk_coefficient"])
        self.assertIn("未提供 Beta", "\n".join(logic.summary_lines(r)))

    def test_zero_beta_is_a_value_not_blank(self):
        self.assertEqual(logic.parse_beta("0"), (0.0, []))
        r = logic.run(logic.EXAMPLES["全部對得上"], 0.0)
        self.assertEqual(r["risk_coefficient"], 0.0)
        self.assertNotIn("未提供 Beta", "\n".join(logic.summary_lines(r)))

    def test_non_numeric_or_non_finite_beta_is_error(self):
        for bad in ("很高", "nan", "inf"):
            beta, errors = logic.parse_beta(bad)
            self.assertIsNone(beta)
            self.assertEqual(len(errors), 1)

    def test_sheet_columns_are_appended_at_the_end(self):
        # 舊 Sheet 已有 15 欄資料，新欄位只能加在最後，前 15 欄不能移動
        self.assertEqual(logic.SHEET_HEADER[14], "破線距離%")
        self.assertEqual(logic.SHEET_HEADER[15:], ["維持率%", "持倉加權 Beta", "風險係數", "大盤破線距離%"])
        ex = logic.EXAMPLES["離破線很近"]
        self.assertEqual(logic.sheet_row(ex, logic.run(ex, 1.5))[15:], [117.65, 1.5, 4.5, 4.65])
        self.assertEqual(logic.sheet_row(ex, logic.run(ex))[15:], [117.65, "", "", ""])

    def test_summary_with_beta_has_no_judgement_words(self):
        for name, ex in logic.EXAMPLES.items():
            text = "\n".join(logic.summary_lines(logic.run(ex, logic.EXAMPLE_BETAS[name])))
            for w in ("安全", "危險", "建議", "應該", "該買", "該賣"):
                self.assertNotIn(w, text)


class HoldingsMode(unittest.TestCase):
    ROWS = [("股票甲", "60", "1.8"), ("股票乙", "40", "0.9"), ("", "", "")]

    def test_holdings_mode_computes_weighted_beta_and_shows_steps(self):
        beta, steps, errors = logic.resolve_beta(logic.MODE_HOLDINGS, "", self.ROWS)
        self.assertEqual(errors, [])
        self.assertEqual(beta, 1.44)  # 去掉浮點尾數，Sheet 才不會出現 1.4400000000000002
        self.assertEqual(len(steps), 3)
        self.assertIn("股票甲", steps[0])
        self.assertIn("1.44", steps[-1])

    def test_only_the_selected_mode_is_used(self):
        self.assertEqual(logic.resolve_beta(logic.MODE_DIRECT, "1.5", [("壞", "x", "x")]), (1.5, [], []))
        self.assertEqual(logic.resolve_beta(logic.MODE_HOLDINGS, "亂填", self.ROWS)[0], 1.44)

    def test_holdings_error_gives_no_beta(self):
        beta, steps, errors = logic.resolve_beta(logic.MODE_HOLDINGS, "1.5", [("股票甲", "60", "1.8")])
        self.assertIsNone(beta)
        self.assertEqual(steps, [])
        self.assertTrue(errors)

    def test_holdings_never_reach_the_sheet(self):
        import json
        ex = logic.EXAMPLES["離破線很近"]
        rows = [("ZZTOP", "61.7", "1.8"), ("QQFAKE", "38.3", "0.9")]
        beta, _, _ = logic.resolve_beta(logic.MODE_HOLDINGS, "", rows)
        text = json.dumps(logic.sheet_payload(ex, logic.run(ex, beta), "", "t", now=datetime(2026, 12, 2)))
        for secret in ("ZZTOP", "QQFAKE", "61.7", "38.3"):
            self.assertNotIn(secret, text)
        self.assertEqual(len(logic.SHEET_HEADER), 19)


if __name__ == "__main__":
    unittest.main()
