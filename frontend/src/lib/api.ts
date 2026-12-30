/** Typed client for QUANTORA AI FastAPI backend (same-origin via Next.js proxy). */

const TOKEN_KEY = "quantora_jwt_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

export async function apiFetch<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string>),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (init.body && !(init.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const resp = await fetch(path, { ...init, headers, cache: "no-store" });
  const text = await resp.text();
  let data: any = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    throw new Error(data.detail || `Request failed with HTTP ${resp.status}`);
  }
  return data as T;
}

export function fmtPrice(val: number | null | undefined, currency: string = "USD"): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const prefix = currency === "INR" ? "₹" : "$";
  return `${prefix}${val.toLocaleString(currency === "INR" ? "en-IN" : "en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "Never";
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function statusColorClass(status: string): string {
  switch (status) {
    case "CONNECTED":
    case "READY":
    case "OPEN":
    case "VALID":
      return "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400";
    case "PARTIAL COVERAGE":
    case "DELAYED_1H":
    case "PRE_MARKET":
    case "AFTER_HOURS":
    case "WARNING":
      return "bg-amber-500/15 text-amber-600 dark:text-amber-400";
    case "AUTHENTICATION FAILED":
    case "RATE LIMITED":
    case "PROVIDER UNAVAILABLE":
    case "ERROR":
    case "CRITICAL":
      return "bg-rose-500/15 text-rose-600 dark:text-rose-400";
    case "LICENSE RESTRICTED":
      return "bg-sky-500/15 text-sky-600 dark:text-sky-400";
    default:
      return "bg-slate-500/15 text-slate-600 dark:text-slate-400";
  }
}
