"""
dashboard/app.py — 4-page Streamlit dashboard for the NSE F&O engine.
Run with: streamlit run dashboard/app.py
"""

import os
import sys
import logging
import datetime as dt
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import streamlit as st
import pytz

# add parent to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data.fetcher import fetch_ohlcv, fetch_option_chain, fetch_india_vix
from strategy.signals import (
    rsi_signal, macd_signal, put_call_ratio_signal,
    vix_pcr_confluence_signal, combined_signal, iv_percentile_signal,
)
from backtest.engine import run_backtest

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")

# ── page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="NSE F&O Signal Engine",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── custom CSS for premium look ──────────────────────────────────────────────
st.markdown("""
<style>
    .main { background-color: #0e1117; }
    .stMetric {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
        padding: 15px;
        border-radius: 10px;
        border: 1px solid #2a2a4a;
    }
    .signal-badge-buy {
        background: linear-gradient(135deg, #00b894, #00cec9);
        color: white; padding: 8px 20px; border-radius: 20px;
        font-weight: bold; font-size: 18px; display: inline-block;
    }
    .signal-badge-sell {
        background: linear-gradient(135deg, #e17055, #d63031);
        color: white; padding: 8px 20px; border-radius: 20px;
        font-weight: bold; font-size: 18px; display: inline-block;
    }
    .signal-badge-hold {
        background: linear-gradient(135deg, #fdcb6e, #e17055);
        color: white; padding: 8px 20px; border-radius: 20px;
        font-weight: bold; font-size: 18px; display: inline-block;
    }
    div[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0a0a1a 0%, #1a1a2e 100%);
    }
    /* hide Streamlit deploy button */
    .stDeployButton { display: none !important; }
    [data-testid="stToolbar"] .stDeployButton { display: none !important; }
    header[data-testid="stHeader"] button[kind="header"] { display: none !important; }
    #MainMenu { visibility: hidden; }
    div[data-testid="stDecoration"] { display: none !important; }
</style>
""", unsafe_allow_html=True)


# ── sidebar navigation ──────────────────────────────────────────────────────
st.sidebar.title("📊 NSE F&O Engine")
st.sidebar.markdown("---")
page = st.sidebar.radio(
    "Navigate",
    ["🔬 Backtest", "📡 Live Signals", "⚔️ Strategy Comparison"],
    index=0,
)


# ════════════════════════════════════════════════════════════════════════════
# PAGE 1: BACKTEST
# ════════════════════════════════════════════════════════════════════════════
def page_backtest() -> None:
    """backtest page with KPI cards, equity curve, drawdown, and trades table"""
    st.title("🔬 Backtest Results")

    col1, col2, col3 = st.columns(3)
    with col1:
        symbol = st.selectbox("Symbol", ["^NSEI", "^NSEBANK"], index=0)
    with col2:
        period = st.selectbox("Period", ["6mo", "1y", "2y", "5y"], index=1)
    with col3:
        capital = st.number_input("Capital (₹)", value=100000, step=10000)

    if st.button("▶️ Run Backtest", type="primary", use_container_width=True):
        with st.spinner("Fetching data and running backtest..."):
            # fetch data
            df = fetch_ohlcv(symbol, period=period)
            if df.empty:
                st.error("Failed to fetch data. Check logs.")
                return

            # generate signals
            signals = combined_signal(df)
            prices = df["Close"]

            # run backtest
            metrics, trades, equity = run_backtest(signals, prices, capital)

            if not metrics:
                st.warning("Backtest produced no results.")
                return

            # ── KPI Cards ────────────────────────────────────────────────
            st.markdown("### 📈 Performance Metrics")
            k1, k2, k3, k4, k5, k6 = st.columns(6)
            k1.metric("Total Return", f"{metrics['total_return_pct']:.1f}%")
            k2.metric("CAGR", f"{metrics['cagr']:.1f}%")
            k3.metric("Sharpe Ratio", f"{metrics['sharpe']:.2f}")
            k4.metric("Max Drawdown", f"{metrics['max_drawdown_pct']:.1f}%")
            k5.metric("Win Rate", f"{metrics['win_rate_pct']:.0f}%")
            k6.metric("Profit Factor", f"{metrics['profit_factor']:.2f}")

            # ── Equity Curve ─────────────────────────────────────────────
            st.markdown("### 💰 Equity Curve")
            fig_equity = go.Figure()
            fig_equity.add_trace(go.Scatter(
                x=equity.index, y=equity.values,
                mode="lines",
                name="Equity",
                line=dict(color="#00b894", width=2),
                fill="tozeroy",
                fillcolor="rgba(0, 184, 148, 0.1)",
            ))
            fig_equity.update_layout(
                template="plotly_dark",
                height=400,
                xaxis_title="Date",
                yaxis_title="Portfolio Value (₹)",
                showlegend=False,
            )
            st.plotly_chart(fig_equity, use_container_width=True)

            # ── Drawdown Chart ───────────────────────────────────────────
            st.markdown("### 📉 Drawdown")
            running_max = equity.cummax()
            drawdown = ((equity - running_max) / running_max) * 100

            fig_dd = go.Figure()
            fig_dd.add_trace(go.Scatter(
                x=drawdown.index, y=drawdown.values,
                mode="lines",
                name="Drawdown",
                line=dict(color="#e17055", width=2),
                fill="tozeroy",
                fillcolor="rgba(225, 112, 85, 0.2)",
            ))
            fig_dd.update_layout(
                template="plotly_dark",
                height=300,
                xaxis_title="Date",
                yaxis_title="Drawdown (%)",
                showlegend=False,
            )
            st.plotly_chart(fig_dd, use_container_width=True)

            # ── Trades Table ─────────────────────────────────────────────
            st.markdown("### 📋 Trade Log")
            if not trades.empty:
                st.dataframe(
                    trades.style.map(
                        lambda v: "color: #00b894" if isinstance(v, (int, float)) and v > 0
                        else ("color: #e17055" if isinstance(v, (int, float)) and v < 0 else ""),
                        subset=["pnl", "return_pct"]
                    ),
                    use_container_width=True,
                    height=400,
                )
            else:
                st.info("No trades executed in this period.")


# ════════════════════════════════════════════════════════════════════════════
# PAGE 2: LIVE SIGNALS
# ════════════════════════════════════════════════════════════════════════════
def page_live_signals() -> None:
    """live signals page with option chain, signal badge, and gauges"""
    st.title("📡 Live Signals")

    col1, col2 = st.columns([3, 1])
    with col1:
        symbol = st.selectbox("Index", ["NIFTY", "BANKNIFTY"], key="live_symbol")
    with col2:
        if st.button("🔄 Refresh", use_container_width=True):
            st.rerun()

    with st.spinner("Fetching live data..."):
        yf_symbol = "^NSEI" if symbol == "NIFTY" else "^NSEBANK"

        # fetch data
        ohlcv = fetch_ohlcv(yf_symbol, period="5d", interval="15m")
        chain = fetch_option_chain(symbol)
        vix_series = fetch_india_vix()
        chain_available = not chain.empty

        # current price
        current_price = ohlcv["Close"].iloc[-1] if not ohlcv.empty else 0

        # signals
        sig = combined_signal(ohlcv) if not ohlcv.empty else pd.Series([0])
        current_signal = int(sig.iloc[-1])

        pcr = put_call_ratio_signal(chain) if chain_available else None
        vix_val = float(vix_series.iloc[-1]) if not vix_series.empty else 0.0
        confluence = vix_pcr_confluence_signal(vix_val, pcr if pcr is not None else 0.0)

    # ── Signal Badge ─────────────────────────────────────────────────────
    signal_map = {1: ("BUY", "buy"), -1: ("SELL", "sell"), 0: ("HOLD", "hold")}
    label, css_class = signal_map.get(current_signal, ("HOLD", "hold"))

    st.markdown(f"""
        <div style="text-align: center; margin: 20px 0;">
            <span class="signal-badge-{css_class}">{label}</span>
            <h2 style="margin-top: 10px;">₹{current_price:,.1f}</h2>
        </div>
    """, unsafe_allow_html=True)

    # ── Gauges ───────────────────────────────────────────────────────────
    g1, g2, g3 = st.columns(3)

    with g1:
        st.markdown("#### 🌡️ VIX")
        fig_vix = go.Figure(go.Indicator(
            mode="gauge+number",
            value=vix_val,
            gauge=dict(
                axis=dict(range=[0, 40]),
                bar=dict(color="#00b894"),
                steps=[
                    dict(range=[0, 14], color="#1a1a2e"),
                    dict(range=[14, 18], color="#2d3436"),
                    dict(range=[18, 40], color="#d63031"),
                ],
                threshold=dict(line=dict(color="white", width=2), thickness=0.75, value=18),
            ),
        ))
        fig_vix.update_layout(template="plotly_dark", height=250, margin=dict(t=30, b=10))
        st.plotly_chart(fig_vix, use_container_width=True)

    with g2:
        st.markdown("#### 🔄 PCR")
        if pcr is not None:
            fig_pcr = go.Figure(go.Indicator(
                mode="gauge+number",
                value=pcr,
                number=dict(valueformat=".2f"),
                gauge=dict(
                    axis=dict(range=[0, 2.5]),
                    bar=dict(color="#6c5ce7"),
                    steps=[
                        dict(range=[0, 0.7], color="#d63031"),
                        dict(range=[0.7, 1.0], color="#2d3436"),
                        dict(range=[1.0, 1.4], color="#1a1a2e"),
                        dict(range=[1.4, 2.5], color="#00b894"),
                    ],
                    threshold=dict(line=dict(color="white", width=2), thickness=0.75, value=1.4),
                ),
            ))
            fig_pcr.update_layout(template="plotly_dark", height=250, margin=dict(t=30, b=10))
            st.plotly_chart(fig_pcr, use_container_width=True)
        else:
            st.markdown("""
                <div style="text-align: center; padding: 40px;
                            background: #2d343633;
                            border: 2px solid #2d3436;
                            border-radius: 15px; margin-top: 10px;">
                    <h2 style="color: #636e72; margin: 0;">N/A</h2>
                    <p style="color: #b2bec3; margin: 5px 0 0;">Option chain unavailable</p>
                </div>
            """, unsafe_allow_html=True)

    with g3:
        st.markdown("#### 🎯 Confluence")
        conf_color = {1: "#00b894", -1: "#d63031", 0: "#fdcb6e"}
        conf_label = {1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"}
        st.markdown(f"""
            <div style="text-align: center; padding: 40px;
                        background: {conf_color[confluence]}33;
                        border: 2px solid {conf_color[confluence]};
                        border-radius: 15px; margin-top: 10px;">
                <h2 style="color: {conf_color[confluence]}; margin: 0;">
                    {conf_label[confluence]}
                </h2>
                <p style="color: #ccc; margin: 5px 0 0;">VIX-PCR Signal</p>
            </div>
        """, unsafe_allow_html=True)

    # ── Option Chain Table ───────────────────────────────────────────────
    st.markdown("### 🔗 Option Chain")
    if chain_available:
        # filter to nearest expiry
        if "expiry" in chain.columns:
            nearest_expiry = chain["expiry"].min()
            chain_nearest = chain[chain["expiry"] == nearest_expiry].copy()
            st.caption(f"Expiry: {nearest_expiry}")
        else:
            chain_nearest = chain.copy()

        st.dataframe(
            chain_nearest.sort_values("strike"),
            use_container_width=True,
            height=500,
        )
    else:
        st.warning(
            "⚠️ **Option chain data is currently unavailable.**\n\n"
            "This typically happens when the NSE website blocks API requests from "
            "non-Indian IP addresses or outside market hours. "
            "PCR and confluence signals will use cached data when available."
        )

    # ── Signal Log ───────────────────────────────────────────────────────
    signal_log_path = Path(__file__).resolve().parent.parent / "data" / "raw" / "signal_log.csv"
    if signal_log_path.exists():
        st.markdown("### 📜 Recent Signal Log")
        log_df = pd.read_csv(signal_log_path)
        st.dataframe(log_df.tail(20), use_container_width=True)


# ════════════════════════════════════════════════════════════════════════════
# PAGE 3: STRATEGY COMPARISON
# ════════════════════════════════════════════════════════════════════════════
def page_strategy_comparison() -> None:
    """compare RSI[10,14,21] x MACD_fast[8,12] = 6 strategy combos"""
    st.title("⚔️ Strategy Comparison")

    col1, col2 = st.columns(2)
    with col1:
        symbol = st.selectbox("Symbol", ["^NSEI", "^NSEBANK"], key="comp_symbol")
    with col2:
        period = st.selectbox("Period", ["1y", "2y", "5y"], key="comp_period")

    if st.button("▶️ Run Comparison", type="primary", use_container_width=True):
        with st.spinner("Running 6 strategy combinations..."):
            df = fetch_ohlcv(symbol, period=period)
            if df.empty:
                st.error("Failed to fetch data.")
                return

            prices = df["Close"]

            rsi_periods = [10, 14, 21]
            macd_fasts = [8, 12]
            results = []

            progress_bar = st.progress(0)
            total = len(rsi_periods) * len(macd_fasts)
            idx = 0

            for rsi_p in rsi_periods:
                for macd_f in macd_fasts:
                    idx += 1
                    progress_bar.progress(idx / total)

                    # generate combined signal with custom params
                    rsi_sig = rsi_signal(df, period=rsi_p)
                    macd_sig = macd_signal(df, fast=macd_f)
                    combined = ((rsi_sig + macd_sig) / 2.0)
                    final_sig = pd.Series(0, index=df.index, dtype=int)
                    final_sig[combined > 0.3] = 1
                    final_sig[combined < -0.3] = -1

                    metrics, _, equity = run_backtest(final_sig, prices)
                    if metrics:
                        metrics["strategy"] = f"RSI({rsi_p}) + MACD({macd_f},26,9)"
                        metrics["rsi_period"] = rsi_p
                        metrics["macd_fast"] = macd_f
                        results.append(metrics)

            progress_bar.empty()

            if not results:
                st.warning("No results produced.")
                return

            results_df = pd.DataFrame(results)

            # ── Results Table ────────────────────────────────────────────
            st.markdown("### 📊 Comparison Results")
            display_cols = [
                "strategy", "total_return_pct", "cagr", "sharpe",
                "max_drawdown_pct", "win_rate_pct", "profit_factor", "total_trades"
            ]
            st.dataframe(
                results_df[display_cols].sort_values("sharpe", ascending=False),
                use_container_width=True,
            )

            # ── Bar Chart ────────────────────────────────────────────────
            st.markdown("### 📈 Sharpe Ratio Comparison")
            fig_sharpe = px.bar(
                results_df.sort_values("sharpe", ascending=True),
                x="sharpe",
                y="strategy",
                orientation="h",
                color="sharpe",
                color_continuous_scale="RdYlGn",
            )
            fig_sharpe.update_layout(
                template="plotly_dark",
                height=350,
                showlegend=False,
                xaxis_title="Sharpe Ratio",
                yaxis_title="",
            )
            st.plotly_chart(fig_sharpe, use_container_width=True)

            # ── Return vs Drawdown Scatter ───────────────────────────────
            st.markdown("### 🎯 Return vs Max Drawdown")
            fig_scatter = px.scatter(
                results_df,
                x="max_drawdown_pct",
                y="total_return_pct",
                text="strategy",
                size="total_trades",
                color="sharpe",
                color_continuous_scale="Viridis",
            )
            fig_scatter.update_traces(textposition="top center")
            fig_scatter.update_layout(
                template="plotly_dark",
                height=400,
                xaxis_title="Max Drawdown (%)",
                yaxis_title="Total Return (%)",
            )
            st.plotly_chart(fig_scatter, use_container_width=True)


# ── Page Router ──────────────────────────────────────────────────────────────
if "🔬 Backtest" in page:
    page_backtest()
elif "📡 Live Signals" in page:
    page_live_signals()
elif "⚔️ Strategy Comparison" in page:
    page_strategy_comparison()
