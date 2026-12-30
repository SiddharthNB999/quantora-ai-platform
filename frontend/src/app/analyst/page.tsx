"use client";

import React, { useEffect, useState } from "react";
import { Bot, Send, Wrench } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAppPrefs } from "@/components/AppShell";

export default function AnalystPage() {
  const { explanationMode } = useAppPrefs();
  const [meta, setMeta] = useState<any>(null);
  const [message, setMessage] = useState("");
  const [chat, setChat] = useState<Array<{ role: string; content: string; status?: string; citations?: string[] }>>([]);
  const [sending, setSending] = useState(false);
  const [toolOut, setToolOut] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/analyst/tools").then(setMeta).catch(() => {});
  }, []);

  const sendMessage = async () => {
    if (!message.trim()) return;
    const text = message;
    setMessage("");
    setChat((c) => [...c, { role: "user", content: text }]);
    setSending(true);
    try {
      const res = await apiFetch("/api/analyst/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, explanation_mode: explanationMode }),
      });
      setChat((c) => [...c, { role: "assistant", content: res.reply, status: res.status, citations: res.citations }]);
    } catch (e: any) {
      setChat((c) => [...c, { role: "assistant", content: e.message, status: "ERROR" }]);
    } finally {
      setSending(false);
    }
  };

  const runDirectTool = async (name: string) => {
    const sampleArgs =
      ["get_latest_market_data", "get_historical_prices", "run_technical_analysis", "get_company_fundamentals", "run_forecast"].includes(name)
        ? { symbol: "AAPL" }
        : name === "compare_companies"
        ? { symbols: ["AAPL", "MSFT"] }
        : name === "run_backtest"
        ? { symbol: "AAPL" }
        : {};
    const res = await apiFetch(`/api/analyst/tools/${name}`, {
      method: "POST",
      body: JSON.stringify(sampleArgs),
    });
    setToolOut(res);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">AI Analyst</h1>
          <p className="text-sm text-[var(--text-muted)]">Source-grounded research assistant calling 16 verified backend tools.</p>
        </div>
        {meta && (
          <div className="text-xs surface-subtle px-3 py-1.5">
            Model: <code className="font-mono">{meta.gemini_model_id}</code> ·{" "}
            <span className={meta.gemini_configured ? "text-emerald-500 font-semibold" : "text-amber-500 font-semibold"}>
              {meta.gemini_configured ? "CONFIGURED" : "KEY NOT SET"}
            </span>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Chat Panel */}
        <div className="lg:col-span-2 surface-card flex flex-col min-h-[460px]">
          <div className="flex-1 p-4 space-y-3 overflow-y-auto">
            {chat.length === 0 && (
              <div className="text-xs text-[var(--text-muted)] py-12 text-center space-y-2">
                <Bot className="w-8 h-8 mx-auto text-sky-500" />
                <p>Ask about provider health, stored prices, technicals, macroeconomic series, or probabilistic forecasts.</p>
                <p className="text-[11px]">No silent model substitution. Never fabricates prices.</p>
              </div>
            )}
            {chat.map((m, i) => (
              <div key={i} className={`p-3 rounded-lg text-xs whitespace-pre-wrap leading-relaxed ${m.role === "user" ? "bg-[var(--accent-soft)] ml-8" : "surface-subtle mr-8"}`}>
                <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] mb-1">
                  {m.role} {m.status ? `· ${m.status}` : ""}
                </div>
                {m.content}
                {m.citations && m.citations.length > 0 && (
                  <div className="mt-2 pt-1.5 border-t border-[var(--border-color)] text-[10px] text-[var(--text-muted)]">
                    Sources: {m.citations.join(", ")}
                  </div>
                )}
              </div>
            ))}
          </div>
          <div className="p-3 border-t border-[var(--border-color)] flex gap-2">
            <input
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && sendMessage()}
              placeholder="Ask QUANTORA AI Analyst..."
              className="flex-1 px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm focus:outline-none focus:border-sky-500"
            />
            <button onClick={sendMessage} disabled={sending} className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-medium inline-flex items-center gap-1.5 disabled:opacity-50">
              <Send className="w-4 h-4" /> Send
            </button>
          </div>
        </div>

        {/* 16 Backend Tools Panel */}
        <div className="surface-card p-4 space-y-3">
          <h2 className="text-sm font-semibold flex items-center gap-2"><Wrench className="w-4 h-4 text-sky-500" /> 16 Direct Backend Tools</h2>
          <div className="space-y-1.5 max-h-72 overflow-y-auto pr-1">
            {(meta?.tools || []).map((t: any) => (
              <button
                key={t.name}
                onClick={() => runDirectTool(t.name)}
                className="w-full text-left px-3 py-2 rounded-lg surface-subtle hover:border-sky-500/50 transition-colors"
              >
                <div className="font-mono text-[11px] font-semibold text-[var(--accent)]">{t.name}</div>
                <div className="text-[10px] text-[var(--text-muted)] line-clamp-1">{t.description}</div>
              </button>
            ))}
          </div>
          {toolOut && (
            <div className="surface-subtle p-2.5">
              <div className="text-[10px] font-semibold mb-1">Output: {toolOut.tool}</div>
              <pre className="text-[10px] font-mono overflow-auto max-h-40 whitespace-pre-wrap">
                {JSON.stringify(toolOut.result, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
