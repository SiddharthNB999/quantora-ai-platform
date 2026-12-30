"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, Circle, Lock, ShieldCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";

export default function SettingsPage() {
  const [setup, setSetup] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/setup/status").then(setSetup);
  }, []);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">Settings &amp; First-Time Setup Wizard</h1>
        <p className="text-sm text-[var(--text-muted)]">Step-by-step configuration checklist. Secrets live strictly in backend environment variables.</p>
      </div>

      {setup && (
        <>
          <div className="surface-subtle px-4 py-3 flex items-start gap-2.5 text-xs">
            <Lock className="w-4 h-4 text-sky-500 shrink-0 mt-0.5" />
            <span>{setup.security_note}</span>
          </div>

          <div className="surface-card p-5 space-y-3">
            <h2 className="text-sm font-semibold flex items-center gap-2"><ShieldCheck className="w-4 h-4 text-emerald-500" /> Guided Setup Checklist</h2>
            <div className="divide-y divide-[var(--border-color)]">
              {setup.steps.map((s: any, idx: number) => (
                <div key={s.id} className="py-3 flex items-start justify-between gap-3 text-xs">
                  <div className="flex items-start gap-2.5">
                    {s.done ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" />
                    ) : (
                      <Circle className="w-4 h-4 text-[var(--text-muted)] shrink-0 mt-0.5" />
                    )}
                    <div>
                      <div className="font-medium">{idx + 1}. {s.title}</div>
                      <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{s.detail}</div>
                    </div>
                  </div>
                  <span className={`status-badge ${s.done ? "bg-emerald-500/15 text-emerald-500" : "bg-slate-500/15 text-slate-400"}`}>
                    {s.done ? "READY" : "OPTIONAL / PENDING"}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="surface-card p-5 space-y-3">
            <h2 className="text-sm font-semibold">Backend Secret Configuration Flags (Booleans Only)</h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2 text-xs">
              {Object.entries(setup.env_secret_flags).map(([k, v]: any) => (
                <div key={k} className="surface-subtle px-3 py-2 flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] truncate">{k}</span>
                  <span className={`text-[10px] font-semibold ${v ? "text-emerald-500" : "text-[var(--text-muted)]"}`}>
                    {v ? "SET" : "UNSET"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
