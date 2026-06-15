# Changelog

All notable changes to the NSE F&O Backtesting & Live Signal Engine.

## [v0.4] - 2025-12-10

### Fixed
- yfinance timezone offset bug for IST — timestamps were showing up as UTC
  which messed up the market hours check in live runner. Now converting with
  `tz_convert("Asia/Kolkata")` everywhere.

### Changed
- VIX data also converted to IST for consistency.

---

## [v0.3] - 2025-11-28

### Fixed
- NSE option chain needs session cookie — was getting 401 errors on direct API
  calls. Fixed by using `requests.Session()` and hitting the homepage first
  to grab the session cookies before fetching the chain data.

### Added
- `_get_nse_session()` helper in fetcher.py.
- Proper User-Agent and Referer headers to avoid blocks.

---

## [v0.2] - 2025-11-15

### Added
- PCR (Put-Call Ratio) signal from NSE option chain data.
- VIX-PCR confluence signal — discovered that RSI alone underperforms in
  sideways markets. When VIX > 18 AND PCR > 1.4, Nifty tends to reverse up.
  See `notebooks/exploration.ipynb` for the analysis.

### Changed
- Combined signal now includes RSI + MACD (was RSI-only before).

---

## [v0.1] - 2025-10-30

### Added
- Initial backtest skeleton with vectorised pandas engine.
- RSI and MACD signal generators.
- yfinance data fetcher with CSV caching.
- Basic Streamlit dashboard (single page).
- Project structure and requirements.
