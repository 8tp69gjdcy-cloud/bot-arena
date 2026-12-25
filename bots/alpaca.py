"""Lille Alpaca-klient der KUN kan tale med papirserveren (falske penge)."""
import os
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

PAPER_URL = "https://paper-api.alpaca.markets"  # hardkodet: ingen rigtige penge
DATA_URL = "https://data.alpaca.markets"


class Alpaca:
    def __init__(self, key_env: str, secret_env: str):
        # strip(): fjerner mellemrum/linjeskift der kan komme med ved indsættelse
        key = (os.environ.get(key_env) or "").strip()
        secret = (os.environ.get(secret_env) or "").strip()
        if not key or not secret:
            raise SystemExit(f"Mangler hemmeligheden {key_env} eller {secret_env}")
        self.s = requests.Session()
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})

    def _req(self, method, base, path, **kw):
        for attempt in range(4):
            r = self.s.request(method, base + path, timeout=30, **kw)
            if r.status_code == 429:
                time.sleep(2 ** attempt)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
            return r.json() if r.text else None
        raise RuntimeError(f"{method} {path}: for mange forsøg")

    # --- konto ---
    def account(self):
        acc = self._req("GET", PAPER_URL, "/v2/account")
        # Sikkerhedsnet: papirkonti har numre der starter med "PA".
        if not str(acc.get("account_number", "")).startswith("PA"):
            raise SystemExit("Kontoen ligner ikke en papirkonto. Stopper.")
        return acc

    def clock(self):
        return self._req("GET", PAPER_URL, "/v2/clock")

    def positions(self):
        return {p["symbol"]: p for p in self._req("GET", PAPER_URL, "/v2/positions")}

    def cancel_all(self):
        self._req("DELETE", PAPER_URL, "/v2/orders")

    def order(self, symbol, qty, side):
        return self._req("POST", PAPER_URL, "/v2/orders", json={
            "symbol": symbol, "qty": str(qty), "side": side,
            "type": "market", "time_in_force": "day",
        })

    # --- kursdata ---
    def assets(self, status="active"):
        return self._req("GET", PAPER_URL, "/v2/assets", params={"status": status, "asset_class": "us_equity"})

    def daily_bars(self, symbols, start, end=None):
        """{symbol: {d, o, h, l, c, v}} med FÆRDIGE dagskurser (til og med i går, New York-tid)."""
        ny = datetime.now(ZoneInfo("America/New_York"))
        end = end or (ny - timedelta(days=1)).strftime("%Y-%m-%d")
        out = {}
        for k in range(0, len(symbols), 150):
            self._chunk(list(symbols[k:k + 150]), start, end, out)
        return out

    def _chunk(self, symbols, start, end, out):
        for feed in ("sip", "iex"):  # sip = alle børser; iex er reserven
            part = {s: {k: [] for k in "dohlcv"} for s in symbols}
            try:
                self._fetch(symbols, start, end, feed, part)
                out.update(part)
                return
            except RuntimeError as e:
                bad = re.search(r"invalid symbol: ([A-Za-z0-9./_-]+)", str(e))
                if bad and bad.group(1) in symbols:
                    return self._chunk([s for s in symbols if s != bad.group(1)], start, end, out)
                if feed == "iex" or not any(k in str(e) for k in (" 403 ", " 422 ")):
                    raise

    def today(self, symbols):
        """Dagens kurser indtil nu: {symbol: {o, h, l, c, v, d}}. Helst alle børser, 15 min. forsinket."""
        for feed in ("delayed_sip", "iex"):
            try:
                out = {}
                for k in range(0, len(symbols), 150):
                    data = self._req("GET", DATA_URL, "/v2/stocks/snapshots", params={"symbols": ",".join(symbols[k:k + 150]), "feed": feed})
                    for s, x in (data.get("snapshots") or data).items():
                        b = (x or {}).get("dailyBar")
                        if b:
                            # iex er kun én børs, så dens volumen kan ikke sammenlignes med normalen
                            out[s] = {"d": b["t"][:10], **{q: float(b[q]) for q in "ohlc"}, "v": float(b["v"]) if feed != "iex" else 0.0}
                return out
            except RuntimeError as e:
                if feed == "iex":
                    raise
                print("Skifter til iex:", str(e)[:120])

    def _fetch(self, symbols, start, end, feed, out):
        token = None
        while True:
            params = {"symbols": ",".join(symbols), "timeframe": "1Day", "start": start, "end": end,
                      "adjustment": "all", "feed": feed, "limit": 10000}
            if token:
                params["page_token"] = token
            data = self._req("GET", DATA_URL, "/v2/stocks/bars", params=params)
            for sym, bars in (data.get("bars") or {}).items():
                for b in bars:
                    out[sym]["d"].append(b["t"][:10])
                    for k in "ohlcv":
                        out[sym][k].append(float(b[k]))
            token = data.get("next_page_token")
            if not token:
                return
