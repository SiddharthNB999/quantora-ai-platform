"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, fmtTime } from "@/lib/api";

export default function PredictionsPage() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/forecasts").then(setData);
  }, []);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Prediction History</h1>
        <p className="text-sm text-[var(--text-muted)]">Every published forecast is permanently recorded with its model version, snapshot, and evaluated outcome.</p>
      </div>

      {data?.accuracy_summary && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="surface-card p-4">
            <div className="text-[var(--text-muted)]">Total Forecasts</div>
            <div className="font-mono text-2xl font-semibold mt-1">{data.accuracy_summary.total_forecasts_stored}</div>
          </div>
          <div className="surface-card p-4">
            <div className="text-[var(--text-muted)]">Evaluated Outcomes</div>
            <div className="font-mono text-2xl font-semibold mt-1">{data.accuracy_summary.evaluated_outcomes}</div>
          </div>
          <div className="surface-card p-4">
            <div className="text-[var(--text-muted)]">Range Hit Rate</div>
            <div className="font-mono text-2xl font-semibold mt-1">{data.accuracy_summary.range_hit_rate_pct ?? "—"}</div>
          </div>
          <div className="surface-card p-4">
            <div className="text-[var(--text-muted)]">Mean Brier Score</div>
            <div className="font-mono text-2xl font-semibold mt-1">{data.accuracy_summary.mean_brier_score ?? "—"}</div>
          </div>
        </div>
      )}

      <div className="surface-card overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead className="uppercase tracking-wider text-[11px] text-[var(--text-muted)] bg-[var(--bg-subtle)] border-b border-[var(--border-color)]">
            <tr>
              <th className="px-4 py-3">Symbol</th>
              <th className="px-4 py-3">Horizon</th>
              <th className="px-4 py-3 text-right">Exp Return</th>
              <th className="px-4 py-3 text-right">Bull / Neu / Bear</th>
              <th className="px-4 py-3">Model</th>
              <th className="px-4 py-3">Created</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-color)]">
            {!data?.forecasts?.length ? (
              <tr><td colSpan={6} className="px-4 py-8 text-center text-[var(--text-muted)]">No forecasts generated yet. Run a forecast from the Forecasts page.</td></tr>
            ) : (
              data.forecasts.map((f: any) => (
                <tr key={f.id}>
                  <td className="px-4 py-3 font-semibold">{f.symbol}</td>
                  <td className="px-4 py-3">{f.horizon_code} ({f.target_date})</td>
                  <td className={`px-4 py-3 text-right font-mono ${f.expected_return_pct >= 0 ? "text-emerald-500" : "text-rose-500"}`}>
                    {f.expected_return_pct >= 0 ? "+" : ""}{f.expected_return_pct}%
                  </td>
                  <td className="px-4 py-3 text-right font-mono">
                    {f.bullish_probability}% / {f.neutral_probability}% / {f.bearish_probability}%
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px]">{f.model_version_label}</td>
                  <td className="px-4 py-3 text-[var(--text-muted)]">{fmtTime(f.created_at)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
