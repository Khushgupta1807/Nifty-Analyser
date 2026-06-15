# NSE F&O Backtesting & Live Signal Engine

A Python-based system for backtesting Nifty/BankNifty F&O strategies and generating real-time trading signals using public data from yfinance and NSE India.

> ⚠️ **Disclaimer:** This is for educational and research purposes only. Not financial advice. Use at your own risk.

---

## 📁 Project Structure

```
nse_fo_engine/
├── data/
│   ├── fetcher.py          # Data fetching (yfinance + NSE option chain)
│   └── raw/                # Cached CSV data files
├── strategy/
│   └── signals.py          # Signal generators (RSI, MACD, PCR, IV%, confluence)
├── backtest/
│   └── engine.py           # Vectorised backtesting engine
├── live/
│   └── runner.py           # Live market polling & signal generation
├── alerts/
│   └── telegram.py         # Telegram alert dispatcher
├── dashboard/
│   └── app.py              # Streamlit dashboard (4 pages)
├── notebooks/
│   └── exploration.ipynb   # EDA & signal discovery
├── logs/
│   └── app.log             # Application logs
├── .env.example            # Environment variable template
├── CHANGELOG.md            # Version history
├── requirements.txt        # Python dependencies
└── README.md               # This file
```

---

## 🚀 Setup

### 1. Clone & Install

```bash
cd nse_fo_engine
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your Telegram bot credentials (optional)
```

### 3. Verify Data Sources

```bash
python -m data.fetcher
```

This will smoke test yfinance and NSE option chain connectivity.

---

## 📊 Run Backtest

```bash
python -m backtest.engine
```

Or use the dashboard for an interactive experience:

```bash
streamlit run dashboard/app.py
```

Navigate to the **🔬 Backtest** page to:
- Select symbol (Nifty / BankNifty)
- Choose time period
- View KPIs, equity curve, drawdown chart, and trade log

---

## 📡 Run Live Signal Engine

```bash
python -m live.runner
```

The live runner:
- Polls yfinance and NSE option chain every 60 seconds
- Only runs during **IST market hours** (Mon-Fri, 09:15 - 15:30)
- Generates combined signals (RSI + MACD + PCR + VIX confluence)
- Logs every tick to `data/raw/signal_log.csv`
- Sends alerts to Telegram (or console if not configured)

---

## 📈 Run Dashboard

```bash
streamlit run dashboard/app.py
```

### 4 Pages:

| Page | What it does |
|------|-------------|
| **🔬 Backtest** | Run backtests, view KPIs, equity curve, drawdown, trade log |
| **📡 Live Signals** | Live option chain, signal badges, VIX/PCR gauges |
| **⚔️ Strategy Comparison** | Grid search RSI[10,14,21] × MACD[8,12] = 6 combos |
| **⚙️ Setup** | Environment check, data source health, cached files |

---

## 🧠 Signals Explained

### RSI (Relative Strength Index)
- **Period:** 14 (default, tunable)
- **Buy:** RSI < 30 (oversold)
- **Sell:** RSI > 70 (overbought)
- Limitation: Underperforms in sideways markets (v0.2 finding)

### MACD (Moving Average Convergence Divergence)
- **Parameters:** Fast=12, Slow=26, Signal=9
- **Buy:** MACD line crosses above signal line
- **Sell:** MACD line crosses below signal line
- Fast period is tunable (8 or 12) for strategy comparison

### Put-Call Ratio (PCR)
- **Formula:** Total Put OI ÷ Total Call OI
- **PCR > 1.0:** Market is hedged, contrarian bullish
- **PCR > 1.4:** Strong bullish signal (used in confluence)
- Source: NSE live option chain

### IV Percentile
- Rolling percentile rank of implied volatility over 252 days
- **> 80th percentile:** High IV, good for selling premium
- **< 20th percentile:** Low IV, good for buying options

### VIX-PCR Confluence
- **Bullish:** VIX > 18 AND PCR > 1.4 → Market likely to reverse up
- **Bearish:** VIX < 14 AND PCR < 0.7 → Market may reverse down
- Discovery from notebook EDA (see `notebooks/exploration.ipynb`)

### Combined Signal
- Aggregates RSI + MACD signals
- Threshold: > 0.3 = Buy, < -0.3 = Sell

---

## 📐 Backtest Metrics Explained

| Metric | Description |
|--------|------------|
| **Total Return %** | Overall portfolio return from start to end |
| **CAGR** | Compound Annual Growth Rate — annualised return |
| **Sharpe Ratio** | Risk-adjusted return (rf = 6.5%, annualised) |
| **Max Drawdown %** | Largest peak-to-trough decline |
| **Win Rate %** | Percentage of profitable trades |
| **Profit Factor** | Gross profit ÷ gross loss (> 1.0 is profitable) |

**Transaction cost:** 0.05% per trade (roughly what discount brokers charge)

---

## 📦 Data Sources

| Source | What | Symbols |
|--------|------|---------|
| **yfinance** | OHLCV + VIX | `^NSEI`, `^NSEBANK`, `^INDIAVIX` |
| **NSE API** | Live option chain | NIFTY, BANKNIFTY |

All data is cached as CSV in `data/raw/` to avoid redundant API calls.

---

## 🔔 Telegram Alerts

1. Create a Telegram bot via [@BotFather](https://t.me/BotFather)
2. Get your chat ID from [@userinfobot](https://t.me/userinfobot)
3. Add to `.env`:
   ```
   TELEGRAM_BOT_TOKEN=your_bot_token
   TELEGRAM_CHAT_ID=your_chat_id
   ```

If not configured, alerts print to console instead — no crashes.

---

## 📝 Changelog

See [CHANGELOG.md](CHANGELOG.md) for version history.

---

## 📜 License

This project is for educational purposes. Use responsibly.
