"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, Database, ExternalLink, RefreshCw, ShieldCheck } from "lucide-react";
import { apiFetch, fmtPrice, fmtTime, statusColorClass } from "@/lib/api";

export default function DashboardPage() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch("/api/dashboard");
      setData(res);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 rounded bg-[var(--bg-subtle)] animate-pulse" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="surface-card h-28 animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="surface-card p-6 border-rose-500/40">
        <h1 className="text-lg font-semibold mb-2 text-rose-500">Backend Unreachable</h1>
        <p className="text-sm text-[var(--text-muted)] mb-4">{error}</p>
        <button onClick={load} className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-medium">Retry</button>
      </div>
    );
  }

  const ds = data.dual_storage;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Market Intelligence Dashboard</h1>
          <p className="text-sm text-[var(--text-muted)]">
            Observed market indices, exchange sessions, and live infrastructure telemetry.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border-color)] text-xs font-medium hover:bg-[var(--bg-subtle)]"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
          <Link
            href="/data-centre"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-medium"
          >
            <Database className="w-3.5 h-3.5" /> Open Data Centre
          </Link>
        </div>
      </div>

      {/* Zero-fake-data integrity notice */}
      <div className="surface-subtle px-4 py-3 flex items-start gap-3 text-xs">
        <ShieldCheck className="w-4 h-4 text-sky-500 shrink-0 mt-0.5" />
        <p className="text-[var(--text-muted)] leading-relaxed">
          <strong className="text-[var(--text-primary)]">Data Integrity Policy:</strong>{" "}
          {data.disclosure}
        </p>
      </div>

      {/* 8 Supported Benchmark Indices */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          Benchmark Indices (India &amp; US)
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {data.indices.map((idx: any) => (
            <Link
              key={idx.symbol}
              href={`/stocks/${encodeURIComponent(idx.symbol)}`}
              className="surface-card p-4 hover:border-sky-500/50 transition-colors flex flex-col justify-between gap-3"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-medium text-sm">{idx.display_name}</div>
                  <div className="text-[11px] text-[var(--text-muted)]">
                    {idx.exchange} · {idx.currency}
                  </div>
                </div>
                <span className={`status-badge whitespace-nowrap shrink-0 ${statusColorClass(idx.market_status)}`}>
                  {idx.market_status.replace(/_/g, " ")}
                </span>
              </div>
              <div>
                {idx.has_data ? (
                  <div className="font-mono text-xl font-semibold tabular-nums">
                    {fmtPrice(idx.price, idx.currency)}
                  </div>
                ) : (
                  <div className="text-xs font-medium text-amber-500 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0" /> INSUFFICIENT DATA
                  </div>
                )}
              </div>
              <div className="flex flex-col gap-0.5 text-[10px] text-[var(--text-muted)] border-t border-[var(--border-color)] pt-2">
                <span className="truncate">{idx.provider || "No feed connected"}</span>
                <span className="opacity-80">{idx.delay_label}</span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      {/* Exchange Sessions + Dual Dataset Monitor + Provider Health */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Exchange Sessions */}
        <div className="surface-card p-4 space-y-3">
          <h2 className="text-sm font-semibold">Exchange Sessions (DST-Aware)</h2>
          <div className="space-y-2.5">
            {data.exchanges.map((ex: any) => (
              <div key={ex.exchange} className="flex items-center justify-between text-xs pb-2 border-b border-[var(--border-color)] last:border-0 last:pb-0">
                <div>
                  <div className="font-medium">{ex.exchange} <span className="text-[var(--text-muted)] font-normal">({ex.timezone})</span></div>
                  <div className="text-[11px] text-[var(--text-muted)] font-mono">
                    {ex.regular_hours} {ex.dst_active ? "· DST Active" : ""}
                  </div>
                </div>
                <span className={`status-badge ${statusColorClass(ex.session_status)}`}>
                  {ex.session_status.replace(/_/g, " ")}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Dual Dataset Architecture Monitor */}
        <div className="surface-card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Dual Dataset Storage</h2>
            <Link href="/data-centre" className="text-[11px] text-[var(--accent)] hover:underline">Manage</Link>
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            <div className="surface-subtle p-3">
              <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Dataset A · Rolling 5m</div>
              <div className="font-mono text-xl font-semibold mt-1 tabular-nums">{ds.dataset_a_rolling_live.live_ticks}</div>
              <div className="text-[11px] text-[var(--text-muted)]">{ds.dataset_a_rolling_live.unarchived_ticks} pending archive</div>
            </div>
            <div className="surface-subtle p-3">
              <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Dataset B · Archive</div>
              <div className="font-mono text-xl font-semibold mt-1 tabular-nums">{ds.dataset_b_permanent_archive.historical_5m_bars}</div>
              <div className="text-[11px] text-[var(--text-muted)]">{ds.dataset_b_permanent_archive.raw_archive_ticks} raw ticks saved</div>
            </div>
          </div>
          <div className="text-[11px] text-[var(--text-muted)] flex justify-between pt-1">
            <span>Forecasts stored: <strong className="text-[var(--text-primary)]">{data.forecast_count}</strong></span>
            <span>Backtests run: <strong className="text-[var(--text-primary)]">{data.backtest_count}</strong></span>
          </div>
        </div>

        {/* Provider Health Summary */}
        <div className="surface-card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">22 Data Providers</h2>
            <Link href="/data-centre" className="inline-flex items-center gap-1 text-[11px] text-[var(--accent)] hover:underline">
              Test All <ArrowRight className="w-3 h-3" />
            </Link>
          </div>
          <div className="space-y-2">
            {Object.entries(data.provider_status_counts).map(([st, cnt]: any) => (
              <div key={st} className="flex items-center justify-between text-xs">
                <span className={`status-badge ${statusColorClass(st)}`}>{st}</span>
                <span className="font-mono font-semibold tabular-nums">{cnt}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Macro & News Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="surface-card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Latest Observed Macroeconomic Data</h2>
            <Link href="/economics" className="text-[11px] text-[var(--accent)] hover:underline">View All</Link>
          </div>
          {data.recent_macro.length === 0 ? (
            <div className="text-xs text-[var(--text-muted)] py-6 text-center">
              No economic series retrieved yet. Test <strong>World Bank</strong> or <strong>IMF</strong> (no API key needed) in Data Centre.
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-color)]">
              {data.recent_macro.map((m: any, i: number) => (
                <div key={i} className="py-2.5 flex items-center justify-between gap-3 text-xs">
                  <div className="min-w-0">
                    <div className="font-medium truncate">{m.title}</div>
                    <div className="text-[11px] text-[var(--text-muted)]">{m.provider} · {m.observation_date}</div>
                  </div>
                  <div className="font-mono font-semibold shrink-0 tabular-nums">
                    {m.value !== null ? `${Number(m.value).toFixed(2)}${m.unit || ""}` : "—"}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="surface-card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Global Intelligence Headlines</h2>
            <Link href="/intelligence" className="text-[11px] text-[var(--accent)] hover:underline">View All</Link>
          </div>
          {data.recent_news.length === 0 ? (
            <div className="text-xs text-[var(--text-muted)] py-6 text-center">
              No news articles ingested yet. Test <strong>GDELT Project 2.0</strong> (no API key needed) in Data Centre.
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-color)]">
              {data.recent_news.map((n: any) => (
                <a
                  key={n.id}
                  href={n.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="py-2.5 flex items-start justify-between gap-3 text-xs hover:bg-[var(--bg-subtle)] -mx-2 px-2 rounded"
                >
                  <div className="min-w-0">
                    <div className="font-medium line-clamp-2">{n.title}</div>
                    <div className="text-[11px] text-[var(--text-muted)] mt-0.5">
                      {n.category} · {n.source_name || n.provider} · {fmtTime(n.published_at)}
                    </div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 shrink-0 text-[var(--text-muted)] mt-0.5" />
                </a>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
