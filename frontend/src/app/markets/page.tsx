"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { apiFetch, fmtPrice, fmtTime } from "@/lib/api";

export default function MarketsPage() {
  const [query, setQuery] = useState("");
  const [exchange, setExchange] = useState("");
  const [assetType, setAssetType] = useState("");
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (exchange) params.set("exchange", exchange);
    if (assetType) params.set("asset_type", assetType);
    const res = await apiFetch(`/api/instruments?${params.toString()}`);
    setItems(res.instruments || []);
    setLoading(false);
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [exchange, assetType]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Market Explorer</h1>
        <p className="text-sm text-[var(--text-muted)]">Browse registered NSE, BSE, NASDAQ, and NYSE instruments with real observation counts.</p>
      </div>

      <div className="surface-card p-3 flex flex-col sm:flex-row gap-2.5">
        <div className="relative flex-1">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            placeholder="Search symbol or company (e.g. RELIANCE, AAPL, NIFTY)..."
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm focus:outline-none focus:border-sky-500"
          />
        </div>
        <select value={exchange} onChange={(e) => setExchange(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
          <option value="">All Exchanges</option>
          <option value="NSE">NSE</option>
          <option value="BSE">BSE</option>
          <option value="NASDAQ">NASDAQ</option>
          <option value="NYSE">NYSE</option>
        </select>
        <select value={assetType} onChange={(e) => setAssetType(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm">
          <option value="">All Types</option>
          <option value="EQUITY">Equity</option>
          <option value="INDEX">Index</option>
          <option value="ETF">ETF</option>
        </select>
        <button onClick={load} className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-medium">Search</button>
      </div>

      <div className="surface-card overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="text-[11px] uppercase tracking-wider text-[var(--text-muted)] border-b border-[var(--border-color)] bg-[var(--bg-subtle)]">
            <tr>
              <th className="px-4 py-3">Symbol</th>
              <th className="px-4 py-3">Exchange</th>
              <th className="px-4 py-3">Type</th>
              <th className="px-4 py-3 text-right">Latest Observed Price</th>
              <th className="px-4 py-3 text-right">Daily Bars</th>
              <th className="px-4 py-3">Source / Delay</th>
              <th className="px-4 py-3">Updated</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-color)]">
            {loading ? (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-[var(--text-muted)]">Loading instruments...</td></tr>
            ) : items.length === 0 ? (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-[var(--text-muted)]">No instruments matched your filter.</td></tr>
            ) : (
              items.map((it) => (
                <tr key={it.id} className="hover:bg-[var(--bg-subtle)]">
                  <td className="px-4 py-3">
                    <Link href={`/stocks/${encodeURIComponent(it.symbol)}`} className="font-semibold text-[var(--accent)] hover:underline">
                      {it.symbol}
                    </Link>
                    <div className="text-[11px] text-[var(--text-muted)]">{it.display_name}</div>
                  </td>
                  <td className="px-4 py-3">{it.exchange}</td>
                  <td className="px-4 py-3 text-xs">{it.asset_type}</td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums">
                    {it.latest_price ? fmtPrice(it.latest_price, it.currency) : <span className="text-xs text-amber-500">NO DATA</span>}
                  </td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums">{it.historical_daily_bars}</td>
                  <td className="px-4 py-3 text-xs text-[var(--text-muted)]">{it.provider ? `${it.provider} (${it.delay_label})` : "—"}</td>
                  <td className="px-4 py-3 text-xs text-[var(--text-muted)]">{it.observed_at ? fmtTime(it.observed_at) : "—"}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
