"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  CalendarClock,
  Database,
  FlaskConical,
  Globe2,
  History,
  LayoutDashboard,
  LineChart,
  Menu,
  Moon,
  Settings,
  Star,
  Sun,
  TrendingUp,
  X,
} from "lucide-react";

interface AppPrefs {
  theme: "dark" | "light";
  toggleTheme: () => void;
  explanationMode: "SIMPLE" | "ADVANCED";
  toggleMode: () => void;
}

const PrefsContext = createContext<AppPrefs>({
  theme: "dark",
  toggleTheme: () => {},
  explanationMode: "SIMPLE",
  toggleMode: () => {},
});

export const useAppPrefs = () => useContext(PrefsContext);

export const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/markets", label: "Market Explorer", icon: LineChart },
  { href: "/stocks", label: "Stock Analysis", icon: BarChart3 },
  { href: "/analyst", label: "AI Analyst", icon: Bot },
  { href: "/forecasts", label: "Forecasts", icon: TrendingUp },
  { href: "/intelligence", label: "Global Intelligence", icon: Globe2 },
  { href: "/economics", label: "Economic Calendar", icon: CalendarClock },
  { href: "/fundamentals", label: "Fundamentals", icon: BookOpen },
  { href: "/watchlist", label: "Watchlist", icon: Star },
  { href: "/predictions", label: "Prediction History", icon: History },
  { href: "/backtesting", label: "Backtesting Lab", icon: FlaskConical },
  { href: "/data-centre", label: "Data Centre", icon: Database },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [explanationMode, setExplanationMode] = useState<"SIMPLE" | "ADVANCED">("SIMPLE");
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const savedTheme = (localStorage.getItem("quantora_theme") as "dark" | "light") || "dark";
    setTheme(savedTheme);
    document.documentElement.classList.toggle("dark", savedTheme === "dark");
    const savedMode = (localStorage.getItem("quantora_mode") as "SIMPLE" | "ADVANCED") || "SIMPLE";
    setExplanationMode(savedMode);
  }, []);

  const toggleTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    localStorage.setItem("quantora_theme", next);
    document.documentElement.classList.toggle("dark", next === "dark");
  };

  const toggleMode = () => {
    const next = explanationMode === "SIMPLE" ? "ADVANCED" : "SIMPLE";
    setExplanationMode(next);
    localStorage.setItem("quantora_mode", next);
  };

  const isActive = (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));

  return (
    <PrefsContext.Provider value={{ theme, toggleTheme, explanationMode, toggleMode }}>
      <div className="min-h-screen flex bg-[var(--bg-canvas)] text-[var(--text-primary)]">
        {/* Desktop Sidebar */}
        <aside className="hidden lg:flex lg:flex-col lg:w-64 lg:shrink-0 border-r border-[var(--border-color)] bg-[var(--bg-surface)] sticky top-0 h-screen">
          <div className="px-5 py-4 border-b border-[var(--border-color)]">
            <Link href="/" className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-sky-500/15 text-sky-500 flex items-center justify-center">
                <Activity className="w-5 h-5" />
              </div>
              <div>
                <div className="font-semibold tracking-tight text-sm leading-tight">QUANTORA AI</div>
                <div className="text-[10px] text-[var(--text-muted)] tracking-wide">FINANCIAL INTELLIGENCE</div>
              </div>
            </Link>
          </div>
          <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-0.5">
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition-colors ${
                  isActive(href)
                    ? "bg-[var(--accent-soft)] text-[var(--accent)] font-medium"
                    : "text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{label}</span>
              </Link>
            ))}
          </nav>
          <div className="p-3 border-t border-[var(--border-color)] text-[11px] text-[var(--text-muted)] leading-relaxed">
            Zero fabricated prices. Observed, calculated, inferred &amp; AI outputs are separated.
          </div>
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden flex">
            <div className="fixed inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
            <div className="relative w-72 max-w-[82vw] bg-[var(--bg-surface)] border-r border-[var(--border-color)] flex flex-col z-10">
              <div className="flex items-center justify-between px-4 py-3.5 border-b border-[var(--border-color)]">
                <span className="font-semibold text-sm flex items-center gap-2">
                  <Activity className="w-4 h-4 text-sky-500" /> QUANTORA AI
                </span>
                <button onClick={() => setMobileOpen(false)} aria-label="Close navigation" className="p-1.5 rounded-lg hover:bg-[var(--bg-subtle)]">
                  <X className="w-5 h-5" />
                </button>
              </div>
              <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-0.5">
                {NAV_ITEMS.map(({ href, label, icon: Icon }) => (
                  <Link
                    key={href}
                    href={href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm ${
                      isActive(href)
                        ? "bg-[var(--accent-soft)] text-[var(--accent)] font-medium"
                        : "text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                    {label}
                  </Link>
                ))}
              </nav>
            </div>
          </div>
        )}

        {/* Main Column */}
        <div className="flex-1 flex flex-col min-w-0">
          <header className="sticky top-0 z-30 h-14 px-4 lg:px-6 border-b border-[var(--border-color)] bg-[var(--bg-surface)]/95 backdrop-blur flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                onClick={() => setMobileOpen(true)}
                aria-label="Open menu"
                className="lg:hidden p-2 -ml-2 rounded-lg hover:bg-[var(--bg-subtle)]"
              >
                <Menu className="w-5 h-5" />
              </button>
              <span className="hidden sm:inline text-xs text-[var(--text-muted)] truncate">
                Understand Markets. Analyse Evidence. Forecast Possibilities.
              </span>
              <span className="sm:hidden font-semibold text-sm">QUANTORA AI</span>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={toggleMode}
                title="Toggle explanation mode"
                className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] text-[11px] font-medium hover:bg-[var(--bg-subtle)] transition-colors"
              >
                Mode: <span className="text-[var(--accent)]">{explanationMode}</span>
              </button>
              <button
                onClick={toggleTheme}
                aria-label="Toggle theme"
                className="p-2 rounded-lg border border-[var(--border-color)] hover:bg-[var(--bg-subtle)] transition-colors"
              >
                {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
            </div>
          </header>

          <main className="flex-1 p-4 lg:p-6 pb-20 lg:pb-8 max-w-[1440px] w-full mx-auto">
            {children}
          </main>

          {/* Mobile bottom quick navigation */}
          <nav className="lg:hidden fixed bottom-0 left-0 right-0 z-30 h-14 bg-[var(--bg-surface)] border-t border-[var(--border-color)] grid grid-cols-5">
            {[
              { href: "/", label: "Home", icon: LayoutDashboard },
              { href: "/markets", label: "Markets", icon: LineChart },
              { href: "/forecasts", label: "Forecast", icon: TrendingUp },
              { href: "/analyst", label: "Analyst", icon: Bot },
              { href: "/data-centre", label: "Data", icon: Database },
            ].map(({ href, label, icon: Icon }) => (
              <Link
                key={href}
                href={href}
                className={`flex flex-col items-center justify-center gap-0.5 text-[10px] ${
                  isActive(href) ? "text-[var(--accent)] font-medium" : "text-[var(--text-muted)]"
                }`}
              >
                <Icon className="w-4 h-4" />
                {label}
              </Link>
            ))}
          </nav>
        </div>
      </div>
    </PrefsContext.Provider>
  );
}
