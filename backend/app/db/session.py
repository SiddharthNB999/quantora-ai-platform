"""Database engine, session factory, and non-price reference metadata bootstrap.

IMPORTANT:
- NEVER seeds fabricated stock prices, historical candles, financials, news, or predictions.
- Seeds ONLY static structural reference metadata:
  1. Exchange definitions (NSE, BSE, NASDAQ, NYSE + global placeholders).
  2. Benchmark index symbol definitions (no values until a real provider returns them).
  3. Data source registry metadata for all 22 connectors (honest initial statuses).
"""

from __future__ import annotations

from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Base, DataSourceRegistry, Exchange, Instrument


_settings = get_settings()

if _settings.database_url.startswith("sqlite:///"):
    db_file = _settings.database_url.replace("sqlite:///", "", 1)
    if db_file and db_file != ":memory:":
        Path(db_file).parent.mkdir(parents=True, exist_ok=True)

connect_args = {"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    _settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)

if _settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


EXCHANGE_SEED = [
    {"code": "NSE", "name": "National Stock Exchange of India", "country": "IN", "currency": "INR", "timezone": "Asia/Kolkata", "regular_open": "09:15", "regular_close": "15:30", "is_supported": False, "support_notes": "Awaiting verified Breeze/authorized feed credentials or historical CSV import."},
    {"code": "BSE", "name": "Bombay Stock Exchange", "country": "IN", "currency": "INR", "timezone": "Asia/Kolkata", "regular_open": "09:15", "regular_close": "15:30", "is_supported": False, "support_notes": "Independent BSE connector implemented; Breeze does not substitute BSE coverage."},
    {"code": "NASDAQ", "name": "NASDAQ Stock Market", "country": "US", "currency": "USD", "timezone": "America/New_York", "regular_open": "09:30", "regular_close": "16:00", "is_supported": False, "support_notes": "Awaiting Alpaca (IEX-only free Basic), Twelve Data, or Alpha Vantage credentials."},
    {"code": "NYSE", "name": "New York Stock Exchange", "country": "US", "currency": "USD", "timezone": "America/New_York", "regular_open": "09:30", "regular_close": "16:00", "is_supported": False, "support_notes": "Awaiting Alpaca (IEX-only free Basic), Twelve Data, or Alpha Vantage credentials."},
    {"code": "FX", "name": "Global Foreign Exchange", "country": "GL", "currency": "USD", "timezone": "UTC", "regular_open": "00:00", "regular_close": "23:59", "is_supported": False, "support_notes": "Architecture ready; enable via Twelve Data / Alpha Vantage when configured."},
    {"code": "COMMODITY", "name": "Global Commodities", "country": "GL", "currency": "USD", "timezone": "UTC", "regular_open": None, "regular_close": None, "is_supported": False, "support_notes": "Architecture ready; awaiting licensed feed."},
    {"code": "BOND", "name": "Government Bonds & Yields", "country": "GL", "currency": "USD", "timezone": "UTC", "regular_open": None, "regular_close": None, "is_supported": False, "support_notes": "Treasury yields supported via FRED/RBI once configured."},
]

# Symbol definitions ONLY — zero fabricated prices!
BENCHMARK_INSTRUMENTS_SEED = [
    {"symbol": "NIFTY 50", "exchange_code": "NSE", "display_name": "NIFTY 50", "asset_type": "INDEX", "currency": "INR", "is_benchmark": True, "provider_symbols": {"breeze": "NIFTY", "nse": "NIFTY 50", "twelvedata": "NSEI"}},
    {"symbol": "SENSEX", "exchange_code": "BSE", "display_name": "S&P BSE SENSEX", "asset_type": "INDEX", "currency": "INR", "is_benchmark": True, "provider_symbols": {"bse": "SENSEX", "twelvedata": "BSESN"}},
    {"symbol": "BANKNIFTY", "exchange_code": "NSE", "display_name": "BANK NIFTY", "asset_type": "INDEX", "currency": "INR", "is_benchmark": True, "provider_symbols": {"breeze": "CNXBAN", "nse": "NIFTY BANK"}},
    {"symbol": "INDIAVIX", "exchange_code": "NSE", "display_name": "INDIA VIX", "asset_type": "INDEX", "currency": "INR", "is_benchmark": True, "provider_symbols": {"nse": "INDIA VIX"}},
    {"symbol": "SPX", "exchange_code": "NYSE", "display_name": "S&P 500", "asset_type": "INDEX", "currency": "USD", "is_benchmark": True, "provider_symbols": {"twelvedata": "SPX", "alpaca_etf_proxy": "SPY"}},
    {"symbol": "IXIC", "exchange_code": "NASDAQ", "display_name": "NASDAQ Composite", "asset_type": "INDEX", "currency": "USD", "is_benchmark": True, "provider_symbols": {"twelvedata": "IXIC", "alpaca_etf_proxy": "QQQ"}},
    {"symbol": "DJI", "exchange_code": "NYSE", "display_name": "Dow Jones Industrial Average", "asset_type": "INDEX", "currency": "USD", "is_benchmark": True, "provider_symbols": {"twelvedata": "DJI", "alpaca_etf_proxy": "DIA"}},
    {"symbol": "VIX", "exchange_code": "NYSE", "display_name": "CBOE Volatility Index (VIX)", "asset_type": "INDEX", "currency": "USD", "is_benchmark": True, "provider_symbols": {"fred": "VIXCLS", "twelvedata": "VIX"}},
    # Reference watchlist definitions (no prices until imported or fetched from real providers)
    {"symbol": "RELIANCE", "exchange_code": "NSE", "display_name": "Reliance Industries Ltd", "asset_type": "EQUITY", "currency": "INR", "is_benchmark": False, "provider_symbols": {"breeze": "RELIND", "nse": "RELIANCE", "twelvedata": "RELIANCE:NSE"}},
    {"symbol": "TCS", "exchange_code": "NSE", "display_name": "Tata Consultancy Services Ltd", "asset_type": "EQUITY", "currency": "INR", "is_benchmark": False, "provider_symbols": {"breeze": "TCS", "nse": "TCS", "twelvedata": "TCS:NSE"}},
    {"symbol": "HDFCBANK", "exchange_code": "NSE", "display_name": "HDFC Bank Ltd", "asset_type": "EQUITY", "currency": "INR", "is_benchmark": False, "provider_symbols": {"breeze": "HDFBAN", "nse": "HDFCBANK"}},
    {"symbol": "INFY", "exchange_code": "NSE", "display_name": "Infosys Ltd", "asset_type": "EQUITY", "currency": "INR", "is_benchmark": False, "provider_symbols": {"breeze": "INFTEC", "nse": "INFY"}},
    {"symbol": "AAPL", "exchange_code": "NASDAQ", "display_name": "Apple Inc.", "asset_type": "EQUITY", "currency": "USD", "is_benchmark": False, "provider_symbols": {"alpaca": "AAPL", "twelvedata": "AAPL", "alphavantage": "AAPL", "sec_cik": "0000320193"}},
    {"symbol": "MSFT", "exchange_code": "NASDAQ", "display_name": "Microsoft Corporation", "asset_type": "EQUITY", "currency": "USD", "is_benchmark": False, "provider_symbols": {"alpaca": "MSFT", "twelvedata": "MSFT", "alphavantage": "MSFT", "sec_cik": "0000789019"}},
    {"symbol": "NVDA", "exchange_code": "NASDAQ", "display_name": "NVIDIA Corporation", "asset_type": "EQUITY", "currency": "USD", "is_benchmark": False, "provider_symbols": {"alpaca": "NVDA", "twelvedata": "NVDA", "alphavantage": "NVDA", "sec_cik": "0001045810"}},
    {"symbol": "SPY", "exchange_code": "NYSE", "display_name": "SPDR S&P 500 ETF Trust", "asset_type": "ETF", "currency": "USD", "is_benchmark": False, "provider_symbols": {"alpaca": "SPY", "twelvedata": "SPY", "alphavantage": "SPY"}},
]


def init_db() -> None:
    """Create tables if absent and seed static structural reference metadata only."""
    Base.metadata.create_all(bind=engine)
    from app.connectors.registry import PROVIDER_DEFINITIONS

    with SessionLocal() as db:
        for ex in EXCHANGE_SEED:
            if not db.query(Exchange).filter_by(code=ex["code"]).first():
                db.add(Exchange(**ex))
        db.flush()

        for inst in BENCHMARK_INSTRUMENTS_SEED:
            exists = db.query(Instrument).filter_by(
                symbol=inst["symbol"],
                exchange_code=inst["exchange_code"],
            ).first()
            if not exists:
                db.add(Instrument(**inst))

        settings = get_settings()
        for meta in PROVIDER_DEFINITIONS:
            existing = db.query(DataSourceRegistry).filter_by(provider_id=meta["provider_id"]).first()
            if not existing:
                initial_status = meta["default_status"](settings)
                auth_status = meta["auth_status"](settings)
                db.add(DataSourceRegistry(
                    provider_id=meta["provider_id"],
                    display_name=meta["display_name"],
                    category=meta["category"],
                    market_coverage=meta["market_coverage"],
                    data_categories=meta["data_categories"],
                    auth_required=meta["auth_required"],
                    is_enabled=meta.get("default_enabled", False),
                    priority=meta.get("priority", 50),
                    fallback_provider=meta.get("fallback_provider"),
                    connection_status=initial_status,
                    auth_status=auth_status,
                    licensing_class=meta["licensing_class"],
                    licensing_notes=meta["licensing_notes"],
                    official_docs_url=meta["official_docs_url"],
                    rate_limit_info=meta.get("rate_limit_info", {}),
                    historical_coverage=meta.get("historical_coverage", "Unknown until connected"),
                    data_freshness="NEVER_FETCHED",
                ))
        db.commit()
