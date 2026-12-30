"use client";

import React, { useEffect, useState } from "react";
import { FlaskConical } from "lucide-react";
import { apiFetch } from "@/lib/api";

export default function BacktestingPage() {
  const [symbol, setSymbol] = useState("AAPL");
  const [horizonDays, setHorizonDays] = useState(1);
  const [costBps, setCostBps] = useState(10);
  const [slipBps, setSlipBps] = useState(5);
  const [instruments, setInstruments] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);
  const [latest, setLatest] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const loadHistory = () => apiFetch("/api/backtests").then((r) => setHistory(r.backtests || []));

  useEffect(() => {
    apiFetch("/api/instruments").then((r) => setInstruments(r.instruments || []));
    loadHistory();
  }, []);

  const runBt = async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/api/backtests/run", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          horizon_days: horizonDays,
          transaction_cost_bps: costBps,
          slippage_bps: slipBps,
        }),
      });
      setLatest(res);
      loadHistory();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Backtesting Lab</h1>
        <p className="text-sm text-[var(--text-muted)]">Strict walk-forward evaluation with target-date embargo (zero look-ahead leakage), transaction costs, and slippage.</p>
      </div>

      <div className="surface-card p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Symbol</label>
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
            {instruments.map((i) => <option key={i.id} value={i.symbol}>{i.symbol} ({i.exchange})</option>)}
          </select>
        </div>
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Horizon (days)</label>
          <input type="number" min={1} max={30} value={horizonDays} onChange={(e) => setHorizonDays(Number(e.target.value))} className="w-full px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
        </div>
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Tx Cost (bps)</label>
          <input type="number" min={0} max={200} value={costBps} onChange={(e) => setCostBps(Number(e.target.value))} className="w-full px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
        </div>
        <div>
          <label className="block text-[11px] text-[var(--text-muted)] mb-1">Slippage (bps)</label>
          <input type="number" min={0} max={200} value={slipBps} onChange={(e) => setSlipBps(Number(e.target.value))} className="w-full px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
        </div>
        <button onClick={runBt} disabled={loading} className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-medium disabled:opacity-50">
          <FlaskConical className="w-4 h-4" /> {loading ? "Running..." : "Run Walk-Forward"}
        </button>
      </div>

      {latest && (
        <div className="surface-card p-5 space-y-3">
          <div className="text-sm font-semibold">Latest Run: {latest.symbol} — {latest.status}</div>
          {latest.status !== "COMPLETED" ? (
            <p className="text-xs text-amber-500">{latest.message}</p>
          ) : (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                {Object.entries(latest.metrics).map(([k, v]: any) => (
                  <div key={k} className="surface-subtle p-3">
                    <div className="text-[10px] uppercase text-[var(--text-muted)]">{k.replace(/_/g, " ")}</div>
                    <div className="font-mono text-lg font-semibold mt-1">{String(v)}</div>
                  </div>
                ))}
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">{latest.notes}</p>
            </>
          )}
        </div>
      )}

      <div className="surface-card p-4 space-y-2">
        <h2 className="text-sm font-semibold">Saved Backtest Runs</h2>
        {history.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">No completed backtests stored yet. Import at least 60 historical bars first.</p>
        ) : (
          <div className="divide-y divide-[var(--border-color)] text-xs">
            {history.map((h) => (
              <div key={h.id} className="py-2.5 flex flex-wrap justify-between gap-2">
                <div><strong>{h.symbol}</strong> · {h.model_name} · {h.start_date} → {h.end_date}</div>
                <div className="font-mono">
                  Acc: {h.metrics.directional_accuracy_pct}% · Brier: {h.metrics.brier_score} · Sharpe: {h.metrics.sharpe_ratio}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
