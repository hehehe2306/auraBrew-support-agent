"""cross_check.py 的測試：全部假數字。
用法：python -m unittest experiments.test_cross_check -v
"""
import unittest

from experiments import cross_check as cc


def summary(**over):
    """假帳戶：淨值 100000、持倉 150000、維持保證金 37500、初始 45000，欄位彼此一致。"""
    s = {
        "net_liquidation": 100000.0, "equity_with_loan_value": 100000.0,
        "initial_margin": 45000.0, "maintenance_margin": 37500.0,
        "available_funds": 55000.0, "excess_liquidity": 62500.0, "buying_power": 220000.0,
        "gross_position_value": 150000.0,
    }
    s.update(over)
    return s


def metrics(**over):
    m = {"date": "2026-11-24", "leverage": 1.5, "cushion_primary_pct": 62.5, "el_gap": 0.0}
    m.update(over)
    return m


class Export(unittest.TestCase):
    def test_ratios_match_hand_calculation(self):
        e = cc.export(summary(), "2026-11-24")
        self.assertEqual(e["leverage"], 1.5)
        self.assertEqual(e["cushion_pct"], 62.5)
        self.assertEqual(e["d_star_pct"], round(62500 / 112500 * 100, 4))  # EL / (V − MM)
        self.assertEqual(e["mm_to_position_pct"], 25.0)
        self.assertEqual(e["checks"], {"available_funds": True, "excess_liquidity": True, "buying_power": True})

    def test_export_contains_no_money_amounts(self):
        e = cc.export(summary(), "2026-11-24")
        for key in ("net_liquidation", "excess_liquidity", "gross_position_value", "buying_power"):
            self.assertNotIn(key, e)

    def test_el_mismatch_is_flagged(self):
        e = cc.export(summary(excess_liquidity=63000.0), "2026-11-24")
        self.assertFalse(e["checks"]["excess_liquidity"])

    def test_missing_fields_give_none(self):
        s = summary()
        del s["buying_power"]
        del s["gross_position_value"]
        e = cc.export(s, "2026-11-24")
        self.assertIsNone(e["checks"])
        self.assertIsNone(e["leverage"])


class MaintenanceRatio(unittest.TestCase):
    def test_ratio_matches_hand_calculation(self):
        e = cc.export(summary(), "2026-12-06")
        self.assertEqual(e["maintenance_ratio_pct"], 266.6667)  # 100000 / 37500
        self.assertEqual(e["maintenance_ratio_status"], "ok")

    def test_zero_maintenance_margin_is_not_applicable(self):
        e = cc.export(summary(maintenance_margin=0.0), "2026-12-06")
        self.assertIsNone(e["maintenance_ratio_pct"])
        self.assertEqual(e["maintenance_ratio_status"], "na")

    def test_missing_field_is_missing(self):
        s = summary()
        del s["equity_with_loan_value"]
        e = cc.export(s, "2026-12-06")
        self.assertIsNone(e["maintenance_ratio_pct"])
        self.assertEqual(e["maintenance_ratio_status"], "missing")


class Compare(unittest.TestCase):
    def setUp(self):
        self.audit = cc.export(summary(), "2026-11-24")
        self.stress = {"d_star_el_pct": round(62500 / 112500 * 100, 2)}

    def results(self, rows):
        return [r[4] for r in rows]

    def test_all_agree(self):
        rows, notes = cc.compare(self.audit, metrics(), self.stress)
        self.assertEqual(self.results(rows), ["一致"] * 4)
        self.assertEqual(notes, [])

    def test_rounding_within_tolerance_is_agreement(self):
        rows, _ = cc.compare(self.audit, metrics(cushion_primary_pct=62.53, leverage=1.51), self.stress)
        self.assertEqual(self.results(rows)[:2], ["一致", "一致"])

    def test_difference_beyond_tolerance_is_flagged_not_explained(self):
        rows, _ = cc.compare(self.audit, metrics(cushion_primary_pct=62.7), self.stress)
        name, a, b, diff, res = rows[1]
        self.assertEqual(res, "不一致")
        self.assertAlmostEqual(diff, -0.2)

    def test_el_consistency_disagreement(self):
        rows, _ = cc.compare(self.audit, metrics(el_gap=500.0), self.stress)
        self.assertEqual(rows[3][4], "不一致")

    def test_missing_skill_values_are_not_obtained(self):
        rows, notes = cc.compare(self.audit, metrics(cushion_primary_pct=None), None)
        self.assertEqual(rows[1][4], "未取得")
        self.assertEqual(rows[2][4], "未取得")
        self.assertTrue(any("stress.json" in n for n in notes))

    def test_date_mismatch_is_noted(self):
        _, notes = cc.compare(self.audit, metrics(date="2026-11-23"), self.stress)
        self.assertTrue(any("日期不同" in n for n in notes))

    def test_render_has_no_judgement_words(self):
        rows, notes = cc.compare(self.audit, metrics(cushion_primary_pct=70.0), self.stress)
        text = cc.render(rows, notes, ["a", "b"])
        for w in ("安全", "危險", "建議你", "應該降"):
            self.assertNotIn(w, text)


def no_cross_summary():
    """假帳戶：持倉很小，跌到 0 超額流動性仍為正，破線距離不適用。"""
    return summary(gross_position_value=15000.0, maintenance_margin=4500.0, initial_margin=5000.0,
                   available_funds=95000.0, excess_liquidity=95500.0, buying_power=380000.0)


NA_STRESS = {"d_star_el_pct": None, "not_applicable_reason": "d* ≥ 1"}


class NotApplicableVersusMissing(unittest.TestCase):
    def d_row(self, audit, stress):
        rows, notes = cc.compare(audit, metrics(), stress)
        return rows[2], notes

    def test_export_marks_not_applicable(self):
        e = cc.export(no_cross_summary(), "2026-11-24")
        self.assertEqual(e["status"], {"leverage": "ok", "cushion_pct": "ok", "d_star_pct": "na"})

    def test_export_marks_missing(self):
        s = summary()
        del s["gross_position_value"]
        e = cc.export(s, "2026-11-24")
        self.assertEqual(e["status"], {"leverage": "missing", "cushion_pct": "missing", "d_star_pct": "missing"})

    def test_non_positive_net_liquidation_is_not_applicable(self):
        e = cc.export(summary(net_liquidation=0.0), "2026-11-24")
        self.assertEqual(e["status"]["leverage"], "na")
        self.assertEqual(e["status"]["cushion_pct"], "na")

    def test_both_not_applicable_with_reasons(self):
        row, notes = self.d_row(cc.export(no_cross_summary(), "2026-11-24"), NA_STRESS)
        self.assertEqual(row[1:], ("不適用", "不適用", None, "都不適用（沒有數字可比）"))
        self.assertTrue(any("d* ≥ 1" in n and "跌到 0" in n for n in notes))

    def test_null_without_reason_is_missing(self):
        row, _ = self.d_row(cc.export(no_cross_summary(), "2026-11-24"),
                            {"d_star_el_pct": None, "not_applicable_reason": None})
        self.assertEqual(row[1:], ("不適用", "未取得", None, "未取得"))

    def test_absent_stress_file_is_missing(self):
        row, _ = self.d_row(cc.export(no_cross_summary(), "2026-11-24"), None)
        self.assertEqual(row[2], "未取得")
        self.assertEqual(row[4], "未取得")

    def test_number_against_not_applicable_is_flagged(self):
        row, _ = self.d_row(cc.export(summary(), "2026-11-24"), NA_STRESS)
        self.assertEqual(row[4], "適用性不一致")
        row, _ = self.d_row(cc.export(no_cross_summary(), "2026-11-24"), {"d_star_el_pct": 55.0})
        self.assertEqual(row[4], "適用性不一致")

    def test_old_json_without_status_not_applicable(self):
        audit = cc.export(no_cross_summary(), "2026-11-24")
        del audit["status"]
        row, _ = self.d_row(audit, NA_STRESS)
        self.assertEqual(row[1], "不適用")

    def test_old_json_without_status_missing_field(self):
        s = summary()
        del s["gross_position_value"]
        audit = cc.export(s, "2026-11-24")
        del audit["status"]
        row, _ = self.d_row(audit, NA_STRESS)
        self.assertEqual(row[1], "未取得")


if __name__ == "__main__":
    unittest.main()
