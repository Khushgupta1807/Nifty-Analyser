"""
backtest/engine.py — vectorised backtesting, no loops allowed.
Pandas does all the heavy lifting. Transaction cost is 0.05% per trade
which is roughly what zerodha charges for intraday.
"""

import logging
from typing import Tuple, Dict

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

TRANSACTION_COST = 0.0005  # 0.05% per trade
RISK_FREE_RATE = 0.065     # RBI repo-ish rate, used for Sharpe


def _compute_metrics(
    equity: pd.Series, trades_df: pd.DataFrame, capital: float
) -> Dict[str, float]:
    """computes all the backtest metrics from equity curve and trades.
    Nothing fancy, standard quant metrics."""

    total_return_pct = ((equity.iloc[-1] - capital) / capital) * 100

    # CAGR
    n_days = (equity.index[-1] - equity.index[0]).days
    n_years = max(n_days / 365.25, 0.01)  # avoid division by zero
    cagr = ((equity.iloc[-1] / capital) ** (1 / n_years) - 1) * 100

    # Sharpe ratio (annualised, daily returns)
    daily_returns = equity.pct_change().dropna()
    excess_returns = daily_returns - (RISK_FREE_RATE / 252)
    sharpe = (excess_returns.mean() / excess_returns.std()) * np.sqrt(252) if excess_returns.std() > 0 else 0.0

    # max drawdown
    running_max = equity.cummax()
    drawdown = (equity - running_max) / running_max
    max_drawdown_pct = drawdown.min() * 100

    # win rate and profit factor from trades
    if not trades_df.empty and "pnl" in trades_df.columns:
        winning = trades_df[trades_df["pnl"] > 0]
        losing = trades_df[trades_df["pnl"] <= 0]

        win_rate_pct = (len(winning) / len(trades_df)) * 100 if len(trades_df) > 0 else 0.0

        gross_profit = winning["pnl"].sum() if not winning.empty else 0.0
        gross_loss = abs(losing["pnl"].sum()) if not losing.empty else 0.001  # avoid div/0
        profit_factor = gross_profit / gross_loss
    else:
        win_rate_pct = 0.0
        profit_factor = 0.0

    return {
        "total_return_pct": round(total_return_pct, 2),
        "cagr": round(cagr, 2),
        "sharpe": round(sharpe, 3),
        "max_drawdown_pct": round(max_drawdown_pct, 2),
        "win_rate_pct": round(win_rate_pct, 2),
        "profit_factor": round(profit_factor, 3),
        "total_trades": len(trades_df),
        "n_days": n_days,
    }


def run_backtest(
    signals: pd.Series,
    prices: pd.Series,
    capital: float = 100000,
) -> Tuple[Dict[str, float], pd.DataFrame, pd.Series]:
    """fully vectorised backtest — signals are 1 (buy), -1 (sell), 0 (hold).
    We go long on buy, flat on sell. No shorting for now.
    Returns (metrics_dict, trades_dataframe, equity_series)."""
    try:
        # align signals and prices to the same index
        common_idx = signals.index.intersection(prices.index)
        signals = signals.loc[common_idx]
        prices = prices.loc[common_idx]

        if signals.empty or prices.empty:
            logger.warning("Empty signals or prices — returning zero metrics")
            return {}, pd.DataFrame(), pd.Series(dtype=float)

        # ── position tracking (vectorised) ───────────────────────────────────
        # forward-fill signals: 1 means "be long", -1 or 0 means "be flat"
        position = signals.replace(0, np.nan).ffill().fillna(0)
        position = position.clip(lower=0)  # no shorting, clamp to 0 or 1

        # detect trade entries/exits
        position_change = position.diff().fillna(0)
        trade_entries = position_change == 1   # going long
        trade_exits = position_change == -1    # going flat

        # ── returns calculation ──────────────────────────────────────────────
        daily_returns = prices.pct_change().fillna(0)

        # subtract transaction cost at entry and exit points
        cost_series = pd.Series(0.0, index=common_idx)
        cost_series[trade_entries] = TRANSACTION_COST
        cost_series[trade_exits] = TRANSACTION_COST

        # strategy returns: only earn returns when position = 1
        strategy_returns = (position.shift(1).fillna(0) * daily_returns) - cost_series

        # ── equity curve ─────────────────────────────────────────────────────
        equity = capital * (1 + strategy_returns).cumprod()

        # ── build trades table ───────────────────────────────────────────────
        entry_dates = common_idx[trade_entries]
        exit_dates = common_idx[trade_exits]

        # pair up entries and exits
        n_trades = min(len(entry_dates), len(exit_dates))
        trades_list = []
        for i in range(n_trades):
            entry_price = prices.loc[entry_dates[i]]
            exit_price = prices.loc[exit_dates[i]]
            pnl = exit_price - entry_price - (entry_price + exit_price) * TRANSACTION_COST
            trades_list.append({
                "entry_date": entry_dates[i],
                "exit_date": exit_dates[i],
                "entry_price": round(entry_price, 2),
                "exit_price": round(exit_price, 2),
                "pnl": round(pnl, 2),
                "return_pct": round((pnl / entry_price) * 100, 2),
            })

        trades_df = pd.DataFrame(trades_list)

        # ── metrics ──────────────────────────────────────────────────────────
        metrics = _compute_metrics(equity, trades_df, capital)

        logger.info(
            "Backtest done: %d trades, return=%.1f%%, sharpe=%.2f, maxDD=%.1f%%",
            metrics["total_trades"], metrics["total_return_pct"],
            metrics["sharpe"], metrics["max_drawdown_pct"]
        )

        return metrics, trades_df, equity

    except Exception as e:
        logger.error("Backtest failed: %s", e)
        return {}, pd.DataFrame(), pd.Series(dtype=float)


# ── smoke test ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("SMOKE TEST: backtest/engine.py")
    print("=" * 60)

    # create synthetic data
    np.random.seed(42)
    dates = pd.date_range("2023-01-01", periods=252, freq="B")
    prices = pd.Series(18000 + np.cumsum(np.random.randn(252) * 80), index=dates)

    # create a simple signal: buy when price dips, sell when it rises
    rolling_mean = prices.rolling(20).mean()
    signals = pd.Series(0, index=dates, dtype=int)
    signals[prices < rolling_mean * 0.98] = 1
    signals[prices > rolling_mean * 1.02] = -1

    metrics, trades, equity = run_backtest(signals, prices)

    print("\nMetrics:")
    for k, v in metrics.items():
        print(f"  {k}: {v}")

    print(f"\nTrades: {len(trades)}")
    if not trades.empty:
        print(trades.head())

    print(f"\nEquity curve: {len(equity)} points")
    print(f"  Start: {equity.iloc[0]:,.0f}")
    print(f"  End:   {equity.iloc[-1]:,.0f}")

    print("\n✓ backtest smoke test done")
