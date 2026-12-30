"""Probabilistic Market Forecasting Engine (Python ML/Quant — NEVER Gemini).

Models implemented:
- statistical_baseline: Empirical drift + historical volatility normal/quantile model
- ridge_linear: Regularized Ridge regression (returns) + LogisticRegression (direction)
- xgboost: XGBoost regressor/classifier ensemble
- lightgbm: LightGBM regressor/classifier ensemble
- ensemble: Weighted blend of available trained models with walk-forward validation

Strict guarantees:
- Returns INSUFFICIENT_DATA when fewer than MIN_BARS verified historical observations exist.
- Bullish + Neutral + Bearish probabilities ALWAYS total exactly 100.00%.
- Separates expected return, probability of positive return, target range, and uncertainty.
- Stores model version, feature version, data freshness, evidence, risks, and disclaimer.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

try:
    import xgboost as xgb
    HAS_XGB = True
except Exception:
    HAS_XGB = False

try:
    import lightgbm as lgb
    HAS_LGB = True
except Exception:
    HAS_LGB = False

from app.core.calendars import add_trading_days


MODEL_VERSION = "quantora-prob-v1.0.0"
FEATURE_VERSION = "feat-v1.0"
MIN_BARS_REQUIRED = 60

HORIZON_MAP: dict[str, tuple[int, bool]] = {
    "1TD": (1, True),
    "3TD": (3, True),
    "7CD": (5, False),   # ~5 trading days in 7 calendar days
    "7TD": (7, True),
    "30D": (21, False),   # ~21 trading days in 30 calendar days
    "90D": (63, False),   # ~63 trading days in 90 calendar days
}

DISCLAIMER_TEXT = (
    "Probabilistic research estimate generated strictly from historical observed data. "
    "Not investment advice and NOT a guaranteed outcome. Markets are uncertain and subject to regime shifts."
)


def _normalize_probabilities_100(p_bull: float, p_neu: float, p_bear: float) -> tuple[float, float, float]:
    """Normalize three non-negative probabilities so rounded percentages sum to exactly 100.00."""
    raw = np.array([max(0.0, p_bull), max(0.0, p_neu), max(0.0, p_bear)], dtype=float)
    s = raw.sum()
    if s <= 0 or not math.isfinite(s):
        return (33.33, 33.34, 33.33)
    pct = np.round((raw / s) * 100.0, 2)
    diff = round(100.0 - float(pct.sum()), 2)
    max_idx = int(np.argmax(pct))
    pct[max_idx] = round(float(pct[max_idx]) + diff, 2)
    return (float(pct[0]), float(pct[1]), float(pct[2]))


def build_feature_matrix(bars: list[dict[str, Any]]) -> pd.DataFrame:
    """Create strictly causal (backward-looking) time-series features — ZERO look-ahead leakage."""
    df = pd.DataFrame(bars).copy()
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["close"]).sort_values("interval_start").reset_index(drop=True)

    c = df["close"]
    h = df["high"].fillna(c)
    l = df["low"].fillna(c)
    v = df["volume"].fillna(0.0)

    df["ret_1"] = c.pct_change(1)
    df["ret_5"] = c.pct_change(5)
    df["ret_10"] = c.pct_change(10)
    df["ret_20"] = c.pct_change(20)
    df["vol_5"] = df["ret_1"].rolling(5).std()
    df["vol_20"] = df["ret_1"].rolling(20).std()
    sma10 = c.rolling(10).mean()
    sma20 = c.rolling(20).mean()
    df["dist_sma10"] = (c / sma10) - 1.0
    df["dist_sma20"] = (c / sma20) - 1.0
    df["hl_spread"] = (h - l) / c.replace(0.0, np.nan)
    vol_ma20 = v.rolling(20).mean().replace(0.0, np.nan)
    df["vol_ratio"] = (v / vol_ma20).fillna(1.0).clip(0.0, 10.0)

    # RSI 14
    delta = c.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    loss = (-delta).clip(lower=0.0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = gain / loss.replace(0.0, np.nan)
    df["rsi_14"] = (100.0 - 100.0 / (1.0 + rs)).where(loss != 0.0, 100.0) / 100.0
    return df


FEATURE_COLS = [
    "ret_1", "ret_5", "ret_10", "ret_20",
    "vol_5", "vol_20", "dist_sma10", "dist_sma20",
    "hl_spread", "vol_ratio", "rsi_14",
]


def _direction_label(ret: float, neutral_band: float) -> int:
    # 0 = BEARISH, 1 = NEUTRAL, 2 = BULLISH
    if ret > neutral_band:
        return 2
    if ret < -neutral_band:
        return 0
    return 1


def generate_forecast(
    bars: list[dict[str, Any]],
    exchange_code: str,
    horizon_code: str = "1TD",
    custom_days: Optional[int] = None,
    model_name: str = "ensemble",
    data_freshness: str = "HISTORICAL",
) -> dict[str, Any]:
    """Generate a calibrated probabilistic forecast strictly from historical OHLCV data."""
    if horizon_code == "CUSTOM" and custom_days and custom_days > 0:
        horizon_bars = min(int(custom_days), 120)
        is_td = False
    elif horizon_code in HORIZON_MAP:
        horizon_bars, is_td = HORIZON_MAP[horizon_code]
    else:
        horizon_code = "1TD"
        horizon_bars, is_td = 1, True

    if len(bars) < MIN_BARS_REQUIRED:
        return {
            "status": "INSUFFICIENT_DATA",
            "model_version_label": f"{model_name}:{MODEL_VERSION}",
            "horizon_code": horizon_code,
            "horizon_days": horizon_bars,
            "bar_count": len(bars),
            "required_bars": MIN_BARS_REQUIRED,
            "message": (
                f"INSUFFICIENT DATA — {len(bars)} historical bars available, "
                f"minimum {MIN_BARS_REQUIRED} bars required for out-of-sample probabilistic modeling."
            ),
            "disclaimer": DISCLAIMER_TEXT,
        }

    df = build_feature_matrix(bars)
    latest_row = df.iloc[-1]
    last_close = float(latest_row["close"])
    last_ts_str = str(latest_row["interval_start"])
    try:
        last_date = datetime.fromisoformat(last_ts_str.replace("Z", "+00:00")).date()
    except ValueError:
        last_date = datetime.now(timezone.utc).date()

    target_date = add_trading_days(exchange_code, last_date, horizon_bars) if is_td else (last_date + timedelta(days=horizon_bars))

    # Forward target ONLY for training rows where t + horizon_bars exists
    df["fwd_ret"] = (df["close"].shift(-horizon_bars) / df["close"]) - 1.0
    hist_daily_vol = float(df["ret_1"].tail(60).std(ddof=1) or 0.015)
    horizon_vol = max(0.005, hist_daily_vol * math.sqrt(horizon_bars))
    # Neutral band = ±0.25 standard deviations of horizon return
    neutral_band = max(0.0025, 0.25 * horizon_vol)
    df["target_cls"] = df["fwd_ret"].apply(lambda r: _direction_label(r, neutral_band) if pd.notna(r) else np.nan)

    train_df = df.dropna(subset=FEATURE_COLS + ["fwd_ret", "target_cls"]).copy()
    x_live_df = df[FEATURE_COLS].iloc[[-1]].ffill().fillna(0.0)

    if len(train_df) < 35:
        return {
            "status": "INSUFFICIENT_DATA",
            "model_version_label": f"{model_name}:{MODEL_VERSION}",
            "horizon_code": horizon_code,
            "horizon_days": horizon_bars,
            "bar_count": len(df),
            "message": f"INSUFFICIENT DATA — only {len(train_df)} complete training windows available after feature lag alignment.",
            "disclaimer": DISCLAIMER_TEXT,
        }

    # Walk-forward chronological split (80% train / 20% validation — zero shuffling!)
    split_idx = max(25, int(len(train_df) * 0.8))
    X = train_df[FEATURE_COLS].values
    y_reg = train_df["fwd_ret"].values
    y_cls = train_df["target_cls"].astype(int).values
    X_live = x_live_df.values

    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X[:split_idx])
    X_val_s = scaler.transform(X[split_idx:])
    X_all_s = scaler.fit_transform(X)
    X_live_s = scaler.transform(X_live)

    # Track individual model predictions
    model_preds: dict[str, tuple[float, np.ndarray]] = {}
    val_errors: dict[str, float] = {}

    # 1. Statistical baseline (empirical drift)
    drift_mean = float(np.mean(y_reg[:split_idx]))
    empirical_probs = np.array([
        np.mean(y_cls == 0),
        np.mean(y_cls == 1),
        np.mean(y_cls == 2),
    ], dtype=float)
    model_preds["statistical_baseline"] = (drift_mean, empirical_probs)
    if len(y_reg[split_idx:]) > 0:
        val_errors["statistical_baseline"] = float(np.mean(np.abs(y_reg[split_idx:] - drift_mean)))

    # 2. Ridge + Logistic Regression
    ridge = Ridge(alpha=5.0)
    ridge.fit(X_tr_s, y_reg[:split_idx])
    if len(y_reg[split_idx:]) > 0:
        val_errors["ridge_linear"] = float(np.mean(np.abs(y_reg[split_idx:] - ridge.predict(X_val_s))))
    ridge_full = Ridge(alpha=5.0).fit(X_all_s, y_reg)
    pred_reg_lin = float(ridge_full.predict(X_live_s)[0])

    unique_classes = np.unique(y_cls)
    probs_lin = empirical_probs.copy()
    if len(unique_classes) >= 2:
        logreg = LogisticRegression(max_iter=500, C=0.5)
        logreg.fit(X_all_s, y_cls)
        p_raw = logreg.predict_proba(X_live_s)[0]
        probs_lin = np.zeros(3)
        for ci, cls_id in enumerate(logreg.classes_):
            probs_lin[int(cls_id)] = p_raw[ci]
    model_preds["ridge_linear"] = (pred_reg_lin, probs_lin)

    # 3. XGBoost (if available)
    if HAS_XGB and len(train_df) >= 45:
        xr = xgb.XGBRegressor(n_estimators=60, max_depth=3, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8, random_state=42, verbosity=0)
        xr.fit(X[:split_idx], y_reg[:split_idx])
        if len(y_reg[split_idx:]) > 0:
            val_errors["xgboost"] = float(np.mean(np.abs(y_reg[split_idx:] - xr.predict(X[split_idx:]))))
        xr_full = xgb.XGBRegressor(n_estimators=60, max_depth=3, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8, random_state=42, verbosity=0)
        xr_full.fit(X, y_reg)
        pr_xgb = float(xr_full.predict(X_live)[0])
        probs_xgb = empirical_probs.copy()
        if len(unique_classes) == 3:
            xc = xgb.XGBClassifier(n_estimators=60, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=42, verbosity=0, eval_metric="mlogloss")
            xc.fit(X, y_cls)
            probs_xgb = xc.predict_proba(X_live)[0]
        model_preds["xgboost"] = (pr_xgb, probs_xgb)

    # 4. LightGBM (if available)
    if HAS_LGB and len(train_df) >= 45:
        lr = lgb.LGBMRegressor(n_estimators=60, max_depth=3, learning_rate=0.05, num_leaves=7, random_state=42, verbose=-1)
        lr.fit(X[:split_idx], y_reg[:split_idx])
        if len(y_reg[split_idx:]) > 0:
            val_errors["lightgbm"] = float(np.mean(np.abs(y_reg[split_idx:] - lr.predict(X[split_idx:]))))
        lr_full = lgb.LGBMRegressor(n_estimators=60, max_depth=3, learning_rate=0.05, num_leaves=7, random_state=42, verbose=-1)
        lr_full.fit(X, y_reg)
        pr_lgb = float(lr_full.predict(X_live)[0])
        probs_lgb = empirical_probs.copy()
        if len(unique_classes) == 3:
            lc = lgb.LGBMClassifier(n_estimators=60, max_depth=3, learning_rate=0.05, num_leaves=7, random_state=42, verbose=-1)
            lc.fit(X, y_cls)
            probs_lgb = lc.predict_proba(X_live)[0]
        model_preds["lightgbm"] = (pr_lgb, probs_lgb)

    # Select requested model or ensemble blend (inverse-MAE weighted on OOS validation)
    if model_name in model_preds and model_name != "ensemble":
        exp_ret, probs_vec = model_preds[model_name]
        used_models = [model_name]
    else:
        weights = {}
        for m in model_preds:
            err = val_errors.get(m, horizon_vol)
            weights[m] = 1.0 / max(err, 1e-4)
        w_sum = sum(weights.values())
        exp_ret = sum(model_preds[m][0] * (weights[m] / w_sum) for m in model_preds)
        probs_vec = sum(model_preds[m][1] * (weights[m] / w_sum) for m in model_preds)
        used_models = list(model_preds.keys())

    # Clamp extreme uncalibrated return spikes to ±3.5 sigma
    exp_ret = float(np.clip(exp_ret, -3.5 * horizon_vol, 3.5 * horizon_vol))
    p_bull, p_neu, p_bear = _normalize_probabilities_100(float(probs_vec[2]), float(probs_vec[1]), float(probs_vec[0]))

    # Uncertainty interval (80% ~ ±1.28σ, 95% ~ ±1.96σ around expected price)
    exp_price = last_close * (1.0 + exp_ret)
    low_80 = max(0.01, last_close * (1.0 + exp_ret - 1.28 * horizon_vol))
    high_80 = last_close * (1.0 + exp_ret + 1.28 * horizon_vol)
    low_95 = max(0.01, last_close * (1.0 + exp_ret - 1.96 * horizon_vol))
    high_95 = last_close * (1.0 + exp_ret + 1.96 * horizon_vol)

    # Evidence & risk factors grounded strictly in observed features
    rsi_val = float(latest_row["rsi_14"]) * 100.0 if pd.notna(latest_row["rsi_14"]) else None
    dist20 = float(latest_row["dist_sma20"]) * 100.0 if pd.notna(latest_row["dist_sma20"]) else None
    evidence = [
        f"Training sample: {len(train_df)} chronological feature windows ({used_models}).",
        f"Realized horizon volatility estimate (σ): ±{horizon_vol * 100:.2f}%.",
    ]
    if dist20 is not None:
        evidence.append(f"Latest close is {dist20:+.2f}% vs 20-bar moving average.")
    if rsi_val is not None:
        evidence.append(f"RSI(14) currently at {rsi_val:.1f}.")

    risks = [
        "Sudden earnings, regulatory, or geopolitical shocks cannot be inferred from price history alone.",
        "Out-of-sample model performance degrades during structural regime changes.",
        f"Data freshness status: {data_freshness}. Verify source timestamps before acting.",
    ]

    return {
        "status": "READY",
        "model_version_label": f"{model_name}:{MODEL_VERSION}",
        "feature_version": FEATURE_VERSION,
        "models_blended": used_models,
        "horizon_code": horizon_code,
        "horizon_days": horizon_bars,
        "target_date": target_date.isoformat(),
        "starting_price": round(last_close, 4),
        "expected_return_pct": round(exp_ret * 100.0, 2),
        "expected_price": round(exp_price, 4),
        "bullish_probability": p_bull,
        "neutral_probability": p_neu,
        "bearish_probability": p_bear,
        "forecast_low": round(low_80, 4),
        "forecast_high": round(high_80, 4),
        "volatility_estimate": round(horizon_vol * 100.0, 2),
        "uncertainty_interval": {
            "interval_80_pct": [round(low_80, 4), round(high_80, 4)],
            "interval_95_pct": [round(low_95, 4), round(high_95, 4)],
            "neutral_band_pct": round(neutral_band * 100.0, 3),
        },
        "validation_mae_pct": {k: round(v * 100.0, 3) for k, v in val_errors.items()},
        "conceptual_distinctions": {
            "expected_return": "Mean modeled percentage move over the horizon.",
            "bullish_probability": f"Estimated likelihood of return exceeding +{neutral_band * 100:.2f}%.",
            "uncertainty_interval": "80%/95% dispersion band derived from historical realized volatility.",
        },
        "key_evidence": evidence,
        "risk_factors": risks,
        "data_freshness": data_freshness,
        "source_snapshot": {
            "bar_count": len(df),
            "last_bar_timestamp": last_ts_str,
            "exchange": exchange_code,
        },
        "scenarios": [
            {"scenario_name": "BULLISH", "probability_pct": p_bull, "target_low": round(last_close * (1 + neutral_band), 4), "target_high": round(high_80, 4), "rationale": "Positive momentum/mean-reversion regime above neutral threshold."},
            {"scenario_name": "NEUTRAL", "probability_pct": p_neu, "target_low": round(last_close * (1 - neutral_band), 4), "target_high": round(last_close * (1 + neutral_band), 4), "rationale": "Range-bound consolidation within ±0.25σ noise band."},
            {"scenario_name": "BEARISH", "probability_pct": p_bear, "target_low": round(low_80, 4), "target_high": round(last_close * (1 - neutral_band), 4), "rationale": "Downside drift/volatility shock below neutral threshold."},
        ],
        "disclaimer": DISCLAIMER_TEXT,
    }
