"use client";

import React, { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { apiFetch } from "@/lib/api";

export default function EconomicsPage() {
  const [country, setCountry] = useState("");
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch(`/api/economics${country ? `?country=${country}` : ""}`).then(setData);
  }, [country]);

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Economic Calendar &amp; Macro Indicators</h1>
          <p className="text-sm text-[var(--text-muted)]">Official macroeconomic series from World Bank, IMF, FRED, RBI, MoSPI, BEA &amp; BLS.</p>
        </div>
        <select value={country} onChange={(e) => setCountry(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-xs">
          <option value="">All Countries</option>
          <option value="IND">India (IND)</option>
          <option value="USA">United States (USA)</option>
          <option value="US">United States (US)</option>
        </select>
      </div>

      {data?.disclosure && (
        <div className="surface-subtle p-3 text-xs text-[var(--text-muted)]">{data.disclosure}</div>
      )}

      {!data?.series?.length ? (
        <div className="surface-card p-8 text-center text-xs text-[var(--text-muted)]">
          INSUFFICIENT DATA — Open <strong>Data Centre</strong> and click <em>Test Connection</em> on <strong>World Bank Open Data</strong> or <strong>IMF DataMapper</strong> (no API key required).
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {data.series.map((s: any, i: number) => (
            <div key={i} className="surface-card p-4 space-y-2">
              <div className="flex justify-between items-start gap-2">
                <div>
                  <div className="font-semibold text-sm">{s.title}</div>
                  <div className="text-[11px] text-[var(--text-muted)]">{s.provider} · {s.country} · {s.frequency}</div>
                </div>
                {s.source_url && (
                  <a href={s.source_url} target="_blank" rel="noreferrer" className="text-[var(--text-muted)] hover:text-[var(--accent)]">
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
              </div>
              <div className="font-mono text-2xl font-semibold tabular-nums">
                {s.value !== null ? `${Number(s.value).toFixed(2)}${s.unit || ""}` : "—"}
              </div>
              <div className="text-[11px] text-[var(--text-muted)]">Observation date: {s.observation_date}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
