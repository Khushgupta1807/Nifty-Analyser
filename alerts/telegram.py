"""
alerts/telegram.py — sends trading signals to Telegram.
If token is missing, just prints to console. No crashing allowed.
"""

import os
import logging
from typing import Optional

import requests
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN: Optional[str] = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID: Optional[str] = os.getenv("TELEGRAM_CHAT_ID")

TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"


def _format_alert_message(
    signal: str, symbol: str, price: float,
    rsi: float, macd: float, pcr: float,
    iv_pct: float, confidence: float,
) -> str:
    """formats a clean alert message — emoji makes it scannable on mobile"""
    emoji = {"BUY": "🟢", "SELL": "🔴", "HOLD": "🟡"}.get(signal, "⚪")

    msg = (
        f"{emoji} *{signal} Signal — {symbol}*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Price: ₹{price:,.1f}\n"
        f"📊 RSI: {rsi}\n"
        f"📈 MACD: {macd}\n"
        f"🔄 PCR: {pcr:.2f}\n"
        f"📉 IV Percentile: {iv_pct:.1f}%\n"
        f"🎯 Confidence: {confidence:.0%}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ _Not financial advice_"
    )
    return msg


def send_alert(
    signal: str,
    symbol: str,
    price: float,
    rsi: float,
    macd: float,
    pcr: float,
    iv_pct: float,
    confidence: float,
) -> None:
    """sends a formatted signal alert to Telegram.
    Falls back to console print if token/chat_id isn't configured.
    Never raises — we don't want alert failures to crash the runner."""
    try:
        message = _format_alert_message(
            signal, symbol, price, rsi, macd, pcr, iv_pct, confidence
        )

        if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
            logger.info("Telegram not configured — printing to console instead")
            print("\n" + "=" * 45)
            print(" SIGNAL ALERT (console fallback)")
            print("=" * 45)
            # strip markdown for console
            clean_msg = message.replace("*", "").replace("_", "")
            print(clean_msg)
            print("=" * 45 + "\n")
            return

        url = TELEGRAM_API_URL.format(token=TELEGRAM_BOT_TOKEN)
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "Markdown",
        }

        resp = requests.post(url, json=payload, timeout=10)

        if resp.status_code == 200:
            logger.info("Telegram alert sent: %s %s @ %.1f", signal, symbol, price)
        else:
            logger.warning(
                "Telegram API returned %d: %s", resp.status_code, resp.text
            )
            # fallback to console
            print(f"[ALERT] {signal} {symbol} @ ₹{price:,.1f} (Telegram failed)")

    except Exception as e:
        logger.error("Failed to send Telegram alert: %s", e)
        # always print to console as fallback
        print(f"[ALERT] {signal} {symbol} @ ₹{price:,.1f} (error: {e})")


# ── smoke test ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("SMOKE TEST: alerts/telegram.py")
    print("=" * 60)

    print(f"\nTelegram configured: {bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)}")

    print("\nSending test alert (will print to console if no token):")
    send_alert(
        signal="BUY",
        symbol="NIFTY",
        price=22450.75,
        rsi=28,
        macd=1,
        pcr=1.45,
        iv_pct=35.2,
        confidence=0.85,
    )

    print("\n✓ telegram smoke test done")
