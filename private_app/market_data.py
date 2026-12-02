"""查每月還原收盤價。只用標準函式庫；只給本機的私人網頁使用。

兩個來源，啟動時選：
- YahooClient（不用金鑰）：Yahoo Finance 網站背後的查詢網址，不是官方公開 API，
  沒有文件、可能隨時改格式或拒絕連線。2026-12-02 使用者在這台電腦測過 SPY 查得到。
- Client（Alpha Vantage，要金鑰）：金鑰只放在記憶體。查詢網址含有金鑰，Alpha Vantage 的訊息
  也可能包含金鑰，所以錯誤一律換成固定文字，不顯示也不保留原始例外和回傳內容。
"""
import http.client
import json
import math
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

URL = "https://www.alphavantage.co/query?"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=10y&interval=1mo"
SERIES = "Monthly Adjusted Time Series"
PAUSE_SECONDS = 1.5  # 兩次查詢之間的間隔；仍可能遇到每分鐘上限


class DataError(Exception):
    """查不到可用的資料。訊息可以直接顯示，不含金鑰。"""


def current_us_month(now=None):
    """美東目前的月份 'YYYY-MM'。固定用 UTC-5（夏令時間會晚 1 小時換月，不會提早把當月當成已結束）。"""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone(timedelta(hours=-5))).strftime("%Y-%m")


def _open_url(url):
    # Yahoo 會拒絕 Python 預設的 User-Agent；Alpha Vantage 不受影響
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def _parse(body, symbol):
    """回傳 (價格 dict, 錯誤文字)，兩者恰有一個是 None。"""
    try:
        data = json.loads(body)
    except ValueError:
        return None, "Alpha Vantage 回傳的內容無法讀取，請稍後再試"
    if not isinstance(data, dict):
        return None, "Alpha Vantage 回傳的格式不符合預期"
    if "Error Message" in data:
        return None, f"{symbol}：查不到資料，請確認是美股代號，也確認金鑰有沒有輸入錯誤"
    if "Information" in data or "Note" in data:
        return None, ("Alpha Vantage 沒有提供資料，可能是查詢太頻繁、今天的額度用完，或金鑰有問題。"
                      "請等一分鐘再試；已經查到的股票不會重查")
    try:
        prices = {d: float(row["5. adjusted close"]) for d, row in data[SERIES].items()}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None, f"{symbol}：回傳的格式不符合預期"
    if not prices or not all(math.isfinite(p) and p > 0 for p in prices.values()):
        return None, f"{symbol}：股價資料不完整或不合理"
    return prices, None


def _parse_yahoo(body, symbol):
    """Yahoo 的月資料：日期是每月第一個交易日（美東日期）。回傳 (價格 dict, 錯誤文字)。"""
    try:
        r = json.loads(body)["chart"]["result"][0]
        pairs = zip(r["timestamp"], r["indicators"]["adjclose"][0]["adjclose"])
        prices = {}
        for ts, p in pairs:
            if p is None:  # Yahoo 偶爾有空值；跳過，不補值
                continue
            # 美股的時間戳落在 UTC 04:00～21:00（美東午夜或開盤），直接取 UTC 日期就是美東日期。
            # 不用 gmtoffset：它是「現在」的時差，夏令時間的月份會被往前推到前一天、算錯月份
            d = datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d")
            prices.setdefault(d, float(p))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, OSError):
        return None, f"{symbol}：查不到資料或回傳的格式不符合預期，請確認是美股代號"
    if not prices or not all(math.isfinite(p) and p > 0 for p in prices.values()):
        return None, f"{symbol}：股價資料不完整或不合理"
    return prices, None


class _Cached:
    """查過的代號會留在記憶體，關掉程式就清空。查詢失敗的不會留著。"""
    name = ""

    def __init__(self, open_url=_open_url, sleep=time.sleep):
        self._open, self._sleep = open_url, sleep
        self._cache = {}
        self._asked = False

    def monthly(self, symbol):
        """回傳 {'YYYY-MM-DD': 還原收盤價}，可能包含還沒結束的月份。"""
        if symbol in self._cache:
            return self._cache[symbol]
        if self._asked:
            self._sleep(PAUSE_SECONDS)
        self._asked = True
        prices, error = self._fetch(symbol)
        if error:
            raise DataError(error)
        self._cache[symbol] = prices
        return prices


class YahooClient(_Cached):
    """不用金鑰。網址裡只有代號。"""
    name = "Yahoo Finance"

    def _fetch(self, symbol):
        body, status = None, None
        try:
            body = self._open(YAHOO_URL.format(urllib.parse.quote(symbol, safe="")))
        except urllib.error.HTTPError as exc:
            status = exc.code
        except (OSError, http.client.HTTPException):
            pass
        if status == 404:
            return None, f"{symbol}：Yahoo 查不到這個代號，請確認是美股代號"
        if status == 429:
            return None, "Yahoo 暫時拒絕查詢（太頻繁），請等幾分鐘再按「計算」；已經查到的股票不會重查"
        if body is None:
            return None, "連不到 Yahoo Finance，或 Yahoo 拒絕了查詢，請稍後再試"
        return _parse_yahoo(body, symbol)


class Client(_Cached):
    """Alpha Vantage，要金鑰。"""
    name = "Alpha Vantage"

    def __init__(self, key, open_url=_open_url, sleep=time.sleep):
        super().__init__(open_url, sleep)
        self._key = key

    def _fetch(self, symbol):
        url = URL + urllib.parse.urlencode(
            {"function": "TIME_SERIES_MONTHLY_ADJUSTED", "symbol": symbol, "apikey": self._key})
        body = None
        try:
            body = self._open(url)
        except (OSError, http.client.HTTPException):
            pass  # 在 except 外面才丟 DataError，原始例外（可能含金鑰）才不會跟著留下
        if body is None:
            return None, "連不到 Alpha Vantage，請檢查網路後再試"
        return _parse(body, symbol)
