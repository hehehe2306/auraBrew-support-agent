"""私人網頁的測試：全部用假股價和假金鑰，不連外部網路（只連本機的測試伺服器）。
用法（repo 根目錄）：python -m unittest private_app.test_private_app -v
"""
import contextlib
import http.client
import io
import json
import threading
import unittest
import urllib.error
import urllib.parse
from datetime import datetime, timezone

from experiments.portfolio_beta import BetaError
from experiments.test_portfolio_beta import prices
from private_app import app, market_data

KEY = "FAKEKEY123"


def payload(series):
    return json.dumps({
        "Meta Data": {"2. Symbol": "X"},
        "Monthly Adjusted Time Series": {d: {"4. close": "1", "5. adjusted close": str(p)} for d, p in series.items()},
    }).encode()


class FakeApi:
    """假的 Alpha Vantage：記錄查了哪些代號。"""

    def __init__(self, data):
        self.data, self.calls = data, []

    def __call__(self, url):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.calls.append(q["symbol"][0])
        got = self.data[q["symbol"][0]]
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, bytes) else payload(got)


def client(data):
    api = FakeApi(data)
    return market_data.Client(KEY, open_url=api, sleep=lambda s: None), api


class MarketData(unittest.TestCase):
    def test_uses_adjusted_close_and_caches_each_symbol(self):
        c, api = client({"AAA": {"2026-10-30": 10.5, "2026-11-30": 11}})
        self.assertEqual(c.monthly("AAA"), {"2026-10-30": 10.5, "2026-11-30": 11.0})
        c.monthly("AAA")
        self.assertEqual(api.calls, ["AAA"])

    def test_error_messages_never_contain_key_or_raw_text(self):
        leaky = [
            json.dumps({"Information": f"We have detected your API key as {KEY}; rate limit is 25 per day"}).encode(),
            json.dumps({"Note": f"frequency {KEY}"}).encode(),
            json.dumps({"Error Message": f"Invalid API call {KEY}"}).encode(),
            json.dumps({"Surprise": KEY}).encode(),
            b"<html>" + KEY.encode(),
            json.dumps([KEY]).encode(),
            urllib.error.URLError(f"https://x/?apikey={KEY}"),
            TimeoutError(KEY),
            http.client.IncompleteRead(KEY.encode()),
        ]
        for got in leaky:
            c, _ = client({"AAA": got})
            with self.assertRaises(market_data.DataError) as cm:
                c.monthly("AAA")
            self.assertNotIn(KEY, str(cm.exception))
            # 原始例外也不能留著，不然印出 traceback 時還是會看到金鑰
            self.assertIsNone(cm.exception.__cause__)
            self.assertIsNone(cm.exception.__context__)

    def test_failed_lookup_is_not_cached(self):
        c, api = client({"AAA": json.dumps({"Note": "slow down"}).encode()})
        with self.assertRaises(market_data.DataError):
            c.monthly("AAA")
        api.data["AAA"] = {"2026-11-30": 1}
        self.assertEqual(c.monthly("AAA"), {"2026-11-30": 1.0})

    def test_bad_prices_are_rejected(self):
        for bad in ("0", "-1", "nan", "abc"):
            c, _ = client({"AAA": {"2026-11-30": bad}})
            with self.assertRaises(market_data.DataError):
                c.monthly("AAA")

    def test_current_month_uses_us_time_not_taipei(self):
        # 台北 12/1 上午 10 點，美東還是 11/30 晚上，11 月還不能當成已結束
        self.assertEqual(market_data.current_us_month(datetime(2026, 12, 1, 2, tzinfo=timezone.utc)), "2026-11")
        self.assertEqual(market_data.current_us_month(datetime(2026, 12, 1, 6, tzinfo=timezone.utc)), "2026-12")


class Calculate(unittest.TestCase):
    def calc(self, data, raw, leverage=""):
        c, api = client(data)
        return app.calculate(c, raw, leverage, "2026-12"), api

    def test_weighted_beta_and_risk_coefficient(self):
        out, api = self.calc({"SPY": prices(60), "AAA": prices(60, beta=1.8), "BBB": prices(30, beta=0.9)},
                             [("aaa", "60"), ("BBB", "40"), ("", "")], "3")
        self.assertEqual(out["errors"], [])
        self.assertAlmostEqual(out["beta"], 1.44)
        self.assertAlmostEqual(out["risk_coefficient"], 4.32)
        self.assertEqual([r["months"] for r in out["rows"]], [60, 30])
        self.assertEqual(api.calls, ["SPY", "AAA", "BBB"])

    def test_input_errors_use_no_quota(self):
        for raw, lev in (([("AAA", "60")], ""), ([("2330.TW", "100")], ""), ([("A&apikey=x", "100")], ""),
                         ([("AAA", "50"), ("aaa", "50")], ""), ([("AAA", "100")], "-1"), ([("AAA", "100")], "nan")):
            out, api = self.calc({}, raw, lev)
            self.assertTrue(out["errors"], raw)
            self.assertIsNone(out["beta"])
            self.assertEqual(api.calls, [])

    def test_share_class_dot_is_normalised(self):
        out, api = self.calc({"SPY": prices(60), "BRK-B": prices(60)}, [("brk.b", "100")])
        self.assertEqual(out["errors"], [])
        self.assertEqual(api.calls, ["SPY", "BRK-B"])

    def test_stock_without_beta_gives_a_range_not_a_single_number(self):
        # AAA Beta 1.0 占 50%；NEW 只有 18 個月，樣本內參考上限 2.0 → 區間 0.5 ～ 1.5，槓桿 2 → 1.0 ～ 3.0
        out, api = self.calc({"SPY": prices(60), "AAA": prices(60), "NEW": prices(18, beta=2.0)},
                             [("AAA", "50"), ("NEW", "50")], "2")
        self.assertEqual(out["errors"], [])
        self.assertIsNone(out["beta"])
        self.assertIsNone(out["risk_coefficient"])
        self.assertAlmostEqual(out["beta_range"][0], 0.5)
        self.assertAlmostEqual(out["beta_range"][1], 1.5)
        self.assertAlmostEqual(out["coefficient_range"][0], 1.0)
        self.assertAlmostEqual(out["coefficient_range"][1], 3.0)
        self.assertAlmostEqual(out["coverage"], 0.5)
        self.assertEqual([r["symbol"] for r in out["rows"]], ["AAA"])
        self.assertEqual([r["symbol"] for r in out["missing"]], ["NEW"])
        self.assertAlmostEqual(out["missing"][0]["upper"], 2.0)
        self.assertIn("18", out["missing"][0]["reason"])
        self.assertEqual(api.calls, ["SPY", "AAA", "NEW"])

    def test_fewer_than_12_months_has_no_upper_limit(self):
        out, _ = self.calc({"SPY": prices(60), "AAA": prices(60), "NEW": prices(10)}, [("AAA", "50"), ("NEW", "50")], "2")
        self.assertIsNone(out["missing"][0]["upper"])
        self.assertAlmostEqual(out["beta_range"][0], 0.5)
        self.assertIsNone(out["beta_range"][1])
        self.assertIsNone(out["coefficient_range"][1])

    def test_delisted_stock_is_missing_with_no_upper_limit(self):
        out, _ = self.calc({"SPY": prices(60), "AAA": prices(60), "OLD": prices(50, last=(2026, 10))},
                           [("AAA", "50"), ("OLD", "50")])
        self.assertIn("最新月份", out["missing"][0]["reason"])
        self.assertIsNone(out["missing"][0]["upper"])

    def test_all_stocks_have_beta_means_no_range(self):
        out, _ = self.calc({"SPY": prices(60), "AAA": prices(60, beta=1.5)}, [("AAA", "100")], "2")
        self.assertIsNone(out["beta_range"])
        self.assertEqual(out["missing"], [])
        self.assertAlmostEqual(out["coverage"], 1.0)

    def test_r2_is_reported_for_stocks_with_beta(self):
        out, _ = self.calc({"SPY": prices(60), "AAA": prices(60, beta=1.5)}, [("AAA", "100")])
        self.assertAlmostEqual(out["rows"][0]["r2"], 1.0)

    def test_page_shows_range_and_assumptions_but_no_single_number(self):
        out, _ = self.calc({"SPY": prices(60), "AAA": prices(60), "NEW": prices(18, beta=2.0)},
                           [("AAA", "50"), ("NEW", "50")], "2")
        page = app.render_result(out)
        self.assertIn("持倉加權 Beta 區間：0.50 ～ 1.50", page)
        self.assertIn("風險係數區間：1.00 ～ 3.00", page)
        self.assertIn("不是保證", page)
        self.assertNotIn("持倉加權 Beta：", page)
        self.assertNotIn("風險係數（槓桿", page)

    def test_negative_weighted_beta_keeps_sign_and_is_flagged_out_of_model(self):
        out, _ = self.calc({"SPY": prices(60), "AAA": prices(60, beta=-0.5)}, [("AAA", "100")], "2")
        self.assertAlmostEqual(out["beta"], -0.5)
        self.assertAlmostEqual(out["risk_coefficient"], -1.0)
        self.assertIn("超出簡化模型", app.render_result(out))

    def test_data_error_stops_further_lookups(self):
        out, api = self.calc({"SPY": prices(60), "AAA": json.dumps({"Note": "x"}).encode(), "BBB": prices(60)},
                             [("AAA", "50"), ("BBB", "50")])
        self.assertIsNone(out["beta"])
        self.assertEqual(api.calls, ["SPY", "AAA"])

    def test_spy_itself_is_one_and_needs_one_lookup(self):
        out, api = self.calc({"SPY": prices(60)}, [("SPY", "100")])
        self.assertAlmostEqual(out["beta"], 1.0)
        self.assertEqual(api.calls, ["SPY"])

    def test_running_month_is_excluded(self):
        spy, aaa = prices(60), prices(60, beta=1.5)
        spy["2026-12-01"], aaa["2026-12-01"] = 1.0, 999.0
        out, _ = self.calc({"SPY": spy, "AAA": aaa}, [("AAA", "100")])
        self.assertAlmostEqual(out["beta"], 1.5)
        self.assertEqual(out["rows"][0]["end"], "2026-11")


class Server(unittest.TestCase):
    def setUp(self):
        self.client, self.api = client({"SPY": prices(60), "AAA": prices(30, beta=1.5)})
        self.server = app.make_server(self.client, port=0, month=lambda: "2026-12")
        self.port = self.server.server_address[1]
        self.log = io.StringIO()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, method, path="/", form=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        body = None if form is None else urllib.parse.urlencode(form)
        h = {"Content-Type": "application/x-www-form-urlencoded"} if body else {}
        h.update(headers or {})
        with contextlib.redirect_stderr(self.log):
            conn.request(method, path, body, h)
            r = conn.getresponse()
            text = r.read().decode()
        conn.close()
        return r, text

    def form(self, **extra):
        return {"token": self.server.token, "symbol0": "AAA", "weight0": "100", "leverage": "2", **extra}

    def test_only_listens_on_this_computer(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_page_and_result_never_contain_the_key(self):
        _, page = self.request("GET")
        r, result = self.request("POST", form=self.form())
        self.assertEqual(r.status, 200)
        self.assertIn("1.50", result)
        self.assertIn("3.00", result)
        self.assertIn("30 個月", result)
        for text in (page, result, self.log.getvalue()):
            self.assertNotIn(KEY, text)
        self.assertEqual(self.log.getvalue(), "")

    def test_wrong_token_host_or_origin_uses_no_quota(self):
        for form, headers in ((self.form(token="wrong"), {}),
                              (self.form(), {"Host": "evil.example"}),
                              (self.form(), {"Origin": "https://evil.example"}),
                              (self.form(), {"Origin": "null"})):
            r, _ = self.request("POST", form=form, headers=headers)
            self.assertEqual(r.status, 403)
        self.assertEqual(self.api.calls, [])

    def test_get_with_wrong_host_does_not_reveal_token(self):
        r, text = self.request("GET", headers={"Host": "evil.example"})
        self.assertEqual(r.status, 403)
        self.assertNotIn(self.server.token, text)

    def test_input_is_escaped_and_page_is_not_cached(self):
        r, text = self.request("POST", form=self.form(symbol0='"><script>alert(1)</script>'))
        self.assertNotIn("<script>", text)
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))

    def test_bad_length_unknown_path_and_large_body_are_rejected(self):
        self.assertEqual(self.request("GET", "/x")[0].status, 404)
        self.assertEqual(self.request("POST", "/x", form=self.form())[0].status, 404)
        for length in ("abc", "-1", "999999"):
            r, _ = self.request("POST", headers={"Content-Length": length})
            self.assertEqual(r.status, 400)
        self.assertEqual(self.api.calls, [])


EST = -5 * 3600
EDT_MIDNIGHT = 4 * 3600


def yahoo_payload(series, nulls=()):
    """假的 Yahoo 月資料：時間戳是美東夏令時間的午夜（UTC 04:00），gmtoffset 是冬令的 -5 小時。"""
    ts = [int(datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()) + EDT_MIDNIGHT for d in series]
    adj = [None if d in nulls else p for d, p in series.items()]
    return json.dumps({"chart": {"result": [{"meta": {"gmtoffset": EST}, "timestamp": ts,
                                             "indicators": {"adjclose": [{"adjclose": adj}]}}], "error": None}}).encode()


class FakeYahoo:
    def __init__(self, data):
        self.data, self.calls, self.urls = data, [], []

    def __call__(self, url):
        self.urls.append(url)
        symbol = urllib.parse.unquote(urllib.parse.urlparse(url).path.rsplit("/", 1)[1])
        self.calls.append(symbol)
        got = self.data[symbol]
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, bytes) else yahoo_payload(got)


def yahoo(data):
    api = FakeYahoo(data)
    return market_data.YahooClient(open_url=api, sleep=lambda s: None), api


def http_error(code):
    return urllib.error.HTTPError("https://query1.finance.yahoo.com/x", code, "x", {}, None)


class Yahoo(unittest.TestCase):
    def test_local_dates_adjusted_close_and_nulls_skipped(self):
        body = yahoo_payload({"2026-10-01": 10.5, "2026-11-02": 11, "2026-12-01": 12}, nulls={"2026-11-02"})
        c, api = yahoo({"AAA": body})
        self.assertEqual(c.monthly("AAA"), {"2026-10-01": 10.5, "2026-12-01": 12.0})
        c.monthly("AAA")
        self.assertEqual(api.calls, ["AAA"])
        self.assertIn("range=10y&interval=1mo", api.urls[0])

    def test_errors_are_fixed_text_and_not_cached(self):
        for got, word in ((http_error(404), "查不到"), (http_error(429), "太頻繁"), (http_error(401), "拒絕"),
                          (urllib.error.URLError("x"), "連不到"), (b"<html>", "格式"),
                          (json.dumps({"chart": {"result": None, "error": {"code": "Not Found"}}}).encode(), "查不到"),
                          (yahoo_payload({"2026-11-02": -1}), "不合理")):
            c, api = yahoo({"AAA": got})
            with self.assertRaises(market_data.DataError) as cm:
                c.monthly("AAA")
            self.assertIn(word, str(cm.exception))
            self.assertIsNone(cm.exception.__context__)
            api.data["AAA"] = {"2026-11-02": 1}
            self.assertEqual(c.monthly("AAA"), {"2026-11-02": 1.0})

    def test_weighted_beta_with_month_start_dates(self):
        def starts(series):  # Yahoo 用每月第一天，不是月底
            return {d[:8] + "01": p for d, p in series.items()}
        c, api = yahoo({"SPY": starts(prices(60)), "AAA": starts(prices(60, beta=1.8)),
                        "BBB": starts(prices(30, beta=0.9)), "BRK-B": starts(prices(60))})
        out = app.calculate(c, [("AAA", "60"), ("BBB", "40")], "3", "2026-12")
        self.assertEqual(out["errors"], [])
        self.assertAlmostEqual(out["beta"], 1.44)
        self.assertAlmostEqual(out["risk_coefficient"], 4.32)
        self.assertEqual(out["rows"][0]["end"], "2026-11")
        app.calculate(c, [("brk.b", "100")], "", "2026-12")
        self.assertTrue(api.urls[-1].endswith("/BRK-B?range=10y&interval=1mo"))

    def test_page_names_the_source(self):
        self.assertIn("Yahoo Finance", app.render_page("t", source="Yahoo Finance"))
        self.assertIn("額度", app.render_page("t", source="Alpha Vantage"))


class BetaErrorIsUserFacing(unittest.TestCase):
    def test_beta_error_is_value_error(self):
        self.assertTrue(issubclass(BetaError, ValueError))


if __name__ == "__main__":
    unittest.main()
