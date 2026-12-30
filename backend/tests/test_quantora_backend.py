"""Comprehensive automated test suite for QUANTORA AI backend.

STRICT ISOLATION:
Uses strictly temporary SQLite database files inside pytest tmp_path and explicitly
marked synthetic test fixtures — NEVER touches or contaminates production data.
"""

from __future__ import annotations

import io
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend app is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.calendars import (
    add_trading_days,
    floor_to_interval,
    get_market_session_status,
    is_trading_day,
    to_utc,
)
from app.core.security import decrypt_secret, encrypt_secret, hash_password, mask_secret, verify_password
from app.db.models import Base, DataSourceRegistry, HistoricalMarket5m, Instrument, LiveMarketTick, MarketRawArchive
from app.db.session import EXCHANGE_SEED, BENCHMARK_INSTRUMENTS_SEED, get_db
from app.connectors.registry import PROVIDER_DEFINITIONS, get_connector
from app.connectors.base import ProviderStatus
from app.quant.backtesting import run_walk_forward_backtest
from app.quant.forecasting import generate_forecast
from app.quant.fundamental import compute_fundamental_metrics
from app.quant.macro_sentiment import analyze_headline_sentiment
from app.quant.technical import compute_technical_analysis
from app.services.dual_storage import archive_completed_5m_windows, ingest_tick
from app.services.importer import execute_import, preview_dataset
from app.main import app


@pytest.fixture()
def test_db(tmp_path):
    """Isolated ephemeral SQLite database per test."""
    db_path = tmp_path / "test_quantora.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=eng)
    TestingSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with TestingSession() as db:
        from app.db.models import Exchange
        for ex in EXCHANGE_SEED:
            db.add(Exchange(**ex))
        db.flush()
        for inst in BENCHMARK_INSTRUMENTS_SEED:
            db.add(Instrument(**inst))
        for meta in PROVIDER_DEFINITIONS:
            db.add(DataSourceRegistry(
                provider_id=meta["provider_id"],
                display_name=meta["display_name"],
                category=meta["category"],
                market_coverage=meta["market_coverage"],
                data_categories=meta["data_categories"],
                auth_required=meta["auth_required"],
                is_enabled=False,
                priority=meta.get("priority", 50),
                connection_status=ProviderStatus.NOT_CONFIGURED.value,
                auth_status="MISSING",
                licensing_class=meta["licensing_class"],
            ))
        db.commit()
        yield db
    eng.dispose()


@pytest.fixture()
def client(test_db):
    def _override_db():
        yield test_db
    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _synthetic_ohlcv_bars(n: int = 120, seed: int = 7) -> list[dict]:
    """Synthetic fixture ONLY for unit tests — never mixed into production DB."""
    rng = np.random.default_rng(seed)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    price = 1000.0
    bars = []
    for i in range(n):
        ret = rng.normal(0.0005, 0.014)
        open_p = price
        close_p = max(10.0, price * (1.0 + ret))
        high_p = max(open_p, close_p) * (1.0 + abs(rng.normal(0, 0.005)))
        low_p = min(open_p, close_p) * (1.0 - abs(rng.normal(0, 0.005)))
        vol = float(rng.integers(50000, 200000))
        bars.append({
            "interval_start": (start + timedelta(days=i)).isoformat(),
            "open": round(open_p, 2),
            "high": round(high_p, 2),
            "low": round(low_p, 2),
            "close": round(close_p, 2),
            "volume": vol,
        })
        price = close_p
    return bars


# ------------------------------------------------------------------------------
# 1. Security & Auth Tests
# ------------------------------------------------------------------------------
def test_password_hashing_and_encryption():
    h = hash_password("StrongPass!2026")
    assert verify_password("StrongPass!2026", h)
    assert not verify_password("WrongPass!2026", h)
    ct = encrypt_secret("top-secret-api-key")
    assert "top-secret" not in ct
    assert decrypt_secret(ct) == "top-secret-api-key"
    assert mask_secret("ABCDEFGHIJ") == "AB******IJ"


def test_auth_flow_and_watchlist_isolation(client):
    r1 = client.post("/api/auth/register", json={"email": "alice@test.local", "password": "Password123!"})
    assert r1.status_code == 201
    token_a = r1.json()["access_token"]

    r2 = client.post("/api/auth/register", json={"email": "bob@test.local", "password": "Password123!"})
    assert r2.status_code == 201
    token_b = r2.json()["access_token"]

    # Unauthorized blocked
    assert client.get("/api/watchlists").status_code == 401

    # Alice creates watchlist
    wl = client.post("/api/watchlists", headers={"Authorization": f"Bearer {token_a}"}, json={"name": "India Bluechip"})
    assert wl.status_code == 201
    wl_id = wl.json()["id"]

    add = client.post(
        f"/api/watchlists/{wl_id}/items",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"symbol": "RELIANCE"},
    )
    assert add.status_code == 201

    # Bob cannot access or modify Alice's watchlist
    b_list = client.get("/api/watchlists", headers={"Authorization": f"Bearer {token_b}"})
    assert b_list.json()["watchlists"] == []
    b_add = client.post(
        f"/api/watchlists/{wl_id}/items",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"symbol": "TCS"},
    )
    assert b_add.status_code == 404


# ------------------------------------------------------------------------------
# 2. Exchange Calendar, Timezone & DST Handling
# ------------------------------------------------------------------------------
def test_exchange_calendars_and_dst():
    # Summer DST in US (July): EDT UTC-4 -> 14:00 UTC is 10:00 EDT (OPEN)
    summer_utc = datetime(2026, 7, 15, 14, 0, tzinfo=timezone.utc)
    us_summer = get_market_session_status("NASDAQ", summer_utc)
    assert us_summer["dst_active"] is True
    assert us_summer["session_status"] == "OPEN"

    # Winter standard time in US (Jan): EST UTC-5 -> 14:00 UTC is 09:00 EST (PRE_MARKET)
    winter_utc = datetime(2026, 1, 14, 14, 0, tzinfo=timezone.utc)
    us_winter = get_market_session_status("NASDAQ", winter_utc)
    assert us_winter["dst_active"] is False
    assert us_winter["session_status"] == "PRE_MARKET"

    # India IST UTC+05:30: 04:00 UTC is 09:30 IST (OPEN on weekday)
    in_open = get_market_session_status("NSE", datetime(2026, 7, 15, 4, 0, tzinfo=timezone.utc))
    assert in_open["dst_active"] is False
    assert in_open["session_status"] == "OPEN"

    # Republic Day holiday
    assert is_trading_day("NSE", date(2026, 1, 26)) is False
    next_td = add_trading_days("NSE", date(2026, 1, 23), 1)  # Fri -> skip Sat, Sun, Mon holiday -> Tue
    assert next_td == date(2026, 1, 27)

    # Naive IST timestamp converted correctly to UTC
    ist_dt = datetime(2026, 7, 15, 9, 15)
    assert to_utc(ist_dt, "Asia/Kolkata") == datetime(2026, 7, 15, 3, 45, tzinfo=timezone.utc)


def test_5m_boundary_flooring():
    dt = datetime(2026, 7, 15, 10, 14, 59, tzinfo=timezone.utc)
    assert floor_to_interval(dt, 300) == datetime(2026, 7, 15, 10, 10, 0, tzinfo=timezone.utc)
    dt2 = datetime(2026, 7, 15, 10, 15, 0, tzinfo=timezone.utc)
    assert floor_to_interval(dt2, 300) == datetime(2026, 7, 15, 10, 15, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------------------
# 3. Dual Dataset Architecture, Duplicates, Validation & Restart Recovery
# ------------------------------------------------------------------------------
def test_dual_storage_validation_dedup_archival_and_restart_recovery(test_db):
    inst = test_db.query(Instrument).filter_by(symbol="RELIANCE", exchange_code="NSE").first()
    # Invalid price rejected
    bad_p = ingest_tick(test_db, inst, "TEST_FEED", "WS", -100, 10, "2026-07-15T04:01:00Z")
    assert bad_p["accepted"] is False
    # Negative volume rejected
    bad_v = ingest_tick(test_db, inst, "TEST_FEED", "WS", 2900, -5, "2026-07-15T04:01:00Z")
    assert bad_v["accepted"] is False
    # Missing timestamp rejected
    bad_t = ingest_tick(test_db, inst, "TEST_FEED", "WS", 2900, 10, None)
    assert bad_t["accepted"] is False

    # Valid cumulative-volume ticks in completed 5m bucket (04:00–04:05 UTC)
    t1 = ingest_tick(test_db, inst, "TEST_FEED", "WS", 2900.0, 1000, "2026-07-15T04:01:00Z", volume_is_cumulative=True)
    t2 = ingest_tick(test_db, inst, "TEST_FEED", "WS", 2910.0, 1250, "2026-07-15T04:02:00Z", volume_is_cumulative=True)
    t3 = ingest_tick(test_db, inst, "TEST_FEED", "WS", 2895.0, 1600, "2026-07-15T04:04:00Z", volume_is_cumulative=True)
    assert t1["accepted"] and t2["accepted"] and t3["accepted"]

    # Duplicate tick suppressed
    dup = ingest_tick(test_db, inst, "TEST_FEED", "WS", 2900.0, 1000, "2026-07-15T04:01:00Z", volume_is_cumulative=True)
    assert dup["accepted"] is False and dup.get("duplicate") is True

    # Simulate server restart recovery at 04:12 UTC (retention=300s -> 04:00 bucket eligible for archival & prune)
    summary = archive_completed_5m_windows(
        test_db,
        now_utc=datetime(2026, 7, 15, 4, 12, 0, tzinfo=timezone.utc),
        retention_seconds=300,
    )
    assert summary["raw_ticks_archived"] == 3
    assert summary["bars_5m_archived"] == 1
    assert summary["live_ticks_pruned"] == 3

    # Verify Dataset B permanent archive intact even after rolling cache pruned
    assert test_db.query(LiveMarketTick).count() == 0
    assert test_db.query(MarketRawArchive).count() == 3
    bar = test_db.query(HistoricalMarket5m).filter_by(instrument_id=inst.id).first()
    assert bar is not None
    assert bar.open == 2900.0
    assert bar.high == 2910.0
    assert bar.low == 2895.0
    assert bar.close == 2895.0
    # Cumulative volume delta: (1250-1000) + (1600-1250) = 600 (NOT 3850!)
    assert bar.volume == 600.0
    assert bar.observation_count == 3


# ------------------------------------------------------------------------------
# 4. Historical Importer (CSV, JSON, Parquet)
# ------------------------------------------------------------------------------
def test_historical_importer_csv_and_parquet_and_dedup(test_db):
    csv_bytes = (
        "Date,Open,High,Low,Close,Volume\n"
        "2026-01-02,100,105,99,104,10000\n"
        "2026-01-03,104,108,103,107,12000\n"
        "2026-01-04,-5,10,5,8,1000\n"  # Invalid row
    ).encode("utf-8")

    prev = preview_dataset(csv_bytes, "sample.csv")
    assert prev["total_rows"] == 3

    res1 = execute_import(test_db, csv_bytes, "sample.csv", "AAPL", "NASDAQ", "KAGGLE_TEST", "1d")
    assert res1["imported_rows"] == 2
    assert res1["failed_rows"] == 1
    assert res1["duplicate_rows"] == 0

    # Re-importing detects duplicates cleanly
    res2 = execute_import(test_db, csv_bytes, "sample.csv", "AAPL", "NASDAQ", "KAGGLE_TEST", "1d")
    assert res2["imported_rows"] == 0
    assert res2["duplicate_rows"] == 2

    # Parquet support
    df = pd.DataFrame([
        {"date": "2026-01-05", "open": 107, "high": 110, "low": 106, "close": 109, "volume": 15000},
    ])
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    res_pq = execute_import(test_db, buf.getvalue(), "sample.parquet", "AAPL", "NASDAQ", "KAGGLE_PQ", "1d")
    assert res_pq["imported_rows"] == 1


# ------------------------------------------------------------------------------
# 5. Technical, Fundamental, Sentiment, Forecasting & Backtesting
# ------------------------------------------------------------------------------
def test_quantitative_engines():
    # Insufficient data guard
    assert compute_technical_analysis([])["status"] == "INSUFFICIENT_DATA"
    assert generate_forecast(_synthetic_ohlcv_bars(20), "NASDAQ")["status"] == "INSUFFICIENT_DATA"

    bars = _synthetic_ohlcv_bars(140)
    tech = compute_technical_analysis(bars, "1d")
    assert tech["status"] == "READY"
    assert 0 <= tech["indicators"]["rsi_14"] <= 100
    assert tech["indicators"]["sma_20"] is not None
    assert tech["indicators"]["bollinger_upper"] > tech["indicators"]["bollinger_lower"]

    fc = generate_forecast(bars, "NASDAQ", horizon_code="3TD", model_name="ensemble")
    assert fc["status"] == "READY"
    total_prob = fc["bullish_probability"] + fc["neutral_probability"] + fc["bearish_probability"]
    assert abs(total_prob - 100.0) < 1e-6
    assert fc["forecast_low"] < fc["forecast_high"]

    bt = run_walk_forward_backtest(bars, horizon_days=1, transaction_cost_bps=10, slippage_bps=5)
    assert bt["status"] == "COMPLETED"
    assert bt["metrics"]["test_steps"] > 0
    assert 0.0 <= bt["metrics"]["brier_score"] <= 1.0

    fund = compute_fundamental_metrics(
        {"revenue": 120, "net_income": 24, "ebit": 30, "eps": 12, "total_assets": 200, "total_debt": 50, "shareholders_equity": 100, "book_value_per_share": 50, "dividend_per_share": 3},
        {"revenue": 100, "net_income": 20},
        current_price=240,
    )
    assert fund["metrics"]["revenue_growth_pct"] == 20.0
    assert fund["metrics"]["pe_ratio"] == 20.0
    assert fund["metrics"]["roe_pct"] == 24.0

    sent = analyze_headline_sentiment([{"title": "Company beats earnings with record profit growth"}])
    assert sent["distribution"]["positive_tone"] == 1


# ------------------------------------------------------------------------------
# 6. Provider Guards, Quota Exhaustion & Secret Masking
# ------------------------------------------------------------------------------
def test_provider_guards_and_no_secret_leak(client, test_db):
    provs = client.get("/api/providers")
    assert provs.status_code == 200
    data = provs.json()
    assert data["count"] == 22

    # Quota check on Alpha Vantage
    av = get_connector("alphavantage")
    for _ in range(av.daily_limit):
        av.log_usage(test_db, "/query", credits_used=1.0, succeeded=True)
    allowed, info = av.check_quota(test_db)
    assert allowed is False
    assert info["daily_used"] == av.daily_limit

    # Ensure Yahoo Finance refuses live automated pipeline
    yf_res = client.post("/api/providers/yahoo_finance/test")
    assert yf_res.status_code == 200
    assert yf_res.json()["status"] == "LICENSE RESTRICTED"

    # Setup endpoint returns booleans only — never raw secrets
    setup = client.get("/api/setup/status").json()
    for v in setup["env_secret_flags"].values():
        assert isinstance(v, bool)

    # Analyst reports all 16 tools honestly
    tools = client.get("/api/analyst/tools").json()
    assert len(tools["tools"]) == 16

    chat = client.post("/api/analyst/chat", json={"message": "What is NIFTY 50?"}).json()
    assert chat["status"] == "GEMINI_NOT_CONFIGURED"
    assert chat["model_id"] == "gemini-3.5-flash"
