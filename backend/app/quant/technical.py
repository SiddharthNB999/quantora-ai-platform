"""Quantitative Technical Analysis Engine.

Calculates strictly from verified historical OHLCV bars (observed data):
- SMA (20, 50, 200)
- EMA (12, 26, 50)
- RSI (14)
- MACD (12, 26, 9)
- Bollinger Bands (20, 2)
- ATR (14)
- ADX (14)
- VWAP (rolling 20-bar / cumulative session)
- Historical Volatility (20-bar annualized)
- Momentum (10-bar % change)
- Volume change vs 20-bar average
- Trend strength & simple pivot-based support/resistance estimates

Returns explicit INSUFFICIENT_DATA whenever there are not enough observations.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd


def _safe_float(val: Any, decimals: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, decimals)


def compute_technical_analysis(bars: list[dict[str, Any]], timeframe: str = "1d") -> dict[str, Any]:
    """Compute technical indicators from OHLCV records sorted chronologically."""
    if not bars:
        return {
            "status": "INSUFFICIENT_DATA",
            "data_kind": "CALCULATED",
            "bar_count": 0,
            "timeframe": timeframe,
            "message": "INSUFFICIENT DATA — no verified historical OHLCV bars are stored for this instrument.",
            "indicators": {},
        }

    df = pd.DataFrame(bars).copy()
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).sort_values("interval_start").reset_index(drop=True)
    n = len(df)
    if n < 5:
        return {
            "status": "INSUFFICIENT_DATA",
            "data_kind": "CALCULATED",
            "bar_count": n,
            "timeframe": timeframe,
            "message": f"INSUFFICIENT DATA — only {n} bars available; at least 5 bars are required for baseline metrics and 30+ for full oscillators.",
            "indicators": {},
        }

    close = df["close"]
    high = df["high"]
    low = df["low"]
    vol = df["volume"].fillna(0.0)

    # Moving averages
    sma_20 = close.rolling(20).mean()
    sma_50 = close.rolling(50).mean()
    sma_200 = close.rolling(200).mean()
    ema_12 = close.ewm(span=12, adjust=False).mean() if n >= 12 else pd.Series([np.nan] * n)
    ema_26 = close.ewm(span=26, adjust=False).mean() if n >= 26 else pd.Series([np.nan] * n)
    ema_50 = close.ewm(span=50, adjust=False).mean() if n >= 50 else pd.Series([np.nan] * n)

    # RSI (14) — Wilder's smoothing
    rsi_14 = pd.Series([np.nan] * n)
    if n >= 15:
        delta = close.diff()
        gain = delta.clip(lower=0.0)
        loss = (-delta).clip(lower=0.0)
        avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0.0, np.nan)
        rsi_14 = 100.0 - (100.0 / (1.0 + rs))
        # Handle zero loss case cleanly
        rsi_14 = rsi_14.where(avg_loss != 0.0, 100.0)
        rsi_14 = rsi_14.where(avg_gain.notna(), np.nan)

    # MACD (12, 26, 9)
    macd_line = ema_12 - ema_26
    macd_signal = macd_line.ewm(span=9, adjust=False).mean() if n >= 26 else pd.Series([np.nan] * n)
    macd_hist = macd_line - macd_signal

    # Bollinger Bands (20, 2)
    bb_mid = sma_20
    bb_std = close.rolling(20).std(ddof=0)
    bb_upper = bb_mid + 2.0 * bb_std
    bb_lower = bb_mid - 2.0 * bb_std

    # True Range & ATR (14)
    prev_close = close.shift(1)
    tr = pd.concat([
        (high - low),
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    atr_14 = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean() if n >= 15 else pd.Series([np.nan] * n)

    # ADX (14)
    adx_14 = pd.Series([np.nan] * n)
    if n >= 28:
        up_move = high.diff()
        down_move = -low.diff()
        plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
        minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
        plus_di = 100.0 * (plus_dm.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean() / atr_14.replace(0.0, np.nan))
        minus_di = 100.0 * (minus_dm.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean() / atr_14.replace(0.0, np.nan))
        dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan))
        adx_14 = dx.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()

    # VWAP (cumulative across window & rolling 20-bar)
    typical_price = (high + low + close) / 3.0
    cum_vol = vol.cumsum().replace(0.0, np.nan)
    vwap_cumulative = (typical_price * vol).cumsum() / cum_vol
    roll_vol_20 = vol.rolling(20).sum().replace(0.0, np.nan)
    vwap_20 = (typical_price * vol).rolling(20).sum() / roll_vol_20

    # Historical Volatility (annualized log returns)
    log_ret = np.log(close / close.shift(1))
    annual_factor = 252.0 if timeframe in ("1d", "daily") else (252.0 * 75.0 if timeframe == "5m" else 252.0)
    hv_20 = log_ret.rolling(20).std() * math.sqrt(annual_factor) if n >= 21 else pd.Series([np.nan] * n)

    # Momentum (10-bar % change)
    mom_10 = (close / close.shift(10) - 1.0) * 100.0 if n >= 11 else pd.Series([np.nan] * n)

    # Volume change vs 20-bar average
    vol_avg_20 = vol.rolling(20).mean()
    vol_change_pct = ((vol.iloc[-1] / vol_avg_20.iloc[-1]) - 1.0) * 100.0 if (n >= 20 and vol_avg_20.iloc[-1] and vol_avg_20.iloc[-1] > 0) else None

    # Simple Support / Resistance estimates (20-bar rolling swing extremes)
    lookback = min(n, 20)
    recent_slice = df.iloc[-lookback:]
    support_est = float(recent_slice["low"].min())
    resistance_est = float(recent_slice["high"].max())

    # Trend strength classification (CALCULATED heuristic, not guarantee)
    latest_close = float(close.iloc[-1])
    sma20_last = _safe_float(sma_20.iloc[-1])
    sma50_last = _safe_float(sma_50.iloc[-1])
    adx_last = _safe_float(adx_14.iloc[-1])
    if sma20_last is not None and sma50_last is not None:
        if latest_close > sma20_last > sma50_last:
            trend = "UPTREND"
        elif latest_close < sma20_last < sma50_last:
            trend = "DOWNTREND"
        else:
            trend = "MIXED_SIDEWAYS"
    elif sma20_last is not None:
        trend = "ABOVE_SMA20" if latest_close > sma20_last else "BELOW_SMA20"
    else:
        trend = "INSUFFICIENT_HISTORY"

    trend_strength = "UNKNOWN"
    if adx_last is not None:
        trend_strength = "STRONG" if adx_last >= 25 else ("MODERATE" if adx_last >= 18 else "WEAK_RANGE")

    # Series payload for chart overlays (last 180 bars max)
    tail_idx = max(0, n - 180)
    series = []
    for i in range(tail_idx, n):
        series.append({
            "time": str(df.iloc[i]["interval_start"]),
            "sma_20": _safe_float(sma_20.iloc[i]),
            "sma_50": _safe_float(sma_50.iloc[i]),
            "ema_12": _safe_float(ema_12.iloc[i]),
            "bb_upper": _safe_float(bb_upper.iloc[i]),
            "bb_lower": _safe_float(bb_lower.iloc[i]),
            "rsi_14": _safe_float(rsi_14.iloc[i], 2),
        })

    return {
        "status": "READY",
        "data_kind": "CALCULATED",
        "timeframe": timeframe,
        "bar_count": n,
        "as_of_timestamp": str(df.iloc[-1]["interval_start"]),
        "latest_close_observed": _safe_float(latest_close),
        "indicators": {
            "sma_20": sma20_last,
            "sma_50": sma50_last,
            "sma_200": _safe_float(sma_200.iloc[-1]),
            "ema_12": _safe_float(ema_12.iloc[-1]),
            "ema_26": _safe_float(ema_26.iloc[-1]),
            "ema_50": _safe_float(ema_50.iloc[-1]),
            "rsi_14": _safe_float(rsi_14.iloc[-1], 2),
            "macd": _safe_float(macd_line.iloc[-1]),
            "macd_signal": _safe_float(macd_signal.iloc[-1]),
            "macd_histogram": _safe_float(macd_hist.iloc[-1]),
            "bollinger_upper": _safe_float(bb_upper.iloc[-1]),
            "bollinger_middle": _safe_float(bb_mid.iloc[-1]),
            "bollinger_lower": _safe_float(bb_lower.iloc[-1]),
            "atr_14": _safe_float(atr_14.iloc[-1]),
            "adx_14": adx_last,
            "vwap_20": _safe_float(vwap_20.iloc[-1]),
            "vwap_window": _safe_float(vwap_cumulative.iloc[-1]),
            "historical_volatility_annualized_pct": _safe_float(hv_20.iloc[-1] * 100.0 if pd.notna(hv_20.iloc[-1]) else None, 2),
            "momentum_10_pct": _safe_float(mom_10.iloc[-1], 2),
            "volume_change_vs_20avg_pct": _safe_float(vol_change_pct, 2),
            "support_estimate": _safe_float(support_est),
            "resistance_estimate": _safe_float(resistance_est),
            "trend": trend,
            "trend_strength": trend_strength,
        },
        "series": series,
        "notes": "Calculated strictly from observed OHLCV bars. Support/resistance are statistical 20-bar range estimates, not guaranteed price floors/ceilings.",
    }
