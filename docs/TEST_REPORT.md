# QUANTORA AI — Automated Test & Live Verification Report

Date: 2026-12-30

## 1. Backend Automated Suite (`pytest`)
Command: `backend/.venv/bin/pytest -v tests/test_quantora_backend.py`
Result: **8 passed, 0 failed** (isolated ephemeral temp SQLite DB with explicit synthetic fixtures only).

| Test | Status | Verified Behavior |
| --- | --- | --- |
| `test_password_hashing_and_encryption` | PASS | PBKDF2-SHA256 hashing, Fernet encrypt/decrypt, secret masking |
| `test_auth_flow_and_watchlist_isolation` | PASS | Register/login JWT, 401 guard, strict per-user watchlist isolation |
| `test_exchange_calendars_and_dst` | PASS | IST (NSE/BSE), ET DST summer/winter shift (NASDAQ/NYSE), Republic Day holiday & trading-day arithmetic |
| `test_5m_boundary_flooring` | PASS | Exact UTC 300s interval bucketing |
| `test_dual_storage_validation_dedup_archival_and_restart_recovery` | PASS | Rejects negative price/volume & missing timestamp, suppresses duplicates, computes non-double-counted cumulative volume deltas, archives to Dataset B, safely prunes Dataset A only after verification |
| `test_historical_importer_csv_and_parquet_and_dedup` | PASS | Preview, CSV & Parquet import, invalid row rejection, duplicate detection |
| `test_quantitative_engines` | PASS | Insufficient-data guards, RSI/SMA/Bollinger Bands, ensemble probability sum = 100.00%, walk-forward backtest Brier score, fundamental ratios, lexicon sentiment |
| `test_provider_guards_and_no_secret_leak` | PASS | 22 providers registered, Alpha Vantage daily quota enforcement, Yahoo Finance license guard, boolean-only secret flags, 16 Gemini tools, no silent model substitution |

## 2. Frontend Production Build
Command: `cd frontend && npm run build`
Result: **PASSED** — Next.js 15.5.31 compiled and type-checked all 16 routes (including dynamic `/stocks/[symbol]`) with zero errors.

## 3. Live Outbound Public Provider Checks (Zero API Key)
| Provider | HTTP | Result | Notes |
| --- | --- | --- | --- |
| World Bank Open Data | 200 | **CONNECTED** | 6 real GDP observations retrieved & persisted (e.g. IND 2025: 7.82%) |
| IMF DataMapper | 200 | **CONNECTED** | Live inflation observations (`PCPIPCH`) retrieved & persisted |
| GDELT Project 2.0 | 429 | **RATE LIMITED** | Honestly reported rate limit; zero fake articles fabricated (429 status mapping refined in code) |
