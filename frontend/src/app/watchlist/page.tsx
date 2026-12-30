"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { LogOut, Plus, Star, Trash2 } from "lucide-react";
import { apiFetch, fmtPrice, getStoredToken, setStoredToken } from "@/lib/api";

export default function WatchlistPage() {
  const [user, setUser] = useState<any>(null);
  const [watchlists, setWatchlists] = useState<any[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [err, setErr] = useState<string | null>(null);
  const [newListName, setNewListName] = useState("");
  const [addSymbol, setAddSymbol] = useState("AAPL");

  const loadSession = async () => {
    if (!getStoredToken()) {
      setUser(null);
      return;
    }
    try {
      const me = await apiFetch("/api/auth/me");
      setUser(me);
      const wl = await apiFetch("/api/watchlists");
      setWatchlists(wl.watchlists || []);
    } catch {
      setStoredToken(null);
      setUser(null);
    }
  };

  useEffect(() => {
    loadSession();
  }, []);

  const submitAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      const res = await apiFetch(`/api/auth/${authMode}`, {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setStoredToken(res.access_token);
      setPassword("");
      await loadSession();
    } catch (ex: any) {
      setErr(ex.message);
    }
  };

  const logout = () => {
    setStoredToken(null);
    setUser(null);
    setWatchlists([]);
  };

  const createWl = async () => {
    if (!newListName.trim()) return;
    await apiFetch("/api/watchlists", { method: "POST", body: JSON.stringify({ name: newListName }) });
    setNewListName("");
    await loadSession();
  };

  const addItem = async (wlId: string) => {
    await apiFetch(`/api/watchlists/${wlId}/items`, { method: "POST", body: JSON.stringify({ symbol: addSymbol }) });
    await loadSession();
  };

  const removeItem = async (wlId: string, itemId: number) => {
    await apiFetch(`/api/watchlists/${wlId}/items/${itemId}`, { method: "DELETE" });
    await loadSession();
  };

  if (!user) {
    return (
      <div className="max-w-md mx-auto mt-6 surface-card p-6 space-y-4">
        <div>
          <h1 className="text-xl font-semibold flex items-center gap-2"><Star className="w-5 h-5 text-sky-500" /> Protected Watchlists</h1>
          <p className="text-xs text-[var(--text-muted)] mt-1">Sign in or create an account to manage strictly isolated, database-backed watchlists.</p>
        </div>
        {err && <div className="text-xs text-rose-500 bg-rose-500/10 rounded p-2.5">{err}</div>}
        <form onSubmit={submitAuth} className="space-y-3">
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email address" className="w-full px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
          <input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password (min 8 chars)" className="w-full px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
          <button type="submit" className="w-full py-2 rounded-lg bg-sky-600 text-white text-sm font-medium">
            {authMode === "login" ? "Sign In" : "Create Account"}
          </button>
        </form>
        <button onClick={() => setAuthMode(authMode === "login" ? "register" : "login")} className="w-full text-xs text-[var(--accent)] hover:underline">
          {authMode === "login" ? "Need an account? Register" : "Already have an account? Sign In"}
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-semibold tracking-tight">My Watchlists</h1>
          <p className="text-sm text-[var(--text-muted)]">Signed in as <strong>{user.email}</strong> (user-isolated).</p>
        </div>
        <button onClick={logout} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border-color)] text-xs">
          <LogOut className="w-3.5 h-3.5" /> Sign Out
        </button>
      </div>

      <div className="surface-card p-4 flex gap-2">
        <input value={newListName} onChange={(e) => setNewListName(e.target.value)} placeholder="New watchlist name (e.g. India Core)..." className="flex-1 px-3 py-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-sm" />
        <button onClick={createWl} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-medium">
          <Plus className="w-4 h-4" /> Create
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {watchlists.map((wl) => (
          <div key={wl.id} className="surface-card p-4 space-y-3">
            <div className="font-semibold text-sm">{wl.name}</div>
            <div className="flex gap-2">
              <input value={addSymbol} onChange={(e) => setAddSymbol(e.target.value.toUpperCase())} placeholder="Symbol (e.g. AAPL)" className="flex-1 px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] text-xs" />
              <button onClick={() => addItem(wl.id)} className="px-3 py-1.5 rounded-lg bg-sky-600 text-white text-xs font-medium">Add</button>
            </div>
            {wl.items.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">Empty watchlist.</p>
            ) : (
              <div className="divide-y divide-[var(--border-color)] text-xs">
                {wl.items.map((it: any) => (
                  <div key={it.id} className="py-2 flex items-center justify-between">
                    <Link href={`/stocks/${encodeURIComponent(it.symbol)}`} className="font-medium text-[var(--accent)] hover:underline">
                      {it.symbol} <span className="text-[var(--text-muted)] font-normal">({it.exchange})</span>
                    </Link>
                    <div className="flex items-center gap-3">
                      <span className="font-mono">{it.price ? fmtPrice(it.price, it.exchange === "NSE" || it.exchange === "BSE" ? "INR" : "USD") : "NO DATA"}</span>
                      <button onClick={() => removeItem(wl.id, it.id)} className="text-[var(--text-muted)] hover:text-rose-500" aria-label="Remove">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
