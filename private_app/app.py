"""私人網頁：輸入美股代號和占比，自動抓每月股價，算個股 Beta 和持倉加權 Beta。

只在自己的電腦上執行（127.0.0.1），不部署、不寫檔案、不寫 Google Sheet、不連 IBKR、不下單、不給買賣建議。
股價來源啟動時選：直接按 Enter 用 Yahoo Finance（不用金鑰）；輸入 Alpha Vantage 金鑰就用 Alpha Vantage
（畫面上看不到，只放在記憶體，關掉程式就沒了）。
只用標準函式庫。啟動方式見 private_app/README.md。
"""
import getpass
import hmac
import html
import math
import re
import secrets
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import portfolio_beta, risk_coefficient  # noqa: E402
from private_app import market_data  # noqa: E402

HOST, PORT = "127.0.0.1", 8765
MARKET = "SPY"
MAX_HOLDINGS = 5
MAX_BODY = 10_000
SYMBOL = re.compile(r"[A-Z]{1,5}(-[A-Z])?")  # 只收美股代號；BRK.B 會先改成 BRK-B


def parse_leverage(text):
    """槓桿選填。回傳 (數字或 None, 錯誤清單)。"""
    text = (text or "").strip()
    if not text:
        return None, []
    try:
        x = float(text)
    except ValueError:
        x = math.nan
    if not math.isfinite(x) or x < 0:
        return None, ["槓桿：要填 0 以上的數字，或留空"]
    return x, []


def calculate(client, raw_rows, leverage_raw, current_month):
    """raw_rows：[(代號, 占比文字), ...]。先檢查所有輸入，有錯就不查資料（不用掉額度）。

    某一檔 Beta 算不出來（不足 24 個月、已下市等）時不補值，也不會把它的占比分給其他股票：
    它放進 out["missing"]（附樣本內參考上限，不足 12 個月就沒有），整體不給單一數字，
    改給 out["beta_range"]（低, 高；高可能是 None）和 out["coefficient_range"]。
    代號格式錯、查不到資料等輸入或連線問題仍是 errors，整體不計算。
    """
    out = {"errors": [], "rows": [], "missing": [], "beta": None, "risk_coefficient": None,
           "coverage": None, "beta_range": None, "coefficient_range": None}
    cleaned = [((s or "").strip().upper().replace(".", "-"), w) for s, w in raw_rows]
    rows, errors = portfolio_beta.parse_weights(cleaned)
    errors += [f"第 {i} 檔：代號格式不對，只支援美股代號（例如 AAPL、BRK.B）"
               for i, (s, _) in enumerate(cleaned, 1) if s and not SYMBOL.fullmatch(s)]
    leverage, leverage_errors = parse_leverage(leverage_raw)
    out["errors"] = errors + leverage_errors
    if out["errors"]:
        return out
    entries = []  # (代號, 占比, Beta 或 None, 樣本內參考上限 或 None)，照輸入順序
    try:
        market = portfolio_beta.complete_months(client.monthly(MARKET), current_month)
        for symbol, weight in rows:
            stock = portfolio_beta.complete_months(client.monthly(symbol), current_month)
            try:
                result = portfolio_beta.beta_from_prices(stock, market)
            except portfolio_beta.BetaError as exc:
                try:
                    bound = portfolio_beta.vol_ratio_from_prices(stock, market)
                except portfolio_beta.BetaError:
                    bound = None
                out["missing"].append({"symbol": symbol, "weight": weight, "reason": str(exc),
                                       "upper": None if bound is None else bound["ratio"],
                                       "upper_months": None if bound is None else bound["months"]})
                entries.append((symbol, weight, None, None if bound is None else bound["ratio"]))
            else:
                out["rows"].append({"symbol": symbol, "weight": weight, **result})
                entries.append((symbol, weight, result["beta"], None))
    except market_data.DataError as exc:
        out["errors"].append(str(exc))
    if out["errors"]:
        return out
    rng = portfolio_beta.weighted_beta_range(entries)
    out["coverage"] = rng["coverage"]
    if rng["complete"]:
        out["beta"] = rng["low"]
        if leverage is not None:
            out["risk_coefficient"] = leverage * out["beta"]
    else:
        out["beta_range"] = (rng["low"], rng["high"])
        if leverage is not None:
            out["coefficient_range"] = (leverage * rng["low"], None if rng["high"] is None else leverage * rng["high"])
    return out


STYLE = """
:root{color-scheme:light dark}
body{font-family:'Microsoft JhengHei',sans-serif;max-width:760px;margin:32px auto;padding:0 16px;line-height:1.6}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #8886}
input{font:inherit;padding:6px;width:100%;box-sizing:border-box}button{font:inherit;padding:8px 20px;margin-top:16px}
.note,.error{border-left:4px solid #888;padding:4px 12px;margin:16px 0}.error{border-color:#c33}
.big{font-size:1.4em;font-weight:700}.short{font-weight:700}
"""


def render_result(out):
    e = html.escape
    parts = []
    if out["errors"]:
        items = "".join(f"<li>{e(x)}</li>" for x in out["errors"])
        parts.append(f'<div class="error" role="alert">沒有算出持倉加權 Beta：<ul>{items}</ul></div>')
    if out["rows"]:
        body = ""
        for r in out["rows"]:
            short = r["months"] < portfolio_beta.MAX_MONTHS
            months = f'{r["months"]} 個月' + ("（不足 60，較不穩定）" if short else "")
            r2 = "—" if r.get("r2") is None else f'{r["r2"]:.2f}'
            body += (f'<tr><td>{e(r["symbol"])}</td><td>{r["weight"]:g}%</td><td>{r["beta"]:.2f}</td><td>{r2}</td>'
                     f'<td class="{"short" if short else ""}">{months}</td>'
                     f'<td>{e(r["start"])}～{e(r["end"])}</td><td>{r["weight"] / 100 * r["beta"]:.4f}</td></tr>')
        parts.append("<table><thead><tr><th>代號</th><th>占比</th><th>Beta</th><th>R²</th><th>用了幾個月</th>"
                     f"<th>報酬期間</th><th>占比 × Beta</th></tr></thead><tbody>{body}</tbody></table>")
    if out.get("missing"):
        body = ""
        for r in out["missing"]:
            upper = ("沒有（月數太少，不給上限）" if r["upper"] is None
                     else f'{r["upper"]:.2f}（用 {r["upper_months"]} 個月的波動度比）')
            body += (f'<tr><td>{e(r["symbol"])}</td><td>{r["weight"]:g}%</td>'
                     f'<td>{e(r["reason"])}</td><td>{e(upper)}</td></tr>')
        parts.append('<div class="error" role="alert">這幾檔沒有 Beta，所以不給單一數字，只給區間。'
                     "不會補一個預設值，也不會把它的占比分給其他股票。</div>"
                     "<table><thead><tr><th>代號</th><th>占比</th><th>為什麼沒有 Beta</th>"
                     f"<th>樣本內參考上限（|Beta| ≤）</th></tr></thead><tbody>{body}</tbody></table>")
    if out["beta"] is not None:
        parts.append(f'<p class="big">持倉加權 Beta：{out["beta"]:.2f}</p>')
        if out["risk_coefficient"] is not None:
            parts.append(f'<p class="big">風險係數（槓桿 × 持倉加權 Beta）：{out["risk_coefficient"]:.2f}</p>')
    if out.get("beta_range") is not None:
        low, high = out["beta_range"]
        high_text = "沒有上限" if high is None else f"{high:.2f}"
        parts.append(f'<p class="big">持倉加權 Beta 區間：{low:.2f} ～ {high_text}'
                     f'（有 Beta 的持倉占 {out["coverage"] * 100:.0f}%）</p>')
        if out["coefficient_range"] is not None:
            c_low, c_high = out["coefficient_range"]
            c_high_text = "沒有上限" if c_high is None else f"{c_high:.2f}"
            parts.append(f'<p class="big">風險係數區間：{c_low:.2f} ～ {c_high_text}</p>')
        parts.append('<div class="note">下限：缺 Beta 的持倉以 0 計，這是假設缺的 Beta 不是負的，不是事實。'
                     "上限：缺 Beta 的持倉以「樣本內參考上限」計；它只界住那一段樣本的 Beta，"
                     "不是未來的 Beta，也不是保證。</div>")
    if out["beta"] is not None and out["beta"] < 0:
        parts.append(f'<div class="error" role="alert">{e(risk_coefficient.out_of_model_reason(out["beta"]))}</div>')
    return f'<section aria-live="polite"><h2>結果</h2>{"".join(parts)}</section>'


def source_note(name):
    if name == "Alpha Vantage":
        return ("代號會傳給 Alpha Vantage 查股價；占比、槓桿和結果不會傳出去，也不會存檔。"
                "第一次查 N 檔要用 N＋1 次額度（多的一次是 SPY），程式關掉前重查同一檔不會再用。")
    return ("代號會傳給 Yahoo Finance 查股價；占比、槓桿和結果不會傳出去，也不會存檔。"
            "這不是 Yahoo 的官方 API，可能突然查不到；程式關掉前重查同一檔不會再連線。")


def render_page(token, form=None, out=None, source="Yahoo Finance"):
    form = form or {}

    def field(name, label, placeholder):
        value = html.escape(form.get(name, ""), quote=True)
        return (f'<input name="{name}" value="{value}" aria-label="{label}" placeholder="{placeholder}" '
                'maxlength="12" autocomplete="off">')

    rows = "".join(
        f"<tr><td>{i + 1}</td><td>{field(f'symbol{i}', f'第 {i + 1} 檔代號', '例：AAPL')}</td>"
        f"<td>{field(f'weight{i}', f'第 {i + 1} 檔占比', '例：60')}</td></tr>" for i in range(MAX_HOLDINGS))
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>持倉 Beta（私人）</title>
<style>{STYLE}</style></head><body>
<h1>持倉 Beta（私人，只在這台電腦）</h1>
<p>輸入美股代號和占比，網頁會抓每月還原股價，計算每檔對 SPY 的 Beta，再依占比加權。</p>
<div class="note">{html.escape(source_note(source))}</div>
<form method="post" action="/"><input type="hidden" name="token" value="{token}">
<table><thead><tr><th></th><th>代號</th><th>占持倉總市值（%）</th></tr></thead><tbody>{rows}</tbody></table>
<p>占比 = 這一檔市值 ÷ <strong>持倉總市值</strong>（不是 ÷ 淨值），加總要是 100%。</p>
<p>槓桿（選填，持倉總市值 ÷ 淨值）{field('leverage', '槓桿', '例：1.5')}</p>
<button type="submit">計算</button></form>
{render_result(out) if out else ""}
<div class="note">Beta 用最近最多 60 個月、至少 24 個月的月報酬計算，不含還沒結束的月份。它是歷史估計，
換期間或指數就會不同，也不能預測未來。只適用多頭；不是券商的數字，也不是投資建議。</div>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def _send(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                     ("Cache-Control", "no-store"), ("Referrer-Policy", "same-origin"),
                     ("X-Content-Type-Options", "nosniff"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                      "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self):
        """只接受從本機網址打開的頁面，擋掉其他網站（包含把網域指到 127.0.0.1 的做法）。"""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin in {"http://" + h for h in hosts})

    def do_GET(self):
        if not self._allowed():
            self._send(403, "拒絕")
        elif self.path != "/":
            self._send(404, "找不到")
        else:
            self._send(200, render_page(self.server.token, source=self.server.client.name))

    def do_POST(self):
        if not self._allowed():
            return self._send(403, "拒絕")
        if self.path != "/":
            return self._send(404, "找不到")
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit() and int(length) <= MAX_BODY):
            return self._send(400, "輸入格式不對")
        text = self.rfile.read(int(length)).decode("utf-8", "replace")
        form = {k: v[0] for k, v in urllib.parse.parse_qs(text).items()}
        if not hmac.compare_digest(form.get("token", "").encode(), self.server.token.encode()):
            return self._send(403, "頁面已過期，請重新開啟")
        raw = [(form.get(f"symbol{i}", ""), form.get(f"weight{i}", "")) for i in range(MAX_HOLDINGS)]
        out = calculate(self.server.client, raw, form.get("leverage", ""), self.server.month())
        self._send(200, render_page(self.server.token, form, out, self.server.client.name))

    def log_message(self, *args):
        pass  # 不記錄任何請求


class Server(HTTPServer):
    # Windows 上預設會讓兩個程式共用同一個 port；關掉後，重複啟動會直接失敗
    allow_reuse_address = False
    allow_reuse_port = False


def make_server(client, port=PORT, month=market_data.current_us_month):
    server = Server((HOST, port), Handler)
    server.client, server.month, server.token = client, month, secrets.token_urlsafe(32)
    return server


def main():
    key = getpass.getpass("直接按 Enter 用 Yahoo Finance；要用 Alpha Vantage 就貼上金鑰（不會顯示，也不會存檔）：").strip()
    client = market_data.Client(key) if key else market_data.YahooClient()
    print(f"股價來源：{client.name}")
    try:
        server = make_server(client)
    except OSError:
        print(f"無法使用 port {PORT}，可能已經開著另一個私人網頁。請先關掉它。")
        return 1
    print(f"已啟動，請在這台電腦的瀏覽器開啟 http://{HOST}:{PORT}/ ，按 Ctrl+C 結束。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("已結束，查過的資料（和金鑰，如果有輸入）都已清除。")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
