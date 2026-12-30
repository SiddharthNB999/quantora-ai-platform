# QUANTORA AI — System Architecture

## High-Level Flow

```
External Legitimate Providers (22 Modular Connectors)
  ├─ Indian Markets: Breeze (WS/REST), NSE Ref, BSE Ref, TrueData (optional)
  ├─ US/Global Markets: Alpaca (IEX), Twelve Data, Alpha Vantage, Nasdaq Data Link, Yahoo (manual only)
  ├─ Macroeconomics: FRED, ALFRED (vintages), RBI DBIE, MoSPI, data.gov.in, BEA, BLS, World Bank, IMF
  ├─ Filings: SEC EDGAR, Indian Exchange Filings
  ├─ News & Events: GDELT Project 2.0
  └─ Historical Files: Kaggle / Universal CSV, JSON, Parquet Importer
          │
          ▼
Central Data Normalization & Quality Engine (services/quality.py)
  (Symbol, Exchange, Currency, DST-aware TZ, dedup, price/volume checks, conflict logging)
          │
          ▼
Dual Dataset Storage Architecture (services/dual_storage.py)
  ├─ Dataset A: Rolling 5-Minute Live Window (`live_market_ticks`, `live_market_quotes`, `live_market_5m`)
  └─ Dataset B: Permanent Historical Archive (`market_raw_archive`, `historical_market_1m/5m/15m/1h/daily`)
          │  (Verified commit to Dataset B -> mark archived -> safe retention prune)
          ▼
Quantitative & ML Engines (quant/)
  ├─ Technical Analysis (SMA, EMA, RSI, MACD, BB, ATR, ADX, VWAP, HV, Momentum, S/R)
  ├─ Fundamental Analysis (Growth, EPS, P/E, P/B, ROE, ROCE, Margins, D/E, FCF, Yield)
  ├─ Macro & Sentiment (Observed series vs Inferred lexicon tone)
  ├─ Probabilistic Forecasting (Baseline, Ridge/LogReg, XGBoost, LightGBM, Ensemble)
  └─ Walk-Forward Backtester (Zero look-ahead embargo, costs, slippage, Brier score)
          │
          ▼
Gemini AI Research Assistant (services/gemini_service.py + 16 backend tools)
  (Explains evidence & cites sources/timestamps; NEVER fabricates numbers or replaces ML models)
          │
          ▼
FastAPI REST + WebSocket API  ◄── Next.js 15 Reverse Proxy ◄── Mobile-First React UI
```

## Non-Negotiable Data Separation
Every payload explicitly distinguishes:
1. `OBSERVED`: Raw provider ticks, bars, filings, macro observations, news URLs.
2. `CALCULATED`: Technical indicators, fundamental ratios, historical volatility.
3. `INFERRED`: Lexicon news sentiment tone, trend classifications.
4. `AI_INTERPRETATION`: Gemini natural-language summaries referencing tool outputs.

## Exchange Calendars & DST
- `NSE` & `BSE`: `Asia/Kolkata` (IST, UTC+05:30, no DST).
- `NASDAQ` & `NYSE`: `America/New_York` (automatic EST/EDT transitions via Python `zoneinfo`).
- Interval buckets floor deterministically on UTC epoch boundaries (e.g., 300s for 5-minute candles).
