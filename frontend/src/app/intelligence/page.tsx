"use client";

import React, { useEffect, useState } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { apiFetch, fmtTime } from "@/lib/api";

export default function IntelligencePage() {
  const [news, setNews] = useState<any[]>([]);
  const [events, setEvents] = useState<any[]>([]);
  const [sentiment, setSentiment] = useState<any>(null);
  const [category, setCategory] = useState("");

  const load = async () => {
    const [n, e, s] = await Promise.all([
      apiFetch("/api/news"),
      apiFetch(`/api/events${category ? `?category=${encodeURIComponent(category)}` : ""}`),
      apiFetch("/api/sentiment"),
    ]);
    setNews(n.articles || []);
    setEvents(e.events || []);
    setSentiment(s);
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category]);

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Global Intelligence</h1>
          <p className="text-sm text-[var(--text-muted)]">Source-grounded news discovery via GDELT Project 2.0 and event classification.</p>
        </div>
        <button onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border-color)] text-xs font-medium">
          <RefreshCw className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {sentiment?.status === "READY" && (
        <div className="surface-card p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div>
            <span className="status-badge bg-amber-500/15 text-amber-500 mr-2">INFERRED SENTIMENT</span>
            Average Headline Tone: <strong className="font-mono">{sentiment.average_tone_score}</strong> ({sentiment.article_count} articles)
          </div>
          <div className="font-mono flex gap-3">
            <span className="text-emerald-500">+{sentiment.distribution.positive_tone} Pos</span>
            <span className="text-slate-400">{sentiment.distribution.neutral_tone} Neu</span>
            <span className="text-rose-500">{sentiment.distribution.negative_tone} Neg</span>
          </div>
          <p className="w-full text-[11px] text-[var(--text-muted)]">{sentiment.disclaimer}</p>
        </div>
      )}

      <div className="flex gap-2 overflow-x-auto pb-1">
        {["", "Economic", "Corporate", "Political", "Geopolitical", "Regulatory", "Technology", "Energy", "Banking"].map((c) => (
          <button key={c || "ALL"} onClick={() => setCategory(c)} className={`px-3 py-1.5 rounded-full text-xs border whitespace-nowrap ${category === c ? "bg-sky-600 text-white border-sky-600" : "border-[var(--border-color)] hover:bg-[var(--bg-subtle)]"}`}>
            {c || "All Categories"}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="surface-card p-4 space-y-3">
          <h2 className="text-sm font-semibold">Global Events ({events.length})</h2>
          {events.length === 0 ? <p className="text-xs text-[var(--text-muted)]">No events yet. Click Test Connection on <strong>GDELT Project 2.0</strong> in Data Centre.</p> : (
            <div className="divide-y divide-[var(--border-color)] text-xs">
              {events.map((ev, i) => (
                <a key={i} href={ev.source_url} target="_blank" rel="noreferrer" className="py-2.5 flex justify-between gap-2 hover:bg-[var(--bg-subtle)]">
                  <div>
                    <div className="font-medium">{ev.title}</div>
                    <div className="text-[11px] text-[var(--text-muted)]">{ev.category} · {ev.country || "Global"} · {fmtTime(ev.published_at)}</div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 shrink-0 text-[var(--text-muted)]" />
                </a>
              ))}
            </div>
          )}
        </div>

        <div className="surface-card p-4 space-y-3">
          <h2 className="text-sm font-semibold">News Articles ({news.length})</h2>
          {news.length === 0 ? <p className="text-xs text-[var(--text-muted)]">No news articles ingested yet.</p> : (
            <div className="divide-y divide-[var(--border-color)] text-xs">
              {news.map((n, i) => (
                <a key={i} href={n.source_url} target="_blank" rel="noreferrer" className="py-2.5 flex justify-between gap-2 hover:bg-[var(--bg-subtle)]">
                  <div>
                    <div className="font-medium">{n.title}</div>
                    <div className="text-[11px] text-[var(--text-muted)]">{n.source_name || n.provider} · {n.verification_status} · {fmtTime(n.published_at)}</div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 shrink-0 text-[var(--text-muted)]" />
                </a>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
