-- ==============================================================================
-- QUANTORA AI — Migration 001: Complete PostgreSQL / Supabase Schema
-- ==============================================================================
-- Enforces strict separation between:
--   1. Rolling live window (Dataset A: live_market_ticks, quotes, events, 5m)
--   2. Permanent historical archive (Dataset B: market_raw_archive, historical_*)
--   3. Calculated metrics (technical_indicators, market_features)
--   4. Model outputs (forecasts, forecast_scenarios, prediction_outcomes)
--   5. Audit & provenance (data_source_registry, ingestion_jobs, data_quality_logs,
--      api_usage_logs, audit_logs)
-- Zero fabricated market data is inserted by migrations.
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ------------------------------------------------------------------------------
-- 1. Users & Profiles
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT, -- NULL when authenticated solely via Supabase Auth
    role            TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin', 'service')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id                 UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    display_name            TEXT,
    preferred_currency      TEXT NOT NULL DEFAULT 'INR' CHECK (preferred_currency IN ('INR', 'USD')),
    preferred_markets       JSONB NOT NULL DEFAULT '["NSE", "BSE", "NASDAQ", "NYSE"]'::jsonb,
    explanation_mode        TEXT NOT NULL DEFAULT 'SIMPLE' CHECK (explanation_mode IN ('SIMPLE', 'ADVANCED')),
    theme                   TEXT NOT NULL DEFAULT 'dark' CHECK (theme IN ('dark', 'light')),
    setup_completed         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 2. Exchanges, Companies & Instruments
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS exchanges (
    id              BIGSERIAL PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE, -- NSE, BSE, NASDAQ, NYSE, FX, COMMODITY, MACRO
    name            TEXT NOT NULL,
    country         TEXT NOT NULL,
    currency        TEXT NOT NULL,
    timezone        TEXT NOT NULL,
    regular_open    TEXT,
    regular_close   TEXT,
    is_supported    BOOLEAN NOT NULL DEFAULT FALSE,
    support_notes   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS companies (
    id              BIGSERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    legal_name      TEXT,
    isin            TEXT UNIQUE,
    cik             TEXT UNIQUE, -- SEC EDGAR CIK (10-digit zero-padded)
    country         TEXT,
    sector          TEXT,
    industry        TEXT,
    website         TEXT,
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS instruments (
    id              BIGSERIAL PRIMARY KEY,
    symbol          TEXT NOT NULL,
    exchange_code   TEXT NOT NULL REFERENCES exchanges(code),
    company_id      BIGINT REFERENCES companies(id) ON DELETE SET NULL,
    display_name    TEXT NOT NULL,
    asset_type      TEXT NOT NULL CHECK (asset_type IN ('EQUITY', 'INDEX', 'ETF', 'FUTURE', 'OPTION', 'FOREX', 'COMMODITY', 'BOND')),
    currency        TEXT NOT NULL,
    isin            TEXT,
    provider_symbols JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    is_benchmark    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (symbol, exchange_code)
);
CREATE INDEX IF NOT EXISTS idx_instruments_symbol ON instruments (symbol);
CREATE INDEX IF NOT EXISTS idx_instruments_exchange_type ON instruments (exchange_code, asset_type);

-- ------------------------------------------------------------------------------
-- 3. Reference Snapshot Market Tables (Latest Verified Observed Values)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_prices (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL, -- e.g. IEX, SIP, BREEZE_WS, EOD, CSV_IMPORT
    price               NUMERIC(18, 6) NOT NULL CHECK (price >= 0),
    previous_close      NUMERIC(18, 6),
    change_abs          NUMERIC(18, 6),
    change_pct          NUMERIC(10, 4),
    volume              NUMERIC(22, 4),
    currency            TEXT NOT NULL,
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delay_label         TEXT NOT NULL DEFAULT 'UNKNOWN', -- REALTIME, DELAYED_15M, EOD, HISTORICAL_IMPORT, IEX_LIMITED
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    UNIQUE (instrument_id, provider, observed_at)
);
CREATE INDEX IF NOT EXISTS idx_market_prices_inst_time ON market_prices (instrument_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS market_quotes (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    bid_price           NUMERIC(18, 6),
    bid_size            NUMERIC(20, 4),
    ask_price           NUMERIC(18, 6),
    ask_size            NUMERIC(20, 4),
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    UNIQUE (instrument_id, provider, observed_at)
);
CREATE INDEX IF NOT EXISTS idx_market_quotes_inst_time ON market_quotes (instrument_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS market_indices (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    value               NUMERIC(18, 6) NOT NULL,
    previous_close      NUMERIC(18, 6),
    change_abs          NUMERIC(18, 6),
    change_pct          NUMERIC(10, 4),
    delay_label         TEXT NOT NULL DEFAULT 'UNKNOWN',
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, observed_at)
);

-- ------------------------------------------------------------------------------
-- 4. DATASET A: Rolling Live Collection (5-Minute Window)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS live_market_ticks (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_key           TEXT NOT NULL UNIQUE,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    price               NUMERIC(18, 6) NOT NULL CHECK (price >= 0),
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    volume_is_cumulative BOOLEAN NOT NULL DEFAULT FALSE,
    currency            TEXT NOT NULL,
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived            BOOLEAN NOT NULL DEFAULT FALSE,
    archived_at         TIMESTAMPTZ,
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    raw_payload         JSONB
);
CREATE INDEX IF NOT EXISTS idx_live_ticks_inst_obs ON live_market_ticks (instrument_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_live_ticks_archived ON live_market_ticks (archived, observed_at);

CREATE TABLE IF NOT EXISTS live_market_quotes (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_key           TEXT NOT NULL UNIQUE,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    bid_price           NUMERIC(18, 6),
    bid_size            NUMERIC(20, 4),
    ask_price           NUMERIC(18, 6),
    ask_size            NUMERIC(20, 4),
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived            BOOLEAN NOT NULL DEFAULT FALSE,
    raw_payload         JSONB
);
CREATE INDEX IF NOT EXISTS idx_live_quotes_inst_obs ON live_market_quotes (instrument_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS live_market_events (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT REFERENCES instruments(id) ON DELETE SET NULL,
    provider            TEXT NOT NULL,
    event_type          TEXT NOT NULL,
    payload             JSONB NOT NULL,
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS live_market_5m (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    interval_start      TIMESTAMPTZ NOT NULL,
    interval_end        TIMESTAMPTZ NOT NULL,
    open                NUMERIC(18, 6) NOT NULL,
    high                NUMERIC(18, 6) NOT NULL,
    low                 NUMERIC(18, 6) NOT NULL,
    close               NUMERIC(18, 6) NOT NULL,
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0,
    observation_count   INTEGER NOT NULL CHECK (observation_count > 0),
    is_finalized        BOOLEAN NOT NULL DEFAULT FALSE,
    quality_status      TEXT NOT NULL DEFAULT 'PARTIAL',
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, interval_start)
);

-- ------------------------------------------------------------------------------
-- 5. DATASET B: Permanent Historical Archive
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_raw_archive (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_key           TEXT NOT NULL UNIQUE,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    price               NUMERIC(18, 6) NOT NULL CHECK (price >= 0),
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    currency            TEXT NOT NULL,
    observed_at         TIMESTAMPTZ NOT NULL,
    received_at         TIMESTAMPTZ NOT NULL,
    archived_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    revision_number     INTEGER NOT NULL DEFAULT 1,
    raw_payload         JSONB
);
CREATE INDEX IF NOT EXISTS idx_raw_archive_inst_obs ON market_raw_archive (instrument_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS historical_market_1m (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    interval_start      TIMESTAMPTZ NOT NULL,
    interval_end        TIMESTAMPTZ NOT NULL,
    open                NUMERIC(18, 6) NOT NULL,
    high                NUMERIC(18, 6) NOT NULL,
    low                 NUMERIC(18, 6) NOT NULL,
    close               NUMERIC(18, 6) NOT NULL,
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    observation_count   INTEGER NOT NULL DEFAULT 0,
    currency            TEXT NOT NULL,
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    source_timestamp    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, interval_start)
);
CREATE INDEX IF NOT EXISTS idx_hist_1m_inst_start ON historical_market_1m (instrument_id, interval_start DESC);

CREATE TABLE IF NOT EXISTS historical_market_5m (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    interval_start      TIMESTAMPTZ NOT NULL,
    interval_end        TIMESTAMPTZ NOT NULL,
    open                NUMERIC(18, 6) NOT NULL,
    high                NUMERIC(18, 6) NOT NULL,
    low                 NUMERIC(18, 6) NOT NULL,
    close               NUMERIC(18, 6) NOT NULL,
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    observation_count   INTEGER NOT NULL DEFAULT 0,
    currency            TEXT NOT NULL,
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    revision_number     INTEGER NOT NULL DEFAULT 1,
    source_timestamp    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, interval_start)
);
CREATE INDEX IF NOT EXISTS idx_hist_5m_inst_start ON historical_market_5m (instrument_id, interval_start DESC);

CREATE TABLE IF NOT EXISTS historical_market_15m (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    interval_start      TIMESTAMPTZ NOT NULL,
    interval_end        TIMESTAMPTZ NOT NULL,
    open                NUMERIC(18, 6) NOT NULL,
    high                NUMERIC(18, 6) NOT NULL,
    low                 NUMERIC(18, 6) NOT NULL,
    close               NUMERIC(18, 6) NOT NULL,
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    observation_count   INTEGER NOT NULL DEFAULT 0,
    currency            TEXT NOT NULL,
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    source_timestamp    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, interval_start)
);

CREATE TABLE IF NOT EXISTS historical_market_1h (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    interval_start      TIMESTAMPTZ NOT NULL,
    interval_end        TIMESTAMPTZ NOT NULL,
    open                NUMERIC(18, 6) NOT NULL,
    high                NUMERIC(18, 6) NOT NULL,
    low                 NUMERIC(18, 6) NOT NULL,
    close               NUMERIC(18, 6) NOT NULL,
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    observation_count   INTEGER NOT NULL DEFAULT 0,
    currency            TEXT NOT NULL,
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    source_timestamp    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, interval_start)
);

CREATE TABLE IF NOT EXISTS historical_market_daily (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    feed_type           TEXT NOT NULL,
    interval_start      TIMESTAMPTZ NOT NULL,
    interval_end        TIMESTAMPTZ NOT NULL,
    open                NUMERIC(18, 6) NOT NULL,
    high                NUMERIC(18, 6) NOT NULL,
    low                 NUMERIC(18, 6) NOT NULL,
    close               NUMERIC(18, 6) NOT NULL,
    adjusted_close      NUMERIC(18, 6),
    volume              NUMERIC(22, 4) NOT NULL DEFAULT 0 CHECK (volume >= 0),
    observation_count   INTEGER NOT NULL DEFAULT 1,
    currency            TEXT NOT NULL,
    quality_status      TEXT NOT NULL DEFAULT 'VALID',
    revision_number     INTEGER NOT NULL DEFAULT 1,
    source_timestamp    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, interval_start)
);
CREATE INDEX IF NOT EXISTS idx_hist_daily_inst_start ON historical_market_daily (instrument_id, interval_start DESC);

-- ------------------------------------------------------------------------------
-- 6. Fundamentals, Filings & Corporate Actions
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS company_fundamentals (
    id                  BIGSERIAL PRIMARY KEY,
    company_id          BIGINT REFERENCES companies(id) ON DELETE CASCADE,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    period_type         TEXT NOT NULL CHECK (period_type IN ('QUARTERLY', 'ANNUAL', 'TTM')),
    fiscal_period_end   DATE NOT NULL,
    filed_at            TIMESTAMPTZ,
    currency            TEXT NOT NULL,
    revenue             NUMERIC(22, 4),
    net_income          NUMERIC(22, 4),
    ebit                NUMERIC(22, 4),
    eps                 NUMERIC(14, 6),
    total_assets        NUMERIC(22, 4),
    total_debt          NUMERIC(22, 4),
    shareholders_equity NUMERIC(22, 4),
    free_cash_flow      NUMERIC(22, 4),
    dividend_per_share  NUMERIC(14, 6),
    book_value_per_share NUMERIC(14, 6),
    source_url          TEXT,
    raw_metrics         JSONB,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, provider, period_type, fiscal_period_end)
);

CREATE TABLE IF NOT EXISTS company_filings (
    id                  BIGSERIAL PRIMARY KEY,
    company_id          BIGINT REFERENCES companies(id) ON DELETE CASCADE,
    instrument_id       BIGINT REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    form_type           TEXT NOT NULL,
    accession_number    TEXT UNIQUE,
    title               TEXT,
    filed_at            TIMESTAMPTZ NOT NULL,
    period_of_report    DATE,
    source_url          TEXT NOT NULL,
    summary             TEXT,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS corporate_actions (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    action_type         TEXT NOT NULL CHECK (action_type IN ('DIVIDEND', 'SPLIT', 'BONUS', 'MERGER', 'ACQUISITION', 'RIGHTS', 'BUYBACK', 'ANNOUNCEMENT')),
    ex_date             DATE,
    record_date         DATE,
    announcement_date   DATE,
    value               NUMERIC(18, 6),
    ratio_text          TEXT,
    description         TEXT,
    source_url          TEXT,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 7. Macroeconomics & Point-in-Time Vintages (ALFRED)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS economic_indicators (
    id                  BIGSERIAL PRIMARY KEY,
    provider            TEXT NOT NULL,
    series_id           TEXT NOT NULL,
    country             TEXT NOT NULL,
    title               TEXT NOT NULL,
    category            TEXT,
    frequency           TEXT,
    unit                TEXT,
    observation_date    DATE NOT NULL,
    value               NUMERIC(22, 6),
    published_at        TIMESTAMPTZ,
    source_url          TEXT,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (provider, series_id, observation_date)
);
CREATE INDEX IF NOT EXISTS idx_econ_series_date ON economic_indicators (series_id, observation_date DESC);

CREATE TABLE IF NOT EXISTS economic_vintages (
    id                  BIGSERIAL PRIMARY KEY,
    provider            TEXT NOT NULL,
    series_id           TEXT NOT NULL,
    observation_date    DATE NOT NULL,
    vintage_date        DATE NOT NULL, -- Date this exact value became publicly known
    value               NUMERIC(22, 6),
    revision_flag       BOOLEAN NOT NULL DEFAULT FALSE,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (provider, series_id, observation_date, vintage_date)
);

-- ------------------------------------------------------------------------------
-- 8. News, Global Events & Company Event Links
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS news_articles (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_hash          TEXT NOT NULL UNIQUE,
    provider            TEXT NOT NULL,
    title               TEXT NOT NULL,
    summary             TEXT,
    source_name         TEXT,
    source_url          TEXT NOT NULL,
    language            TEXT DEFAULT 'en',
    category            TEXT NOT NULL DEFAULT 'Other',
    published_at        TIMESTAMPTZ,
    event_at            TIMESTAMPTZ,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sentiment_score     NUMERIC(8, 4), -- Inferred; NULL if not scored
    sentiment_label     TEXT,          -- INFERRED label only
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED'
);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_articles (published_at DESC);

CREATE TABLE IF NOT EXISTS global_events (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_hash          TEXT NOT NULL UNIQUE,
    provider            TEXT NOT NULL,
    category            TEXT NOT NULL,
    title               TEXT NOT NULL,
    region              TEXT,
    country             TEXT,
    severity            TEXT,
    event_at            TIMESTAMPTZ,
    published_at        TIMESTAMPTZ,
    source_url          TEXT,
    relevance_notes     TEXT,
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS company_event_links (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    news_article_id     BIGINT REFERENCES news_articles(id) ON DELETE CASCADE,
    global_event_id     BIGINT REFERENCES global_events(id) ON DELETE CASCADE,
    relevance_score     NUMERIC(6, 4),
    link_reason         TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 9. Institutional Activity & Derivatives
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS institutional_activity (
    id                  BIGSERIAL PRIMARY KEY,
    exchange_code       TEXT NOT NULL REFERENCES exchanges(code),
    provider            TEXT NOT NULL,
    participant_type    TEXT NOT NULL CHECK (participant_type IN ('FII', 'DII', 'PRO', 'CLIENT', 'OTHER')),
    activity_date       DATE NOT NULL,
    buy_value           NUMERIC(22, 4),
    sell_value          NUMERIC(22, 4),
    net_value           NUMERIC(22, 4),
    currency            TEXT NOT NULL,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (exchange_code, provider, participant_type, activity_date)
);

CREATE TABLE IF NOT EXISTS options_data (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL,
    option_symbol       TEXT NOT NULL,
    expiry_date         DATE NOT NULL,
    strike_price        NUMERIC(18, 4) NOT NULL,
    option_type         TEXT NOT NULL CHECK (option_type IN ('CALL', 'PUT')),
    last_price          NUMERIC(18, 4),
    bid_price           NUMERIC(18, 4),
    ask_price           NUMERIC(18, 4),
    volume              NUMERIC(20, 4),
    open_interest       NUMERIC(20, 4),
    implied_volatility  NUMERIC(10, 6),
    delta               NUMERIC(10, 6),
    gamma               NUMERIC(10, 6),
    theta               NUMERIC(10, 6),
    vega                NUMERIC(10, 6),
    observed_at         TIMESTAMPTZ NOT NULL,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 10. Calculated Quantitative Features & Indicators
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS technical_indicators (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    timeframe           TEXT NOT NULL,
    provider            TEXT NOT NULL,
    bar_timestamp       TIMESTAMPTZ NOT NULL,
    indicator_name      TEXT NOT NULL,
    indicator_value     JSONB NOT NULL,
    data_kind           TEXT NOT NULL DEFAULT 'CALCULATED',
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, timeframe, provider, bar_timestamp, indicator_name)
);

CREATE TABLE IF NOT EXISTS market_features (
    id                  BIGSERIAL PRIMARY KEY,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    feature_set_version TEXT NOT NULL,
    as_of_timestamp     TIMESTAMPTZ NOT NULL,
    features            JSONB NOT NULL,
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (instrument_id, feature_set_version, as_of_timestamp)
);

-- ------------------------------------------------------------------------------
-- 11. Models, Probabilistic Forecasts, Outcomes & Backtesting
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_versions (
    id                  BIGSERIAL PRIMARY KEY,
    model_name          TEXT NOT NULL,
    version             TEXT NOT NULL,
    algorithm           TEXT NOT NULL,
    feature_version     TEXT,
    hyperparameters     JSONB,
    training_window     JSONB,
    validation_metrics  JSONB,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (model_name, version)
);

CREATE TABLE IF NOT EXISTS forecasts (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    instrument_id           BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    model_version_id        BIGINT REFERENCES model_versions(id),
    model_version_label     TEXT NOT NULL,
    horizon_code            TEXT NOT NULL, -- 1TD, 3TD, 7CD, 7TD, 30D, 90D, CUSTOM
    horizon_days            INTEGER NOT NULL,
    target_date             DATE,
    starting_price          NUMERIC(18, 6),
    expected_return_pct     NUMERIC(10, 4),
    bullish_probability     NUMERIC(6, 2),
    neutral_probability     NUMERIC(6, 2),
    bearish_probability     NUMERIC(6, 2),
    forecast_low            NUMERIC(18, 6),
    forecast_high           NUMERIC(18, 6),
    volatility_estimate     NUMERIC(10, 6),
    uncertainty_interval    JSONB,
    status                  TEXT NOT NULL CHECK (status IN ('READY', 'INSUFFICIENT_DATA')),
    data_freshness          TEXT,
    source_snapshot         JSONB,
    key_evidence            JSONB,
    risk_factors            JSONB,
    disclaimer              TEXT NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_forecasts_inst_created ON forecasts (instrument_id, created_at DESC);

CREATE TABLE IF NOT EXISTS forecast_scenarios (
    id                  BIGSERIAL PRIMARY KEY,
    forecast_id         UUID NOT NULL REFERENCES forecasts(id) ON DELETE CASCADE,
    scenario_name       TEXT NOT NULL CHECK (scenario_name IN ('BULLISH', 'NEUTRAL', 'BEARISH')),
    probability_pct     NUMERIC(6, 2) NOT NULL,
    target_low          NUMERIC(18, 6),
    target_high         NUMERIC(18, 6),
    rationale           TEXT
);

CREATE TABLE IF NOT EXISTS prediction_outcomes (
    id                  BIGSERIAL PRIMARY KEY,
    forecast_id         UUID NOT NULL UNIQUE REFERENCES forecasts(id) ON DELETE CASCADE,
    actual_price        NUMERIC(18, 6) NOT NULL,
    actual_return_pct   NUMERIC(10, 4) NOT NULL,
    actual_direction    TEXT NOT NULL CHECK (actual_direction IN ('BULLISH', 'NEUTRAL', 'BEARISH')),
    abs_error_pct       NUMERIC(10, 4) NOT NULL,
    hit_range           BOOLEAN NOT NULL,
    brier_score         NUMERIC(10, 6),
    evaluated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS backtest_runs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    model_name          TEXT NOT NULL,
    horizon_days        INTEGER NOT NULL,
    start_date          DATE,
    end_date            DATE,
    transaction_cost_bps NUMERIC(8, 2) NOT NULL DEFAULT 10,
    slippage_bps        NUMERIC(8, 2) NOT NULL DEFAULT 5,
    metrics             JSONB NOT NULL,
    equity_curve        JSONB,
    benchmark_curve     JSONB,
    calibration         JSONB,
    notes               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 12. Data Centre Registry, Jobs, Quality, Usage & Import Tracking
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS data_source_registry (
    id                  BIGSERIAL PRIMARY KEY,
    provider_id         TEXT NOT NULL UNIQUE,
    display_name        TEXT NOT NULL,
    category            TEXT NOT NULL, -- MARKET_IN, MARKET_US_GLOBAL, MACRO, FILINGS, NEWS, HISTORICAL
    market_coverage     JSONB NOT NULL DEFAULT '[]'::jsonb,
    data_categories     JSONB NOT NULL DEFAULT '[]'::jsonb,
    auth_required       BOOLEAN NOT NULL DEFAULT TRUE,
    is_enabled          BOOLEAN NOT NULL DEFAULT FALSE,
    priority            INTEGER NOT NULL DEFAULT 50,
    fallback_provider   TEXT,
    connection_status   TEXT NOT NULL DEFAULT 'NOT CONFIGURED',
    auth_status         TEXT NOT NULL DEFAULT 'MISSING',
    licensing_class     TEXT NOT NULL,
    licensing_notes     TEXT,
    official_docs_url   TEXT,
    rate_limit_info     JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_success_at     TIMESTAMPTZ,
    last_failure_at     TIMESTAMPTZ,
    last_error          TEXT,
    historical_coverage TEXT,
    data_freshness      TEXT,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ingestion_jobs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id         TEXT NOT NULL,
    job_type            TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'DEAD_LETTER', 'SKIPPED')),
    records_received    INTEGER NOT NULL DEFAULT 0,
    records_accepted    INTEGER NOT NULL DEFAULT 0,
    records_rejected    INTEGER NOT NULL DEFAULT 0,
    attempt_count       INTEGER NOT NULL DEFAULT 0,
    error_message       TEXT,
    metadata            JSONB,
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS import_jobs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename            TEXT NOT NULL,
    file_format         TEXT NOT NULL,
    source_name         TEXT NOT NULL,
    license_note        TEXT,
    dataset_date        DATE,
    status              TEXT NOT NULL,
    total_rows          INTEGER NOT NULL DEFAULT 0,
    imported_rows       INTEGER NOT NULL DEFAULT 0,
    duplicate_rows      INTEGER NOT NULL DEFAULT 0,
    failed_rows         INTEGER NOT NULL DEFAULT 0,
    last_processed_row  INTEGER NOT NULL DEFAULT 0,
    mapping_config      JSONB,
    error_sample        JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS data_quality_logs (
    id                  BIGSERIAL PRIMARY KEY,
    provider_id         TEXT,
    instrument_id       BIGINT REFERENCES instruments(id) ON DELETE SET NULL,
    check_type          TEXT NOT NULL,
    severity            TEXT NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'ERROR', 'CRITICAL')),
    message             TEXT NOT NULL,
    details             JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS api_usage_logs (
    id                  BIGSERIAL PRIMARY KEY,
    provider_id         TEXT NOT NULL,
    endpoint            TEXT NOT NULL,
    method              TEXT NOT NULL DEFAULT 'GET',
    http_status         INTEGER,
    credits_used        NUMERIC(10, 4) NOT NULL DEFAULT 1,
    latency_ms          INTEGER,
    succeeded           BOOLEAN NOT NULL,
    error_message       TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_api_usage_provider_time ON api_usage_logs (provider_id, created_at DESC);

-- ------------------------------------------------------------------------------
-- 13. Watchlists, AI Analyst History & Audit Logs
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_watchlists (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name                TEXT NOT NULL,
    description         TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_watchlist_items (
    id                  BIGSERIAL PRIMARY KEY,
    watchlist_id        UUID NOT NULL REFERENCES user_watchlists(id) ON DELETE CASCADE,
    instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    notes               TEXT,
    added_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (watchlist_id, instrument_id)
);

CREATE TABLE IF NOT EXISTS user_chat_history (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id          TEXT NOT NULL,
    role                TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content             TEXT NOT NULL,
    model_id            TEXT,
    tool_calls          JSONB,
    citations           JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id                  BIGSERIAL PRIMARY KEY,
    user_id             UUID REFERENCES users(id) ON DELETE SET NULL,
    action              TEXT NOT NULL,
    resource_type       TEXT,
    resource_id         TEXT,
    details             JSONB,
    ip_address          TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
