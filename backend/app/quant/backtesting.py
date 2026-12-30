"""Strict walk-forward backtesting engine with zero look-ahead bias.

Features:
- Expanding-window chronological retraining (future bars NEVER enter training!)
- Configurable transaction cost & slippage (bps)
- Buy-and-hold benchmark comparison
- Directional accuracy, MAE, RMSE, Brier score, probability calibration buckets
- Strategy Sharpe ratio & maximum drawdown
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from app.quant.forecasting import FEATURE_COLS, build_feature_matrix


def run_walk_forward_backtest(
    bars: list[dict[str, Any]],
    horizon_days: int = 1,
    min_train_bars: int = 45,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    model_name: str = "ridge_walk_forward",
) -> dict[str, Any]:
    if len(bars) < min_train_bars + horizon_days + 10:
        return {
            "status": "INSUFFICIENT_DATA",
            "message": (
                f"INSUFFICIENT DATA — {len(bars)} bars provided; at least "
                f"{min_train_bars + horizon_days + 10} bars required for walk-forward testing."
            ),
            "metrics": {},
        }

    df = build_feature_matrix(bars)
    df["fwd_ret"] = (df["close"].shift(-horizon_days) / df["close"]) - 1.0
    valid = df.dropna(subset=FEATURE_COLS + ["fwd_ret"]).reset_index(drop=True)
    n = len(valid)
    if n < min_train_bars + 10:
        return {
            "status": "INSUFFICIENT_DATA",
            "message": f"INSUFFICIENT DATA — only {n} usable feature rows after lag alignment.",
            "metrics": {},
        }

    cost_rate = (transaction_cost_bps + slippage_bps) / 10000.0
    equity = 1.0
    bench = 1.0
    prev_pos = 0

    preds: list[float] = []
    actuals: list[float] = []
    strat_returns: list[float] = []
    equity_curve: list[dict[str, Any]] = []
    benchmark_curve: list[dict[str, Any]] = []
    brier_terms: list[float] = []
    prob_actual_pairs: list[tuple[float, int]] = []

    X_all = valid[FEATURE_COLS].values
    y_all = valid["fwd_ret"].values
    dates = valid["interval_start"].astype(str).values

    # Strictly expanding window: at step t, train ONLY on rows whose target is realized BEFORE t
    step = max(1, horizon_days)
    for t in range(min_train_bars, n, step):
        train_end = t - horizon_days
        if train_end < 20:
            continue
        X_tr = X_all[:train_end]
        y_tr = y_all[:train_end]
        X_te = X_all[t : t + 1]
        y_true = float(y_all[t])

        scaler = StandardScaler()
        X_tr_s = scaler.fit_transform(X_tr)
        X_te_s = scaler.transform(X_te)

        reg = Ridge(alpha=5.0).fit(X_tr_s, y_tr)
        y_pred = float(reg.predict(X_te_s)[0])
        sigma = float(np.std(y_tr, ddof=1) or 0.015)

        # Convert predicted return & dispersion into calibrated positive-return probability via Gaussian CDF approx
        z = y_pred / max(sigma, 1e-4)
        p_up = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
        is_up = 1 if y_true > 0 else 0
        brier_terms.append((p_up - is_up) ** 2)
        prob_actual_pairs.append((p_up, is_up))

        pos = 1 if y_pred > cost_rate else 0
        turnover = abs(pos - prev_pos)
        net_ret = (pos * y_true) - (turnover * cost_rate)
        prev_pos = pos

        equity *= (1.0 + net_ret)
        bench *= (1.0 + y_true)
        preds.append(y_pred)
        actuals.append(y_true)
        strat_returns.append(net_ret)

        equity_curve.append({"time": dates[t], "value": round(equity, 4)})
        benchmark_curve.append({"time": dates[t], "value": round(bench, 4)})

    if not actuals:
        return {"status": "INSUFFICIENT_DATA", "message": "Not enough non-overlapping test steps.", "metrics": {}}

    preds_arr = np.array(preds)
    act_arr = np.array(actuals)
    sr_arr = np.array(strat_returns)

    dir_acc = float(np.mean((preds_arr >= 0) == (act_arr >= 0))) * 100.0
    mae = float(np.mean(np.abs(preds_arr - act_arr))) * 100.0
    rmse = float(np.sqrt(np.mean((preds_arr - act_arr) ** 2))) * 100.0
    brier = float(np.mean(brier_terms)) if brier_terms else None

    # Sharpe (annualized based on step length)
    periods_per_year = max(1.0, 252.0 / max(1, step))
    sr_std = float(np.std(sr_arr, ddof=1)) if len(sr_arr) > 1 else 0.0
    sharpe = (float(np.mean(sr_arr)) / sr_std) * math.sqrt(periods_per_year) if sr_std > 1e-8 else 0.0

    # Max drawdown
    eq_vals = np.array([pt["value"] for pt in equity_curve])
    running_max = np.maximum.accumulate(eq_vals)
    drawdowns = (eq_vals / running_max) - 1.0
    max_dd = float(np.min(drawdowns)) * 100.0

    # Calibration buckets (quintiles)
    buckets = []
    edges = [0.0, 0.2, 0.4, 0.6, 0.8, 1.01]
    for lo, hi in zip(edges[:-1], edges[1:]):
        grp = [pair for pair in prob_actual_pairs if lo <= pair[0] < hi]
        if grp:
            buckets.append({
                "range": f"{int(lo * 100)}–{min(100, int(hi * 100))}%",
                "count": len(grp),
                "avg_predicted_pct": round(float(np.mean([g[0] for g in grp])) * 100.0, 1),
                "actual_positive_pct": round(float(np.mean([g[1] for g in grp])) * 100.0, 1),
            })

    return {
        "status": "COMPLETED",
        "model_name": model_name,
        "horizon_days": horizon_days,
        "start_date": dates[min_train_bars][:10],
        "end_date": dates[-1][:10],
        "transaction_cost_bps": transaction_cost_bps,
        "slippage_bps": slippage_bps,
        "metrics": {
            "test_steps": len(actuals),
            "directional_accuracy_pct": round(dir_acc, 2),
            "mae_pct": round(mae, 3),
            "rmse_pct": round(rmse, 3),
            "brier_score": round(brier, 4) if brier is not None else None,
            "strategy_total_return_pct": round((equity - 1.0) * 100.0, 2),
            "benchmark_total_return_pct": round((bench - 1.0) * 100.0, 2),
            "excess_return_pct": round((equity - bench) * 100.0, 2),
            "sharpe_ratio": round(sharpe, 2),
            "max_drawdown_pct": round(max_dd, 2),
        },
        "equity_curve": equity_curve,
        "benchmark_curve": benchmark_curve,
        "calibration": buckets,
        "notes": (
            "Strict walk-forward expanding window with target-date embargo (train_end = t - horizon_days) "
            "to prevent look-ahead bias. Includes configurable transaction costs & slippage."
        ),
    }
