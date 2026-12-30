"use client";

import React, { useEffect, useState } from "react";
import { Archive, CheckCircle2, ExternalLink, Play, RefreshCw, Upload, XCircle } from "lucide-react";
import { apiFetch, fmtTime, statusColorClass } from "@/lib/api";

export default function DataCentrePage() {
  const [providers, setProviders] = useState<any[]>([]);
  const [storage, setStorage] = useState<any>(null);
  const [usage, setUsage] = useState<any>(null);
  const [qualityLogs, setQualityLogs] = useState<any[]>([]);
  const [imports, setImports] = useState<any[]>([]);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testBanner, setTestBanner] = useState<{ ok: boolean; text: string } | null>(null);
  const [activeTab, setActiveTab] = useState<"providers" | "importer" | "storage" | "quality">("providers");

  // Historical Importer state
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const [impSymbol, setImpSymbol] = useState("AAPL");
  const [impExchange, setImpExchange] = useState("NASDAQ");
  const [impSource, setImpSource] = useState("KAGGLE");
  const [impInterval, setImpInterval] = useState("1d");
  const [impResult, setImpResult] = useState<any>(null);
  const [impLoading, setImpLoading] = useState(false);

  const loadAll = async () => {
    const [p, s, u, q, im] = await Promise.all([
      apiFetch("/api/providers"),
      apiFetch("/api/storage/status"),
      apiFetch("/api/usage/summary"),
      apiFetch("/api/quality/logs"),
      apiFetch("/api/import/history"),
    ]);
    setProviders(p.providers || []);
    setStorage(s);
    setUsage(u);
    setQualityLogs(q.logs || []);
    setImports(im.imports || []);
  };

  useEffect(() => {
    loadAll();
  }, []);

  const runTest = async (providerId: string) => {
    setTestingId(providerId);
    setTestBanner(null);
    try {
      const res = await apiFetch(`/api/providers/${providerId}/test`, { method: "POST" });
      setTestBanner({ ok: res.ok, text: `[${providerId}] ${res.status}: ${res.message}` });
      await loadAll();
    } catch (e: any) {
      setTestBanner({ ok: false, text: e.message });
    } finally {
      setTestingId(null);
    }
  };

  const toggleEnabled = async (providerId: string, nextVal: boolean) => {
    await apiFetch(`/api/providers/${providerId}/config`, {
      method: "PATCH",
      body: JSON.stringify({ is_enabled: nextVal }),
    });
    await loadAll();
  };

  const triggerArchive = async () => {
    const res = await apiFetch("/api/storage/archive", { method: "POST" });
    setTestBanner({
      ok: true,
      text: `Archival sweep complete — archived ${res.raw_ticks_archived} raw ticks, ${res.bars_5m_archived} 5m bars, pruned ${res.live_ticks_pruned} verified expired live ticks.`,
    });
    await loadAll();
  };

  const handlePreview = async () => {
    if (!file) return;
    setImpLoading(true);
    setImpResult(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/import/preview", { method: "POST", body: fd });
      setPreview(res);
    } catch (e: any) {
      setTestBanner({ ok: false, text: e.message });
    } finally {
      setImpLoading(false);
    }
  };

  const handleImport = async () => {
    if (!file) return;
    setImpLoading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("symbol", impSymbol);
      fd.append("exchange_code", impExchange);
      fd.append("source_name", impSource);
      fd.append("interval", impInterval);
      const res = await apiFetch("/api/import/execute", { method: "POST", body: fd });
      setImpResult(res);
      await loadAll();
    } catch (e: any) {
      setTestBanner({ ok: false, text: e.message });
    } finally {
      setImpLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Data Centre</h1>
          <p className="text-sm text-[var(--text-muted)]">Manage all 22 independent connectors, quota consumption, historical imports, and Dual Dataset archival.</p>
        </div>
        <button onClick={loadAll} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border-color)] text-xs font-medium hover:bg-[var(--bg-subtle)]">
          <RefreshCw className="w-3.5 h-3.5" /> Refresh Status
        </button>
      </div>

      {testBanner && (
        <div className={`surface-card p-3.5 text-xs flex items-start gap-2.5 ${testBanner.ok ? "border-emerald-500/40" : "border-amber-500/40"}`}>
          {testBanner.ok ? <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" /> : <XCircle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />}
          <span>{testBanner.text}</span>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-2 overflow-x-auto pb-1 border-b border-[var(--border-color)]">
        {[
          ["providers", `Providers (${providers.length})`],
          ["importer", "Historical Importer"],
          ["storage", "Dual Dataset (5m / Archive)"],
          ["quality", `Quality & Usage (${qualityLogs.length})`],
        ].map(([id, label]) => (
          <button
            key={id}
            onClick={() => setActiveTab(id as any)}
            className={`px-3.5 py-2 text-xs font-medium rounded-t-lg whitespace-nowrap border-b-2 transition-colors ${
              activeTab === id ? "border-sky-500 text-[var(--accent)]" : "border-transparent text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab === "providers" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {providers.map((p) => (
            <div key={p.provider_id} className="surface-card p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-semibold text-sm flex items-center gap-2">
                    {p.display_name}
                    <a href={p.official_docs_url} target="_blank" rel="noreferrer" className="text-[var(--text-muted)] hover:text-[var(--accent)]" aria-label="Docs">
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  </div>
                  <div className="text-[11px] text-[var(--text-muted)] mt-0.5">
                    {p.category} · Coverage: {p.market_coverage.join(", ")} · Priority #{p.priority}
                  </div>
                </div>
                <span className={`status-badge shrink-0 ${statusColorClass(p.connection_status)}`}>{p.connection_status}</span>
              </div>

              <div className="text-[11px] text-[var(--text-muted)] leading-relaxed">{p.licensing_notes}</div>

              <div className="grid grid-cols-2 gap-2 text-[11px] surface-subtle p-2.5">
                <div>License: <strong className="text-[var(--text-primary)]">{p.licensing_class}</strong></div>
                <div>Credits (24h): <strong className="font-mono text-[var(--text-primary)]">{p.credits_used_today}</strong></div>
                <div>Last Success: <strong className="text-[var(--text-primary)]">{fmtTime(p.last_success_at)}</strong></div>
                <div>Auth: <strong className="text-[var(--text-primary)]">{p.auth_status}</strong></div>
              </div>

              {p.last_error && (
                <div className="text-[11px] text-rose-500 bg-rose-500/10 rounded px-2.5 py-1.5">{p.last_error}</div>
              )}

              <div className="flex items-center gap-2 pt-1">
                <button
                  onClick={() => runTest(p.provider_id)}
                  disabled={testingId === p.provider_id}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-xs font-medium"
                >
                  <Play className="w-3 h-3" /> {testingId === p.provider_id ? "Testing..." : "Test Connection"}
                </button>
                <button
                  onClick={() => toggleEnabled(p.provider_id, !p.is_enabled)}
                  className="px-3 py-1.5 rounded-lg border border-[var(--border-color)] text-xs hover:bg-[var(--bg-subtle)]"
                >
                  {p.is_enabled ? "Disable" : "Enable"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {activeTab === "importer" && (
        <div className="space-y-4">
          <div className="surface-card p-5 space-y-4">
            <h2 className="text-sm font-semibold flex items-center gap-2"><Upload className="w-4 h-4 text-sky-500" /> Universal Historical Dataset Importer (CSV / JSON / Parquet)</h2>
            <p className="text-xs text-[var(--text-muted)]">
              Upload legitimate Kaggle or exchange EOD datasets. Imported rows are tagged <code className="font-mono">HISTORICAL_IMPORT</code> and are never labeled live data.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              <input type="file" accept=".csv,.json,.parquet,.pq" onChange={(e) => setFile(e.target.files?.[0] || null)} className="text-xs sm:col-span-2 lg:col-span-1" />
              <input value={impSymbol} onChange={(e) => setImpSymbol(e.target.value)} placeholder="Symbol (e.g. AAPL)" className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-xs" />
              <select value={impExchange} onChange={(e) => setImpExchange(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-xs">
                <option value="NASDAQ">NASDAQ</option>
                <option value="NYSE">NYSE</option>
                <option value="NSE">NSE</option>
                <option value="BSE">BSE</option>
              </select>
              <input value={impSource} onChange={(e) => setImpSource(e.target.value)} placeholder="Source (e.g. KAGGLE)" className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-xs" />
              <select value={impInterval} onChange={(e) => setImpInterval(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-xs">
                <option value="1d">Daily (1d)</option>
                <option value="1h">1 Hour (1h)</option>
                <option value="15m">15 Min (15m)</option>
                <option value="5m">5 Min (5m)</option>
                <option value="1m">1 Min (1m)</option>
              </select>
            </div>
            <div className="flex gap-2">
              <button onClick={handlePreview} disabled={!file || impLoading} className="px-3.5 py-2 rounded-lg border border-[var(--border-color)] text-xs font-medium disabled:opacity-50">
                Preview File
              </button>
              <button onClick={handleImport} disabled={!file || impLoading} className="px-4 py-2 rounded-lg bg-sky-600 text-white text-xs font-medium disabled:opacity-50">
                {impLoading ? "Processing..." : "Validate & Import"}
              </button>
            </div>

            {preview && (
              <div className="surface-subtle p-3 space-y-2 overflow-x-auto">
                <div className="text-xs font-medium">Preview: {preview.filename} ({preview.total_rows} rows · {preview.format.toUpperCase()})</div>
                <table className="w-full text-[11px] font-mono">
                  <thead>
                    <tr className="border-b border-[var(--border-color)]">
                      {preview.columns.map((c: string) => <th key={c} className="px-2 py-1 text-left">{c}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.preview_rows.slice(0, 5).map((r: any, i: number) => (
                      <tr key={i} className="border-b border-[var(--border-color)]/50">
                        {preview.columns.map((c: string) => <td key={c} className="px-2 py-1">{String(r[c] ?? "")}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {impResult && (
              <div className="surface-subtle p-3 text-xs border-emerald-500/40 space-y-1">
                <div className="font-semibold text-emerald-500">Import {impResult.status}: {impResult.imported_rows} imported · {impResult.duplicate_rows} duplicates · {impResult.failed_rows} failed</div>
                <div className="text-[var(--text-muted)]">Tagged as provider <code className="font-mono">{impResult.provider_tag}</code></div>
              </div>
            )}
          </div>

          <div className="surface-card p-4 space-y-2">
            <h3 className="text-sm font-semibold">Import History</h3>
            {imports.length === 0 ? <p className="text-xs text-[var(--text-muted)]">No imports recorded yet.</p> : (
              <div className="divide-y divide-[var(--border-color)] text-xs">
                {imports.map((j) => (
                  <div key={j.id} className="py-2 flex justify-between items-center gap-2">
                    <div>
                      <span className="font-medium">{j.filename}</span> ({j.source_name}) · {fmtTime(j.created_at)}
                    </div>
                    <span className="font-mono">{j.imported_rows}/{j.total_rows} ok · {j.duplicate_rows} dup · {j.failed_rows} fail</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {activeTab === "storage" && storage && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="surface-card p-5 space-y-2">
              <div className="text-xs uppercase tracking-wider text-[var(--text-muted)]">Dataset A · Rolling Live Window</div>
              <div className="font-mono text-2xl font-semibold">{storage.dataset_a_rolling_live.live_ticks} ticks</div>
              <div className="text-xs text-[var(--text-muted)]">
                Retention: {storage.dataset_a_rolling_live.window_seconds}s · Unarchived: {storage.dataset_a_rolling_live.unarchived_ticks} · Active 5m buckets: {storage.dataset_a_rolling_live.live_5m_buckets}
              </div>
            </div>
            <div className="surface-card p-5 space-y-2">
              <div className="text-xs uppercase tracking-wider text-[var(--text-muted)]">Dataset B · Permanent Historical Archive</div>
              <div className="font-mono text-2xl font-semibold">{storage.dataset_b_permanent_archive.historical_5m_bars} 5m bars</div>
              <div className="text-xs text-[var(--text-muted)]">
                Verified raw ticks preserved: {storage.dataset_b_permanent_archive.raw_archive_ticks}
              </div>
            </div>
          </div>
          <button onClick={triggerArchive} className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-600 text-white text-xs font-medium">
            <Archive className="w-4 h-4" /> Run 5-Minute Archival &amp; Safe Prune Sweep
          </button>
        </div>
      )}

      {activeTab === "quality" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="surface-card p-4 space-y-2">
            <h3 className="text-sm font-semibold">API Usage (Last 24h)</h3>
            <p className="text-xs text-[var(--text-muted)]">Total logged calls: {usage?.total_calls ?? 0}</p>
            <div className="divide-y divide-[var(--border-color)] text-xs">
              {Object.entries(usage?.by_provider || {}).map(([pid, st]: any) => (
                <div key={pid} className="py-2 flex justify-between">
                  <span className="font-medium">{pid}</span>
                  <span className="font-mono">{st.calls} calls · {st.credits} credits · {st.failures} fail</span>
                </div>
              ))}
            </div>
          </div>
          <div className="surface-card p-4 space-y-2">
            <h3 className="text-sm font-semibold">Data Quality Alerts</h3>
            {qualityLogs.length === 0 ? <p className="text-xs text-[var(--text-muted)]">Zero quality violations logged.</p> : (
              <div className="divide-y divide-[var(--border-color)] text-xs">
                {qualityLogs.map((l) => (
                  <div key={l.id} className="py-2">
                    <span className={`status-badge mr-2 ${statusColorClass(l.severity)}`}>{l.severity}</span>
                    <span className="font-medium">{l.check_type}</span>: {l.message}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
