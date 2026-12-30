"use client";

import React, { useEffect, useRef } from "react";
import { createChart, ColorType, UTCTimestamp } from "lightweight-charts";
import { useAppPrefs } from "./AppShell";

export interface OhlcvBar {
  interval_start: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

export function PriceChart({
  bars,
  overlaySeries,
  height = 360,
}: {
  bars: OhlcvBar[];
  overlaySeries?: Array<{ time: string; sma_20?: number | null; sma_50?: number | null }>;
  height?: number;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const { theme } = useAppPrefs();

  useEffect(() => {
    if (!containerRef.current || !bars.length) return;
    const isDark = theme === "dark";
    const chart = createChart(containerRef.current, {
      height,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#11161f" : "#ffffff" },
        textColor: isDark ? "#8b949e" : "#57606a",
      },
      grid: {
        vertLines: { color: isDark ? "#1c2430" : "#eef2f6" },
        horzLines: { color: isDark ? "#1c2430" : "#eef2f6" },
      },
      rightPriceScale: { borderColor: isDark ? "#1f2937" : "#d8dee4" },
      timeScale: { borderColor: isDark ? "#1f2937" : "#d8dee4", timeVisible: true },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
    });

    const toTs = (s: string): UTCTimestamp => Math.floor(new Date(s).getTime() / 1000) as UTCTimestamp;
    const sorted = [...bars]
      .map((b) => ({
        time: toTs(b.interval_start),
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }))
      .sort((a, b) => a.time - b.time);

    // Deduplicate identical timestamps
    const unique: typeof sorted = [];
    for (const pt of sorted) {
      if (!unique.length || unique[unique.length - 1].time !== pt.time) unique.push(pt);
    }
    candleSeries.setData(unique);

    if (overlaySeries && overlaySeries.length) {
      const sma20Data = overlaySeries
        .filter((d) => d.sma_20 !== null && d.sma_20 !== undefined)
        .map((d) => ({ time: toTs(d.time), value: d.sma_20 as number }))
        .sort((a, b) => a.time - b.time);
      if (sma20Data.length) {
        const s20 = chart.addLineSeries({ color: "#38bdf8", lineWidth: 1, title: "SMA 20" });
        s20.setData(sma20Data.filter((pt, i, arr) => i === 0 || pt.time !== arr[i - 1].time));
      }
      const sma50Data = overlaySeries
        .filter((d) => d.sma_50 !== null && d.sma_50 !== undefined)
        .map((d) => ({ time: toTs(d.time), value: d.sma_50 as number }))
        .sort((a, b) => a.time - b.time);
      if (sma50Data.length) {
        const s50 = chart.addLineSeries({ color: "#f59e0b", lineWidth: 1, title: "SMA 50" });
        s50.setData(sma50Data.filter((pt, i, arr) => i === 0 || pt.time !== arr[i - 1].time));
      }
    }

    chart.timeScale().fitContent();

    const ro = new ResizeObserver(() => {
      if (containerRef.current) chart.applyOptions({ width: containerRef.current.clientWidth });
    });
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      chart.remove();
    };
  }, [bars, overlaySeries, theme, height]);

  return <div ref={containerRef} className="w-full" style={{ height }} />;
}
