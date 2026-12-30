"use client";

import React, { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { apiFetch, fmtTime } from "@/lib/api";

export default function FundamentalsPage() {
  const [symbol, setSymbol] = useState("AAPL");
  const [instruments, setInstruments] = useState<any[]>([]);
  const [fund, setFund] = useState<any>(null);
  const [filings, setFilings] = useState<any[]>([]);

  useEffect(() => {
    apiFetch("/api/instruments").then((r) => setInstruments(r.instruments || []));
  }, []);

  useEffect(() => {
    apiFetch(`/api/instruments/${encodeURIComponent(symbol)}/fundamentals`).then(setFund).catch(() => {});
    apiFetch(`/api/filings`).then((r) => setFilings(r.filings || [])).catch(() => {});
  }, [symbol]);

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Fundamentals &amp; Regulatory Filings</h1>
          <p className="text-sm text-[var(--text-muted)]">Verified accounting statements and SEC EDGAR / exchange filing provenance.</p>
        </div>
        <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
          {instruments.map((i) => <option key={i.id} value={i.symbol}>{i.symbol} ({i.exchange})</option>)}
        </select>
      </div>

      <div className="surface-card p-5 space-y-3">
        <h2 className="text-sm font-semibold">Computed Fundamental Ratios — {symbol}</h2>
        {fund?.status !== "READY" ? (
          <p className="text-xs text-[var(--text-muted)]">{fund?.message || "INSUFFICIENT DATA — no verified fundamental statements stored yet."}</p>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 text-xs">
            {Object.entries(fund.metrics).map(([k, v]: any) => (
              <div key={k} className="surface-subtle p-3">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">{k.replace(/_/g, " ")}</div>
                <div className="font-mono text-lg font-semibold mt-1">{v === null ? "—" : String(v)}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="surface-card p-5 space-y-3">
        <h2 className="text-sm font-semibold">Official Filings Directory ({filings.length})</h2>
        {filings.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">No filings synced yet. Set <code>SEC_USER_AGENT</code> and test <strong>SEC EDGAR</strong> in Data Centre.</p>
        ) : (
          <div className="divide-y divide-[var(--border-color)] text-xs">
            {filings.map((f, i) => (
              <a key={i} href={f.source_url} target="_blank" rel="noreferrer" className="py-2.5 flex justify-between gap-2 hover:bg-[var(--bg-subtle)]">
                <div>
                  <div className="font-medium">{f.title} · Form {f.form_type}</div>
                  <div className="text-[11px] text-[var(--text-muted)]">{f.provider} · Filed {fmtTime(f.filed_at)}</div>
                </div>
                <ExternalLink className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
              </a>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
