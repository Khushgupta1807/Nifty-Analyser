"""
data/fetcher.py — pulls OHLCV from yfinance and option chain from NSE website.
yfinance is reliable for Nifty daily data, NSE site needs session cookies.
"""

import os
import logging
import datetime as dt
from pathlib import Path
from typing import Optional

import pandas as pd
import yfinance as yf
import requests
import pytz

# ── logging setup ────────────────────────────────────────────────────────────
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "app.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

RAW_DIR = Path(__file__).resolve().parent / "raw"
RAW_DIR.mkdir(exist_ok=True)

IST = pytz.timezone("Asia/Kolkata")

# NSE headers — they block naked requests, need to look like a browser
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Encoding": "gzip, deflate, br",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com",
    "Accept": "application/json, text/plain, */*",
}


def _sanitize_symbol(symbol: str) -> str:
    """strips whitespace and uppercases — probably overkill but keeps things clean"""
    return symbol.strip().upper()


def _get_nse_session() -> requests.Session:
    """NSE needs a session cookie, so we hit the homepage first then use that session.
    v0.3 fix: without this, the option chain API returns 401."""
    session = requests.Session()
    session.headers.update(NSE_HEADERS)
    try:
        # warm up the session with homepage cookies
        resp = session.get("https://www.nseindia.com", timeout=10)
        resp.raise_for_status()
        logger.info("NSE session established, cookies: %d", len(session.cookies))
    except requests.RequestException as e:
        logger.warning("NSE homepage hit failed: %s — will try API anyway", e)
    return session


def fetch_ohlcv(
    symbol: str, period: str = "1y", interval: str = "1d"
) -> pd.DataFrame:
    """yfinance is reliable for Nifty, using it as default.
    Downloads OHLCV and caches to CSV so we don't hammer the API."""
    symbol = _sanitize_symbol(symbol)
    cache_file = RAW_DIR / f"{symbol.replace('^', '')}_ohlcv.csv"
    try:
        logger.info("Fetching OHLCV for %s (period=%s, interval=%s)", symbol, period, interval)
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval)

        if df.empty:
            logger.warning("yfinance returned empty data for %s", symbol)
            return pd.DataFrame()

        # v0.4 fix: yfinance returns UTC timestamps, convert to IST
        if df.index.tz is not None:
            df.index = df.index.tz_convert(IST)
        else:
            df.index = df.index.tz_localize("UTC").tz_convert(IST)

        df.to_csv(cache_file)
        logger.info("Cached %d rows to %s", len(df), cache_file.name)
        return df

    except Exception as e:
        logger.error("Failed to fetch OHLCV for %s: %s", symbol, e)
        # try loading from cache if available
        if cache_file.exists():
            logger.info("Loading stale cache for %s", symbol)
            return pd.read_csv(cache_file, index_col=0, parse_dates=True)
        return pd.DataFrame()


def fetch_option_chain(symbol: str = "NIFTY") -> pd.DataFrame:
    """Scrapes NSE option chain — the public API is undocumented but stable.
    Returns a tidy df with strike, expiry, CE/PE LTP/OI/IV columns."""
    symbol = _sanitize_symbol(symbol)
    cache_file = RAW_DIR / f"{symbol}_option_chain.csv"
    url = f"https://www.nseindia.com/api/option-chain-indices?symbol={symbol}"

    try:
        session = _get_nse_session()
        logger.info("Fetching option chain for %s", symbol)
        resp = session.get(url, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        records = data.get("records", {})
        chain_data = records.get("data", [])

        if not chain_data:
            logger.warning("Empty option chain data for %s", symbol)
            return pd.DataFrame()

        rows = []
        for item in chain_data:
            row = {
                "strike": item.get("strikePrice"),
                "expiry": item.get("expiryDate"),
            }

            ce = item.get("CE", {})
            pe = item.get("PE", {})

            row["CE_LTP"] = ce.get("lastPrice", 0)
            row["PE_LTP"] = pe.get("lastPrice", 0)
            row["CE_OI"] = ce.get("openInterest", 0)
            row["PE_OI"] = pe.get("openInterest", 0)
            row["CE_IV"] = ce.get("impliedVolatility", 0)
            row["PE_IV"] = pe.get("impliedVolatility", 0)

            rows.append(row)

        df = pd.DataFrame(rows)

        # parse expiry to datetime
        if "expiry" in df.columns and not df.empty:
            df["expiry"] = pd.to_datetime(df["expiry"], format="%d-%b-%Y", errors="coerce")

        # TODO: handle weekly expiry edge case — monthly and weekly have different structures

        df.to_csv(cache_file, index=False)
        logger.info("Cached %d option chain rows to %s", len(df), cache_file.name)
        return df

    except Exception as e:
        logger.error("Failed to fetch option chain for %s: %s", symbol, e)
        if cache_file.exists():
            logger.info("Loading stale option chain cache for %s", symbol)
            return pd.read_csv(cache_file, parse_dates=["expiry"])
        return pd.DataFrame()


def fetch_india_vix() -> pd.Series:
    """Pulls India VIX from yfinance — ^INDIAVIX ticker.
    Returns the Close series which is what everyone uses for VIX level."""
    cache_file = RAW_DIR / "INDIAVIX_close.csv"
    try:
        logger.info("Fetching India VIX")
        ticker = yf.Ticker("^INDIAVIX")
        df = ticker.history(period="1y", interval="1d")

        if df.empty:
            logger.warning("yfinance returned empty VIX data")
            return pd.Series(dtype=float)

        # v0.4 fix: timezone alignment with IST
        if df.index.tz is not None:
            df.index = df.index.tz_convert(IST)
        else:
            df.index = df.index.tz_localize("UTC").tz_convert(IST)

        vix_series = df["Close"]
        vix_series.to_csv(cache_file)
        logger.info("VIX data cached, latest value: %.2f", vix_series.iloc[-1])
        return vix_series

    except Exception as e:
        logger.error("Failed to fetch India VIX: %s", e)
        if cache_file.exists():
            s = pd.read_csv(cache_file, index_col=0, parse_dates=True).squeeze()
            return s
        return pd.Series(dtype=float)


# ── quick smoke test ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("SMOKE TEST: data/fetcher.py")
    print("=" * 60)

    print("\n1. fetch_ohlcv('^NSEI', '5d'):")
    ohlcv = fetch_ohlcv("^NSEI", period="5d")
    print(ohlcv.head() if not ohlcv.empty else "  [empty — might be a weekend/holiday]")

    print("\n2. fetch_india_vix():")
    vix = fetch_india_vix()
    print(f"  Latest VIX: {vix.iloc[-1]:.2f}" if not vix.empty else "  [empty]")

    print("\n3. fetch_option_chain('NIFTY'):")
    chain = fetch_option_chain("NIFTY")
    print(chain.head() if not chain.empty else "  [empty — NSE might block non-Indian IPs]")

    print("\n✓ fetcher smoke test done")
