# Database Schema & Supabase Migrations

## Migrations (`supabase/migrations/`)
1. `001_initial_schema.sql`: Complete PostgreSQL schema with 40+ tables, foreign keys, check constraints, unique deduplication keys, and B-tree time-series indexes.
2. `002_rls_policies.sql`: Supabase Row Level Security enforcing strict per-user isolation on `user_profiles`, `user_watchlists`, `user_watchlist_items`, `user_chat_history`, and `audit_logs`. Blocks anonymous client writes to all market data tables.
3. `003_partitioning_and_indexes.sql`: BRIN time-series indexes for high-volume append-only archive tables plus `prune_archived_live_ticks(retention_seconds)` enforcing verified archival existence before rolling-cache deletion.

## Dual-Database Compatibility
- **Production (Supabase PostgreSQL):** Set `DATABASE_URL=postgresql+psycopg://postgres:<PASSWORD>@db.<PROJECT_REF>.supabase.co:5432/postgres` and run migrations `001` → `003` in the Supabase SQL Editor or CLI.
- **Zero-Cost Local Dev (SQLite):** Default `DATABASE_URL=sqlite:///./data/quantora.db` with WAL journaling and enforced foreign keys.

## Five-Minute Safe Archival Guarantee
A row in `live_market_ticks` (Dataset A) is NEVER deleted unless:
1. It has been copied idempotently to `market_raw_archive` (Dataset B) and committed.
2. Its completed 5-minute OHLCV bar is written to `historical_market_5m`.
3. Existence in `market_raw_archive` is re-verified before setting `archived = TRUE`.
4. Its `observed_at` exceeds the rolling retention cutoff (`LIVE_WINDOW_SECONDS=300`).

On every backend startup, `workers/scheduler.py` executes `STARTUP_RECOVERY_5M` immediately to archive any unarchived completed buckets surviving a restart.
