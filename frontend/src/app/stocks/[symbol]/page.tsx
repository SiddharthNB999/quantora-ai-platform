"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { AlertTriangle, ExternalLink, TrendingUp } from "lucide-react";
import { apiFetch, fmtTime, statusColorClass } from "@/lib/api";
import { PriceChart } from "@/components/PriceChart";

export default function StockDetailPage() {
  const params = useParams();
  const symbol = decodeURIComponent(String(params.symbol || ""));
  const [timeframe, setTimeframe] = useState<"1d" | "5m">("1d");
  const [barsRes, setBarsRes] = useState<any>(null);
  const [techRes, setTechRes] = useState<any>(null);
  const [fundRes, setFundRes] = useState<any>(null);
  const [filingsRes, setFilingsRes] = useState<any>(null);

  useEffect(() => {
    if (!symbol) return;
    apiFetch(`/api/instruments/${encodeURIComponent(symbol)}/prices?timeframe=${timeframe}`).then(setBarsRes).catch(() => {});
    apiFetch(`/api/instruments/${encodeURIComponent(symbol)}/technicals?timeframe=${timeframe}`).then(setTechRes).catch(() => {});
    apiFetch(`/api/instruments/${encodeURIComponent(symbol)}/fundamentals`).then(setFundRes).catch(() => {});
    apiFetch(`/api/instruments/${encodeURIComponent(symbol)}/filings`).then(setFilingsRes).catch(() => {});
  }, [symbol, timeframe]);

  const indicators = techRes?.indicators || {};

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <div className="text-xs text-[var(--text-muted)] mb-1">
            <Link href="/markets" className="hover:underline">Markets</Link> / {symbol}
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">{symbol}</h1>
          {barsRes?.provider && (
            <div className="text-xs text-[var(--text-muted)] mt-0.5">
              Source: <strong className="text-[var(--text-primary)]">{barsRes.provider}</strong> · Observed bars: {barsRes.bar_count}
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg border border-[var(--border-color)] overflow-hidden">
            {(["1d", "5m"] as const).map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`px-3 py-1.5 text-xs font-medium ${timeframe === tf ? "bg-sky-600 text-white" : "hover:bg-[var(--bg-subtle)]"}`}
              >
                {tf.toUpperCase()}
              </button>
            ))}
          </div>
          <Link href={`/forecasts?symbol=${encodeURIComponent(symbol)}`} className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-sky-600 text-white text-xs font-medium">
            <TrendingUp className="w-3.5 h-3.5" /> Forecast
          </Link>
        </div>
      </div>

      {/* Price Chart */}
      <div className="surface-card p-4">
        {barsRes?.bars && barsRes.bars.length > 0 ? (
          <PriceChart bars={barsRes.bars} overlaySeries={techRes?.series} height={380} />
        ) : (
          <div className="h-64 flex flex-col items-center justify-center text-center gap-2">
            <AlertTriangle className="w-7 h-7 text-amber-500" />
            <div className="font-semibold text-sm">INSUFFICIENT DATA</div>
            <p className="text-xs text-[var(--text-muted)] max-w-md">
              No verified {timeframe.toUpperCase()} OHLCV bars exist for {symbol}. Import a CSV/Parquet dataset or connect an authorized provider in Data Centre.
            </p>
            <Link href="/data-centre" className="mt-2 px-3.5 py-2 rounded-lg bg-sky-600 text-white text-xs font-medium">Go to Data Centre</Link>
          </div>
        )}
      </div>

      {/* Technical Indicators */}
      <div className="surface-card p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Technical Indicators <span className="status-badge bg-sky-500/15 text-sky-500 ml-2">CALCULATED</span></h2>
          {techRes?.status && <span className={`status-badge ${statusColorClass(techRes.status)}`}>{techRes.status}</span>}
        </div>
        {techRes?.status !== "READY" ? (
          <p className="text-xs text-[var(--text-muted)]">{techRes?.message || "Awaiting sufficient historical bars."}</p>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5 text-xs">
            {Object.entries(indicators).map(([k, v]: any) => (
              <div key={k} className="surface-subtle p-2.5">
                <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] truncate">{k.replace(/_/g, " ")}</div>
                <div className="font-mono font-semibold mt-1 tabular-nums">{v === null || v === undefined ? "—" : String(v)}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Fundamentals + Filings */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="surface-card p-4 space-y-3">
          <h2 className="text-sm font-semibold">Fundamentals</h2>
          {fundRes?.status !== "READY" ? (
            <p className="text-xs text-[var(--text-muted)]">{fundRes?.message || "INSUFFICIENT DATA — no verified financial statements stored."}</p>
          ) : (
            <div className="grid grid-cols-2 gap-2 text-xs">
              {Object.entries(fundRes.metrics).map(([k, v]: any) => (
                <div key={k} className="flex justify-between py-1.5 border-b border-[var(--border-color)]">
                  <span className="text-[var(--text-muted)]">{k.replace(/_/g, " ")}</span>
                  <span className="font-mono">{v === null ? "—" : String(v)}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="surface-card p-4 space-y-3">
          <h2 className="text-sm font-semibold">Official Filings &amp; Disclosures</h2>
          {!filingsRes?.filings?.length ? (
            <p className="text-xs text-[var(--text-muted)]">No regulatory filings retrieved yet. Configure SEC_USER_AGENT for US filings.</p>
          ) : (
            <div className="divide-y divide-[var(--border-color)]">
              {filingsRes.filings.map((f: any, idx: number) => (
                <a key={idx} href={f.source_url} target="_blank" rel="noreferrer" className="py-2 flex items-center justify-between text-xs hover:bg-[var(--bg-subtle)]">
                  <div>
                    <div className="font-medium">{f.title} ({f.form_type})</div>
                    <div className="text-[11px] text-[var(--text-muted)]">{f.provider} · {fmtTime(f.filed_at)}</div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-[var(--text-muted)]" />
                </a>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
