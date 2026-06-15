"""
live/runner.py — polls market data during IST trading hours and generates live signals.
Only runs Mon-Fri 09:15-15:30 IST. Logs everything to CSV.
"""

import os
import sys
import time
import logging
import datetime as dt
from pathlib import Path
from typing import Optional

import pandas as pd
import pytz

# add parent to path so we can import sibling packages
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.fetcher import fetch_ohlcv, fetch_option_chain, fetch_india_vix
from strategy.signals import (
    rsi_signal, macd_signal, put_call_ratio_signal,
    vix_pcr_confluence_signal, combined_signal,
)
from alerts.telegram import send_alert

logger = logging.getLogger(__name__)

IST = pytz.timezone("Asia/Kolkata")
MARKET_OPEN = dt.time(9, 15)
MARKET_CLOSE = dt.time(15, 30)

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

SIGNAL_LOG_FILE = RAW_DIR / "signal_log.csv"


def _is_market_hours() -> bool:
    """checks if current IST time is within NSE trading hours (Mon-Fri, 09:15-15:30)"""
    now_ist = dt.datetime.now(IST)
    # Monday=0, Friday=4
    if now_ist.weekday() > 4:
        return False
    current_time = now_ist.time()
    return MARKET_OPEN <= current_time <= MARKET_CLOSE


def _log_signal_to_csv(
    timestamp: str, symbol: str, price: float, signal: int,
    rsi_val: float, pcr_val: float, vix_val: float, confidence: float
) -> None:
    """appends signal data to the rolling CSV log"""
    row = pd.DataFrame([{
        "timestamp": timestamp,
        "symbol": symbol,
        "price": price,
        "signal": signal,
        "rsi": rsi_val,
        "pcr": pcr_val,
        "vix": vix_val,
        "confidence": confidence,
    }])
    header = not SIGNAL_LOG_FILE.exists()
    row.to_csv(SIGNAL_LOG_FILE, mode="a", header=header, index=False)


def poll_and_signal(symbol: str = "NIFTY", interval_sec: int = 60) -> None:
    """main polling loop — fetches data, generates signals, sends alerts.
    Runs continuously during market hours, sleeps outside them.
    Press Ctrl+C to stop."""

    yf_symbol = "^NSEI" if symbol == "NIFTY" else f"^{symbol}"
    logger.info("Starting live runner for %s (yf: %s), poll every %ds",
                symbol, yf_symbol, interval_sec)

    try:
        while True:
            now_ist = dt.datetime.now(IST)

            if not _is_market_hours():
                logger.info("Outside market hours (%s IST). Sleeping 60s...",
                           now_ist.strftime("%H:%M"))
                time.sleep(60)
                continue

            logger.info("── Polling at %s IST ──", now_ist.strftime("%H:%M:%S"))

            # fetch latest data
            ohlcv = fetch_ohlcv(yf_symbol, period="5d", interval="15m")
            chain = fetch_option_chain(symbol)
            vix_series = fetch_india_vix()

            if ohlcv.empty:
                logger.warning("No OHLCV data, skipping this tick")
                time.sleep(interval_sec)
                continue

            current_price = ohlcv["Close"].iloc[-1]

            # generate signals
            sig = combined_signal(ohlcv)
            current_signal = int(sig.iloc[-1]) if not sig.empty else 0

            # RSI for reporting
            rsi_vals = rsi_signal(ohlcv)
            rsi_current = int(rsi_vals.iloc[-1]) if not rsi_vals.empty else 0

            # MACD for reporting
            macd_vals = macd_signal(ohlcv)
            macd_current = int(macd_vals.iloc[-1]) if not macd_vals.empty else 0

            # PCR
            pcr_val = put_call_ratio_signal(chain) if not chain.empty else 0.0

            # VIX
            vix_val = float(vix_series.iloc[-1]) if not vix_series.empty else 0.0

            # confluence check
            confluence = vix_pcr_confluence_signal(vix_val, pcr_val)

            # confidence: how many signals agree
            signals_list = [current_signal, confluence]
            confidence = abs(sum(signals_list)) / max(len(signals_list), 1)

            timestamp = now_ist.strftime("%Y-%m-%d %H:%M:%S")

            # log to CSV
            _log_signal_to_csv(
                timestamp, symbol, current_price,
                current_signal, rsi_current, pcr_val, vix_val, confidence
            )

            # send alert if there's an actionable signal
            signal_label = {1: "BUY", -1: "SELL", 0: "HOLD"}.get(current_signal, "HOLD")
            logger.info(
                "Signal: %s | Price: %.1f | RSI: %d | PCR: %.2f | VIX: %.1f | Conf: %.1f",
                signal_label, current_price, rsi_current, pcr_val, vix_val, confidence
            )

            if current_signal != 0:
                send_alert(
                    signal=signal_label,
                    symbol=symbol,
                    price=current_price,
                    rsi=rsi_current,
                    macd=macd_current,
                    pcr=pcr_val,
                    iv_pct=0.0,  # would need IV percentile calc here
                    confidence=confidence,
                )

            time.sleep(interval_sec)

    except KeyboardInterrupt:
        logger.info("Live runner stopped by user (Ctrl+C)")
        print("\n✓ Live runner stopped.")


# ── smoke test ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
        handlers=[logging.StreamHandler()],
    )

    print("=" * 60)
    print("SMOKE TEST: live/runner.py")
    print("=" * 60)

    print(f"\nMarket hours check: {_is_market_hours()}")
    print(f"Current IST: {dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Signal log file: {SIGNAL_LOG_FILE}")
    print("\nTo run live: python -m live.runner")
    print("(Will only generate signals during market hours Mon-Fri 09:15-15:30 IST)")

    print("\n✓ live runner smoke test done")
