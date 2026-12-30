"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, TrendingUp } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAppPrefs } from "@/components/AppShell";

export default function ForecastsPage() {
  const { explanationMode } = useAppPrefs();
  const [symbol, setSymbol] = useState("AAPL");
  const [horizon, setHorizon] = useState("1TD");
  const [modelName, setModelName] = useState("ensemble");
  const [customDays, setCustomDays] = useState(10);
  const [instruments, setInstruments] = useState<any[]>([]);
  const [result, setResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    apiFetch("/api/instruments").then((r) => setInstruments(r.instruments || []));
  }, []);

  const runForecast = async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/api/forecasts/generate", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          horizon_code: horizon,
          model_name: modelName,
          custom_days: horizon === "CUSTOM" ? customDays : undefined,
        }),
      });
      setResult(res);
    } catch (e: any) {
      setResult({ status: "ERROR", message: e.message });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Probabilistic Forecasts</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Python ML/statistical forecasting (Ridge/LogReg, XGBoost, LightGBM, Ensemble). Gemini never generates forecast numbers.
        </p>
      </div>

      <div className="surface-card p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Instrument</label>
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-full pl-3 pr-8 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
            {instruments.map((i) => <option key={i.id} value={i.symbol}>{i.symbol} ({i.exchange})</option>)}
          </select>
        </div>
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Horizon</label>
          <select value={horizon} onChange={(e) => setHorizon(e.target.value)} className="w-full pl-3 pr-8 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
            <option value="1TD">Next trading day (1TD)</option>
            <option value="3TD">Next 3 trading days (3TD)</option>
            <option value="7CD">Next 7 calendar days (7CD)</option>
            <option value="7TD">Next 7 trading days (7TD)</option>
            <option value="30D">30 days (30D)</option>
            <option value="90D">90 days (90D)</option>
            <option value="CUSTOM">Custom days</option>
          </select>
        </div>
        {horizon === "CUSTOM" && (
          <div>
            <label className="block text-[11px] text-[var(--text-muted)] mb-1">Custom Days</label>
            <input type="number" min={1} max={120} value={customDays} onChange={(e) => setCustomDays(Number(e.target.value))} className="w-full pl-3 pr-8 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
          </div>
        )}
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Model</label>
          <select value={modelName} onChange={(e) => setModelName(e.target.value)} className="w-full pl-3 pr-8 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
            <option value="ensemble">Calibrated Ensemble</option>
            <option value="xgboost">XGBoost</option>
            <option value="lightgbm">LightGBM</option>
            <option value="ridge_linear">Ridge / Logistic</option>
            <option value="statistical_baseline">Statistical Baseline</option>
          </select>
        </div>
        <button onClick={runForecast} disabled={loading} className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-sm font-medium disabled:opacity-50">
          <TrendingUp className="w-4 h-4" /> {loading ? "Computing..." : "Run Forecast"}
        </button>
      </div>

      {result && result.status !== "READY" && (
        <div className="surface-card p-5 border-amber-500/40 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-500 shrink-0 mt-0.5" />
          <div className="space-y-1 text-sm">
            <div className="font-semibold">{result.status}</div>
            <p className="text-xs text-[var(--text-muted)]">{result.message}</p>
          </div>
        </div>
      )}

      {result && result.status === "READY" && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="surface-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">Expected Return</div>
              <div className={`font-mono text-2xl font-semibold mt-1 tabular-nums ${result.expected_return_pct >= 0 ? "text-emerald-500" : "text-rose-500"}`}>
                {result.expected_return_pct >= 0 ? "+" : ""}{result.expected_return_pct}%
              </div>
              <div className="text-[11px] text-[var(--text-muted)] mt-1">Target: {result.target_date}</div>
            </div>
            <div className="surface-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">Starting Price</div>
              <div className="font-mono text-2xl font-semibold mt-1 tabular-nums">{result.starting_price}</div>
              <div className="text-[11px] text-[var(--text-muted)] mt-1">Freshness: {result.data_freshness}</div>
            </div>
            <div className="surface-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">80% Forecast Range</div>
              <div className="font-mono text-lg font-semibold mt-1 tabular-nums">{result.forecast_low} – {result.forecast_high}</div>
              <div className="text-[11px] text-[var(--text-muted)] mt-1">σ Volatility: ±{result.volatility_estimate}%</div>
            </div>
            <div className="surface-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">Model Version</div>
              <div className="font-mono text-xs font-medium mt-2 break-all">{result.model_version_label}</div>
              <div className="text-[11px] text-[var(--text-muted)] mt-1">Saved to Prediction History</div>
            </div>
          </div>

          {/* Probability Distribution Bar (sums strictly to 100%) */}
          <div className="surface-card p-5 space-y-3">
            <div className="flex justify-between text-xs font-semibold">
              <span className="text-emerald-500">Bullish {result.bullish_probability}%</span>
              <span className="text-slate-400">Neutral {result.neutral_probability}%</span>
              <span className="text-rose-500">Bearish {result.bearish_probability}%</span>
            </div>
            <div className="h-4 w-full rounded-full overflow-hidden flex bg-[var(--bg-subtle)]">
              <div style={{ width: `${result.bullish_probability}%` }} className="bg-emerald-500" />
              <div style={{ width: `${result.neutral_probability}%` }} className="bg-slate-400" />
              <div style={{ width: `${result.bearish_probability}%` }} className="bg-rose-500" />
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              {explanationMode === "SIMPLE"
                ? "These three probabilities always total 100%. They estimate the chance of ending higher, roughly flat, or lower based strictly on historical patterns—not a guarantee."
                : `Neutral threshold band: ±${result.uncertainty_interval?.neutral_band_pct}%. Models blended: ${(result.models_blended || []).join(", ")}. Validation MAE (%): ${JSON.stringify(result.validation_mae_pct)}.`}
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="surface-card p-4 space-y-2">
              <h3 className="text-sm font-semibold">Key Evidence</h3>
              <ul className="list-disc pl-5 text-xs text-[var(--text-muted)] space-y-1">
                {result.key_evidence.map((e: string, i: number) => <li key={i}>{e}</li>)}
              </ul>
            </div>
            <div className="surface-card p-4 space-y-2">
              <h3 className="text-sm font-semibold">Risk Factors &amp; Disclaimer</h3>
              <ul className="list-disc pl-5 text-xs text-[var(--text-muted)] space-y-1">
                {result.risk_factors.map((e: string, i: number) => <li key={i}>{e}</li>)}
              </ul>
              <p className="text-[11px] text-amber-500 pt-1">{result.disclaimer}</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
