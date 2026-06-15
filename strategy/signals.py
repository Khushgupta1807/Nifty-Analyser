"""
strategy/signals.py — all the signal generators live here.
RSI alone isn't great in sideways markets (v0.2 finding), so we combine
multiple signals for better accuracy.
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def _ensure_close_column(df: pd.DataFrame) -> pd.Series:
    """makes sure we can find a Close column — handles yfinance quirks
    where sometimes it's 'close' lowercase after resampling"""
    if "Close" in df.columns:
        return df["Close"]
    elif "close" in df.columns:
        return df["close"]
    elif "Adj Close" in df.columns:
        return df["Adj Close"]
    else:
        raise KeyError("No Close/close/Adj Close column found in DataFrame")


def rsi_signal(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """classic RSI — below 30 is oversold (buy), above 70 is overbought (sell).
    Returns a series of 1 (buy), -1 (sell), 0 (neutral)."""
    try:
        close = _ensure_close_column(df)
        delta = close.diff()

        gain = delta.where(delta > 0, 0.0)
        loss = (-delta).where(delta < 0, 0.0)

        avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
        avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        signal = pd.Series(0, index=df.index, dtype=int)
        signal[rsi < 30] = 1   # oversold → buy
        signal[rsi > 70] = -1  # overbought → sell

        logger.info("RSI signal generated: %d buys, %d sells",
                     (signal == 1).sum(), (signal == -1).sum())
        return signal

    except Exception as e:
        logger.error("RSI signal failed: %s", e)
        return pd.Series(0, index=df.index, dtype=int)


def macd_signal(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal_period: int = 9) -> pd.Series:
    """MACD crossover — when MACD crosses above signal line = buy, below = sell.
    Default 12/26/9 but fast period is tunable for strategy comparison."""
    try:
        close = _ensure_close_column(df)

        ema_fast = close.ewm(span=fast, adjust=False).mean()
        ema_slow = close.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()

        # crossover detection using vectorized shift
        macd_above = (macd_line > signal_line).astype(int)
        crossover = macd_above.diff()

        signal = pd.Series(0, index=df.index, dtype=int)
        signal[crossover == 1] = 1    # bullish crossover
        signal[crossover == -1] = -1  # bearish crossover

        logger.info("MACD(%d,%d,%d) signal: %d buys, %d sells",
                     fast, slow, signal_period,
                     (signal == 1).sum(), (signal == -1).sum())
        return signal

    except Exception as e:
        logger.error("MACD signal failed: %s", e)
        return pd.Series(0, index=df.index, dtype=int)


def iv_percentile_signal(iv: pd.Series, lookback: int = 252) -> pd.Series:
    """IV percentile rank over a rolling window — high IV = good for selling premium.
    Above 80th percentile → sell signal (-1), below 20th → buy signal (1)."""
    try:
        if iv.empty:
            logger.warning("Empty IV series passed to iv_percentile_signal")
            return pd.Series(dtype=float)

        iv_pct = iv.rolling(window=lookback, min_periods=30).apply(
            lambda x: pd.Series(x).rank(pct=True).iloc[-1], raw=False
        )

        signal = pd.Series(0, index=iv.index, dtype=int)
        signal[iv_pct > 0.8] = -1   # high IV → sell premium
        signal[iv_pct < 0.2] = 1    # low IV → buy

        logger.info("IV percentile signal generated over %d lookback", lookback)
        return signal

    except Exception as e:
        logger.error("IV percentile signal failed: %s", e)
        return pd.Series(0, index=iv.index, dtype=int)


def put_call_ratio_signal(chain_df: pd.DataFrame) -> float:
    """PCR = total put OI / total call OI from the option chain.
    High PCR (>1.0) usually means market is hedged/bearish, 
    but contrarian view says it's actually bullish."""
    try:
        if chain_df.empty:
            logger.warning("Empty chain passed to PCR signal")
            return 0.0

        total_pe_oi = chain_df["PE_OI"].sum()
        total_ce_oi = chain_df["CE_OI"].sum()

        if total_ce_oi == 0:
            logger.warning("Zero CE OI — can't compute PCR")
            return 0.0

        pcr = total_pe_oi / total_ce_oi
        logger.info("PCR computed: %.3f (PE_OI=%d, CE_OI=%d)",
                     pcr, total_pe_oi, total_ce_oi)
        return round(pcr, 4)

    except Exception as e:
        logger.error("PCR signal failed: %s", e)
        return 0.0


def vix_pcr_confluence_signal(vix: float, pcr: float) -> int:
    """v0.2 discovery: when VIX > 18 AND PCR > 1.4 together, Nifty tends to reverse up.
    This is the confluence signal from notebook exploration.
    Returns +1 (bullish), -1 (bearish), 0 (no signal)."""
    try:
        if vix > 18 and pcr > 1.4:
            logger.info("Bullish confluence: VIX=%.1f (>18), PCR=%.2f (>1.4)", vix, pcr)
            return 1
        elif vix < 14 and pcr < 0.7:
            logger.info("Bearish confluence: VIX=%.1f (<14), PCR=%.2f (<0.7)", vix, pcr)
            return -1
        else:
            return 0

    except Exception as e:
        logger.error("VIX-PCR confluence failed: %s", e)
        return 0


# TODO: add weighted scoring — RSI and MACD shouldn't have equal weight in trending markets
def combined_signal(df: pd.DataFrame) -> pd.Series:
    """combines RSI + MACD into a single signal. Positive = buy, negative = sell.
    Simple average for now but should probably be weighted (see TODO above)."""
    try:
        rsi_sig = rsi_signal(df)
        macd_sig = macd_signal(df)

        # average the signals and round — keeps it simple
        combined = (rsi_sig + macd_sig) / 2.0

        # discretize: >0.3 = buy, <-0.3 = sell, else neutral
        final = pd.Series(0, index=df.index, dtype=int)
        final[combined > 0.3] = 1
        final[combined < -0.3] = -1

        logger.info("Combined signal: %d buys, %d sells, %d neutral",
                     (final == 1).sum(), (final == -1).sum(), (final == 0).sum())
        return final

    except Exception as e:
        logger.error("Combined signal failed: %s", e)
        return pd.Series(0, index=df.index, dtype=int)


# ── smoke test ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("SMOKE TEST: strategy/signals.py")
    print("=" * 60)

    # create dummy price data for testing
    np.random.seed(42)
    dates = pd.date_range("2023-01-01", periods=300, freq="B")
    prices = 18000 + np.cumsum(np.random.randn(300) * 100)
    test_df = pd.DataFrame({"Close": prices}, index=dates)

    print("\n1. RSI signal:")
    rsi = rsi_signal(test_df)
    print(f"   Buys: {(rsi == 1).sum()}, Sells: {(rsi == -1).sum()}")

    print("\n2. MACD signal:")
    macd = macd_signal(test_df)
    print(f"   Buys: {(macd == 1).sum()}, Sells: {(macd == -1).sum()}")

    print("\n3. PCR signal:")
    mock_chain = pd.DataFrame({"PE_OI": [5000, 8000, 3000], "CE_OI": [4000, 5000, 2000]})
    pcr = put_call_ratio_signal(mock_chain)
    print(f"   PCR: {pcr}")

    print("\n4. VIX-PCR confluence:")
    conf = vix_pcr_confluence_signal(vix=20.5, pcr=1.5)
    print(f"   Signal: {conf} (expected: 1)")

    print("\n5. Combined signal:")
    combined = combined_signal(test_df)
    print(f"   Buys: {(combined == 1).sum()}, Sells: {(combined == -1).sum()}")

    print("\n✓ signals smoke test done")
