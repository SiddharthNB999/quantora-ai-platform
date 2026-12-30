"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";

export default function StocksIndexPage() {
  const [instruments, setInstruments] = useState<any[]>([]);

  useEffect(() => {
    apiFetch("/api/instruments").then((r) => setInstruments(r.instruments || []));
  }, []);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Stock Analysis</h1>
        <p className="text-sm text-[var(--text-muted)]">Select an instrument to inspect TradingView OHLCV charts, technical indicators, fundamentals, and provenance.</p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {instruments.map((inst) => (
          <Link
            key={inst.id}
            href={`/stocks/${encodeURIComponent(inst.symbol)}`}
            className="surface-card p-4 hover:border-sky-500/50 transition-colors"
          >
            <div className="flex items-center justify-between">
              <span className="font-semibold text-sm">{inst.symbol}</span>
              <span className="text-[11px] text-[var(--text-muted)]">{inst.exchange}</span>
            </div>
            <div className="text-xs text-[var(--text-muted)] mt-1 truncate">{inst.display_name}</div>
            <div className="text-[11px] mt-3 font-mono text-[var(--accent)]">
              {inst.historical_daily_bars} daily bars archived
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
