"""Main REST API router for QUANTORA AI."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.connectors.registry import get_connector
from app.core.calendars import get_market_session_status
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    encrypt_secret,
    extract_bearer_token,
    hash_password,
    verify_password,
)
from app.db.models import (
    ApiUsageLog,
    AuditLog,
    BacktestRun,
    CompanyFiling,
    DataQualityLog,
    DataSourceRegistry,
    EconomicIndicator,
    Exchange,
    Forecast,
    GlobalEvent,
    HistoricalMarket5m,
    HistoricalMarketDaily,
    ImportJob,
    IngestionJob,
    Instrument,
    MarketPrice,
    NewsArticle,
    PredictionOutcome,
    User,
    UserChatHistory,
    UserProfile,
    UserWatchlist,
    UserWatchlistItem,
)
from app.db.session import get_db
from app.services.dual_storage import (
    archive_completed_5m_windows,
    get_dual_storage_summary,
    ingest_tick,
)
from app.services.gemini_service import run_gemini_chat
from app.services.gemini_tools import (
    GEMINI_TOOL_DECLARATIONS,
    TOOL_REGISTRY,
    tool_get_company_fundamentals,
    tool_get_historical_prices,
    tool_get_latest_market_data,
    tool_run_backtest,
    tool_run_forecast,
    tool_run_technical_analysis,
)
from app.services.importer import execute_import, preview_dataset


router = APIRouter(prefix="/api")


# ------------------------------------------------------------------------------
# Auth Dependencies & Schemas
# ------------------------------------------------------------------------------
def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = extract_bearer_token(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Authorization Bearer token.")
    claims = decode_access_token(token)
    user = db.query(User).filter_by(id=claims["sub"]).first()
    if not user and claims.get("auth_source") == "supabase":
        # Auto-provision local shadow profile for verified Supabase Auth user
        user = User(id=claims["sub"], email=claims.get("email") or f"{claims['sub']}@supabase.local", role="user")
        db.add(user)
        db.add(UserProfile(user_id=user.id, display_name=claims.get("email", "User").split("@")[0]))
        db.commit()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive.")
    return user


class AuthRegisterIn(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: Optional[str] = None


class AuthLoginIn(BaseModel):
    email: str
    password: str


class TickIn(BaseModel):
    symbol: str
    exchange: str = "NSE"
    provider: str
    feed_type: str = "MANUAL_INGEST"
    price: float
    volume: float = 0.0
    volume_is_cumulative: bool = False
    observed_at: str
    currency: Optional[str] = None
    delay_label: str = "UNKNOWN"


class ProviderConfigIn(BaseModel):
    is_enabled: Optional[bool] = None
    priority: Optional[int] = None
    fallback_provider: Optional[str] = None
    credentials_note: Optional[str] = None


class ForecastIn(BaseModel):
    symbol: str
    exchange: Optional[str] = None
    horizon_code: str = "1TD"
    custom_days: Optional[int] = None
    model_name: str = "ensemble"


class BacktestIn(BaseModel):
    symbol: str
    exchange: Optional[str] = None
    horizon_days: int = 1
    transaction_cost_bps: float = 10.0
    slippage_bps: float = 5.0


class WatchlistIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None


class WatchlistItemIn(BaseModel):
    symbol: str
    exchange: Optional[str] = None
    notes: Optional[str] = None


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = "default"
    explanation_mode: str = "SIMPLE"


class ProfileUpdateIn(BaseModel):
    display_name: Optional[str] = None
    preferred_currency: Optional[str] = None
    explanation_mode: Optional[str] = None
    theme: Optional[str] = None
    setup_completed: Optional[bool] = None


# ------------------------------------------------------------------------------
# Health & System Status
# ------------------------------------------------------------------------------
@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "database_dialect": "postgresql" if settings.is_postgres else "sqlite",
        "gemini_model_id": settings.gemini_model_id,
        "gemini_configured": bool(settings.gemini_api_key),
        "providers_registered": db.query(DataSourceRegistry).count(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/calendars")
def calendars() -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "exchanges": [get_market_session_status(ex, now) for ex in ("NSE", "BSE", "NASDAQ", "NYSE")],
        "disclosure": "Holiday calendars reflect published major dates; verify annual exchange circulars.",
    }


# ------------------------------------------------------------------------------
# Auth Endpoints
# ------------------------------------------------------------------------------
@router.post("/auth/register", status_code=201)
def register(payload: AuthRegisterIn, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email address required.")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="Email is already registered.")
    user = User(email=email, password_hash=hash_password(payload.password), role="user")
    db.add(user)
    db.flush()
    db.add(UserProfile(user_id=user.id, display_name=payload.display_name or email.split("@")[0]))
    db.add(AuditLog(user_id=user.id, action="USER_REGISTER", resource_type="user", resource_id=user.id, ip_address=request.client.host if request.client else None))
    db.commit()
    token = create_access_token(user.id, user.email, user.role)
    return {"access_token": token, "token_type": "bearer", "user": {"id": user.id, "email": user.email, "role": user.role}}


@router.post("/auth/login")
def login(payload: AuthLoginIn, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = payload.email.strip().lower()
    user = db.query(User).filter_by(email=email).first()
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    db.add(AuditLog(user_id=user.id, action="USER_LOGIN", resource_type="user", resource_id=user.id, ip_address=request.client.host if request.client else None))
    db.commit()
    token = create_access_token(user.id, user.email, user.role)
    return {"access_token": token, "token_type": "bearer", "user": {"id": user.id, "email": user.email, "role": user.role}}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = db.query(UserProfile).filter_by(user_id=user.id).first()
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "profile": {
            "display_name": profile.display_name if profile else None,
            "preferred_currency": profile.preferred_currency if profile else "INR",
            "explanation_mode": profile.explanation_mode if profile else "SIMPLE",
            "theme": profile.theme if profile else "dark",
            "setup_completed": profile.setup_completed if profile else False,
        },
    }


@router.patch("/settings/profile")
def update_profile(payload: ProfileUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = db.query(UserProfile).filter_by(user_id=user.id).first()
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
    if payload.display_name is not None:
        profile.display_name = payload.display_name[:120]
    if payload.preferred_currency in ("INR", "USD"):
        profile.preferred_currency = payload.preferred_currency
    if payload.explanation_mode in ("SIMPLE", "ADVANCED"):
        profile.explanation_mode = payload.explanation_mode
    if payload.theme in ("dark", "light"):
        profile.theme = payload.theme
    if payload.setup_completed is not None:
        profile.setup_completed = payload.setup_completed
    db.commit()
    return {"status": "UPDATED", "user_id": user.id}


# ------------------------------------------------------------------------------
# Dashboard
# ------------------------------------------------------------------------------
@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    benchmarks = db.query(Instrument).filter_by(is_benchmark=True).order_by(Instrument.id.asc()).all()
    indices_payload = []
    for inst in benchmarks:
        latest = tool_get_latest_market_data(db, inst.symbol, inst.exchange_code)
        session = get_market_session_status(inst.exchange_code, now)
        indices_payload.append({
            "symbol": inst.symbol,
            "display_name": inst.display_name,
            "exchange": inst.exchange_code,
            "currency": inst.currency,
            "has_data": latest.get("status") == "OK",
            "price": latest.get("price"),
            "provider": latest.get("provider"),
            "delay_label": latest.get("delay_label", "NO_SOURCE_CONNECTED"),
            "observed_at": latest.get("observed_at"),
            "freshness": latest.get("freshness", "NO_DATA"),
            "market_status": session["session_status"],
        })

    providers = db.query(DataSourceRegistry).all()
    status_counts: dict[str, int] = {}
    for p in providers:
        status_counts[p.connection_status] = status_counts.get(p.connection_status, 0) + 1

    latest_news = db.query(NewsArticle).order_by(NewsArticle.published_at.desc()).limit(6).all()
    latest_macro = db.query(EconomicIndicator).order_by(EconomicIndicator.observation_date.desc()).limit(6).all()
    return {
        "indices": indices_payload,
        "exchanges": [get_market_session_status(ex, now) for ex in ("NSE", "BSE", "NASDAQ", "NYSE")],
        "provider_status_counts": status_counts,
        "dual_storage": get_dual_storage_summary(db),
        "recent_news": [
            {
                "id": n.id,
                "title": n.title,
                "source_name": n.source_name,
                "source_url": n.source_url,
                "category": n.category,
                "published_at": n.published_at.isoformat() if n.published_at else None,
                "verification_status": n.verification_status,
            }
            for n in latest_news
        ],
        "recent_macro": [
            {
                "series_id": m.series_id,
                "title": m.title,
                "country": m.country,
                "value": m.value,
                "unit": m.unit,
                "observation_date": m.observation_date.isoformat(),
                "provider": m.provider,
            }
            for m in latest_macro
        ],
        "forecast_count": db.query(Forecast).count(),
        "backtest_count": db.query(BacktestRun).count(),
        "disclosure": "Blank/INSUFFICIENT DATA indices indicate no legitimate market feed or import is connected for that symbol yet. Zero fabricated prices are displayed.",
    }


# ------------------------------------------------------------------------------
# Instruments & Analysis
# ------------------------------------------------------------------------------
@router.get("/instruments")
def list_instruments(q: str = "", exchange: Optional[str] = None, asset_type: Optional[str] = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    query = db.query(Instrument)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter((Instrument.symbol.ilike(like)) | (Instrument.display_name.ilike(like)))
    if exchange:
        query = query.filter_by(exchange_code=exchange.upper())
    if asset_type:
        query = query.filter_by(asset_type=asset_type.upper())
    rows = query.order_by(Instrument.is_benchmark.desc(), Instrument.symbol.asc()).all()
    items = []
    for r in rows:
        mp = db.query(MarketPrice).filter_by(instrument_id=r.id).order_by(MarketPrice.observed_at.desc()).first()
        bars_count = db.query(HistoricalMarketDaily).filter_by(instrument_id=r.id).count()
        items.append({
            "id": r.id,
            "symbol": r.symbol,
            "exchange": r.exchange_code,
            "display_name": r.display_name,
            "asset_type": r.asset_type,
            "currency": r.currency,
            "is_benchmark": r.is_benchmark,
            "latest_price": mp.price if mp else None,
            "provider": mp.provider if mp else None,
            "delay_label": mp.delay_label if mp else None,
            "observed_at": mp.observed_at.isoformat() if mp else None,
            "historical_daily_bars": bars_count,
        })
    return {"count": len(items), "instruments": items}


@router.get("/instruments/{symbol}/prices")
def instrument_prices(symbol: str, timeframe: str = "1d", limit: int = 200, exchange: Optional[str] = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_get_historical_prices(db, symbol, timeframe=timeframe, limit=limit, exchange=exchange)


@router.get("/instruments/{symbol}/technicals")
def instrument_technicals(symbol: str, timeframe: str = "1d", exchange: Optional[str] = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_run_technical_analysis(db, symbol, timeframe=timeframe, exchange=exchange)


@router.get("/instruments/{symbol}/fundamentals")
def instrument_fundamentals(symbol: str, exchange: Optional[str] = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_get_company_fundamentals(db, symbol, exchange=exchange)


@router.get("/instruments/{symbol}/filings")
def instrument_filings(symbol: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return TOOL_REGISTRY["get_company_filings"](db, symbol=symbol)


# ------------------------------------------------------------------------------
# Data Centre & All 22 Providers
# ------------------------------------------------------------------------------
@router.get("/providers")
def list_providers(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(DataSourceRegistry).order_by(DataSourceRegistry.category.asc(), DataSourceRegistry.priority.asc()).all()
    day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    payload = []
    for r in rows:
        used_today = db.query(func.coalesce(func.sum(ApiUsageLog.credits_used), 0.0)).filter(
            ApiUsageLog.provider_id == r.provider_id,
            ApiUsageLog.created_at >= day_start,
        ).scalar() or 0.0
        payload.append({
            "provider_id": r.provider_id,
            "display_name": r.display_name,
            "category": r.category,
            "market_coverage": r.market_coverage,
            "data_categories": r.data_categories,
            "auth_required": r.auth_required,
            "is_enabled": r.is_enabled,
            "priority": r.priority,
            "fallback_provider": r.fallback_provider,
            "connection_status": r.connection_status,
            "auth_status": r.auth_status,
            "licensing_class": r.licensing_class,
            "licensing_notes": r.licensing_notes,
            "official_docs_url": r.official_docs_url,
            "rate_limit_info": r.rate_limit_info,
            "credits_used_today": round(float(used_today), 2),
            "last_success_at": r.last_success_at.isoformat() if r.last_success_at else None,
            "last_failure_at": r.last_failure_at.isoformat() if r.last_failure_at else None,
            "last_error": r.last_error,
            "historical_coverage": r.historical_coverage,
            "data_freshness": r.data_freshness,
        })
    return {"count": len(payload), "providers": payload}


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        connector = get_connector(provider_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")
    result = await connector.test_connection(db)
    connector.update_registry_status(db, result)
    return {
        "provider_id": result.provider_id,
        "ok": result.ok,
        "status": result.status.value,
        "message": result.message,
        "http_status": result.http_status,
        "delay_label": result.delay_label,
        "source_timestamp": result.source_timestamp,
        "collected_at": result.collected_at,
        "sample_count": len(result.records),
        "sample_records": result.records[:5],
        "details": result.details,
    }


@router.patch("/providers/{provider_id}/config")
def update_provider_config(provider_id: str, payload: ProviderConfigIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.query(DataSourceRegistry).filter_by(provider_id=provider_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Provider not found.")
    if payload.is_enabled is not None:
        row.is_enabled = payload.is_enabled
    if payload.priority is not None:
        row.priority = max(1, min(100, payload.priority))
    if payload.fallback_provider is not None:
        row.fallback_provider = payload.fallback_provider or None
    if payload.credentials_note:
        # Store encrypted note ONLY — real API keys belong in server-side env vars
        row.encrypted_config = encrypt_secret(payload.credentials_note)
    db.commit()
    return {"status": "UPDATED", "provider_id": provider_id, "is_enabled": row.is_enabled, "priority": row.priority}


@router.get("/usage/summary")
def usage_summary(db: Session = Depends(get_db)) -> dict[str, Any]:
    day_start = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = db.query(ApiUsageLog).filter(ApiUsageLog.created_at >= day_start).order_by(ApiUsageLog.created_at.desc()).limit(100).all()
    by_provider: dict[str, dict[str, Any]] = {}
    for r in rows:
        entry = by_provider.setdefault(r.provider_id, {"calls": 0, "credits": 0.0, "failures": 0})
        entry["calls"] += 1
        entry["credits"] = round(entry["credits"] + r.credits_used, 2)
        if not r.succeeded:
            entry["failures"] += 1
    return {
        "window_hours": 24,
        "total_calls": len(rows),
        "by_provider": by_provider,
        "recent_logs": [
            {
                "provider_id": r.provider_id,
                "endpoint": r.endpoint,
                "http_status": r.http_status,
                "credits_used": r.credits_used,
                "latency_ms": r.latency_ms,
                "succeeded": r.succeeded,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows[:25]
        ],
    }


# ------------------------------------------------------------------------------
# Dual Dataset Storage & Ingestion
# ------------------------------------------------------------------------------
@router.get("/storage/status")
def storage_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    summary = get_dual_storage_summary(db)
    recent_5m = db.query(HistoricalMarket5m).order_by(HistoricalMarket5m.interval_start.desc()).limit(10).all()
    return {
        **summary,
        "recent_archived_5m_bars": [
            {
                "instrument_id": b.instrument_id,
                "provider": b.provider,
                "interval_start": b.interval_start.isoformat(),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "observation_count": b.observation_count,
            }
            for b in recent_5m
        ],
    }


@router.post("/storage/archive")
def trigger_archive(db: Session = Depends(get_db)) -> dict[str, Any]:
    return archive_completed_5m_windows(db)


@router.post("/ingestion/tick")
def ingest_single_tick(payload: TickIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    inst = db.query(Instrument).filter_by(symbol=payload.symbol.upper().strip(), exchange_code=payload.exchange.upper().strip()).first()
    if not inst:
        inst = Instrument(
            symbol=payload.symbol.upper().strip(),
            exchange_code=payload.exchange.upper().strip(),
            display_name=payload.symbol.upper().strip(),
            asset_type="EQUITY",
            currency=payload.currency or ("INR" if payload.exchange.upper() in ("NSE", "BSE") else "USD"),
        )
        db.add(inst)
        db.flush()
    return ingest_tick(
        db=db,
        instrument=inst,
        provider=payload.provider,
        feed_type=payload.feed_type,
        raw_price=payload.price,
        raw_volume=payload.volume,
        raw_timestamp=payload.observed_at,
        currency=payload.currency,
        volume_is_cumulative=payload.volume_is_cumulative,
        delay_label=payload.delay_label,
    )


@router.get("/ingestion/jobs")
def list_ingestion_jobs(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(IngestionJob).order_by(IngestionJob.created_at.desc()).limit(50).all()
    return {
        "jobs": [
            {
                "id": j.id,
                "provider_id": j.provider_id,
                "job_type": j.job_type,
                "status": j.status,
                "records_received": j.records_received,
                "records_accepted": j.records_accepted,
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat(),
            }
            for j in rows
        ]
    }


@router.get("/quality/logs")
def list_quality_logs(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(DataQualityLog).order_by(DataQualityLog.created_at.desc()).limit(50).all()
    return {
        "logs": [
            {
                "id": r.id,
                "provider_id": r.provider_id,
                "check_type": r.check_type,
                "severity": r.severity,
                "message": r.message,
                "details": r.details,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


# ------------------------------------------------------------------------------
# Historical Dataset Importer (CSV / JSON / Parquet)
# ------------------------------------------------------------------------------
@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Upload exceeds 50 MB limit.")
    try:
        return preview_dataset(content, file.filename or "upload.csv")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Preview failed: {exc}")


@router.post("/import/execute")
async def import_execute(
    file: UploadFile = File(...),
    symbol: str = Form(...),
    exchange_code: str = Form("NSE"),
    source_name: str = Form("MANUAL_CSV"),
    interval: str = Form("1d"),
    currency: Optional[str] = Form(None),
    source_timezone: Optional[str] = Form(None),
    license_note: Optional[str] = Form(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Upload exceeds 50 MB limit.")
    try:
        return execute_import(
            db=db,
            content=content,
            filename=file.filename or "upload.csv",
            symbol=symbol,
            exchange_code=exchange_code,
            source_name=source_name,
            interval=interval,
            currency=currency,
            source_timezone=source_timezone,
            license_note=license_note,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Import failed: {exc}")


@router.get("/import/history")
def import_history(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(ImportJob).order_by(ImportJob.created_at.desc()).limit(30).all()
    return {
        "imports": [
            {
                "id": r.id,
                "filename": r.filename,
                "file_format": r.file_format,
                "source_name": r.source_name,
                "license_note": r.license_note,
                "status": r.status,
                "total_rows": r.total_rows,
                "imported_rows": r.imported_rows,
                "duplicate_rows": r.duplicate_rows,
                "failed_rows": r.failed_rows,
                "error_sample": r.error_sample,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


# ------------------------------------------------------------------------------
# Macroeconomics, News & Global Events
# ------------------------------------------------------------------------------
@router.get("/economics")
def get_economics(country: Optional[str] = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    return TOOL_REGISTRY["get_economic_indicators"](db, country=country, limit=100)


@router.get("/news")
def get_news(q: str = "", limit: int = 30, db: Session = Depends(get_db)) -> dict[str, Any]:
    return TOOL_REGISTRY["get_company_news"](db, query=q, limit=limit)


@router.get("/events")
def get_events(category: Optional[str] = None, limit: int = 30, db: Session = Depends(get_db)) -> dict[str, Any]:
    return TOOL_REGISTRY["search_global_events"](db, category=category, limit=limit)


@router.get("/sentiment")
def get_sentiment(q: str = "", db: Session = Depends(get_db)) -> dict[str, Any]:
    return TOOL_REGISTRY["analyze_news_sentiment"](db, query=q)


@router.get("/filings")
def get_filings(symbol: Optional[str] = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    return TOOL_REGISTRY["get_company_filings"](db, symbol=symbol)


# ------------------------------------------------------------------------------
# Probabilistic Forecasting, History & Backtesting
# ------------------------------------------------------------------------------
@router.post("/forecasts/generate")
def create_forecast(payload: ForecastIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_run_forecast(
        db=db,
        symbol=payload.symbol,
        horizon_code=payload.horizon_code,
        model_name=payload.model_name,
        custom_days=payload.custom_days,
        exchange=payload.exchange,
        persist=True,
    )


@router.get("/forecasts")
def list_forecasts(limit: int = 30, db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(Forecast).order_by(Forecast.created_at.desc()).limit(limit).all()
    items = []
    for f in rows:
        inst = db.query(Instrument).filter_by(id=f.instrument_id).first()
        outcome = db.query(PredictionOutcome).filter_by(forecast_id=f.id).first()
        items.append({
            "id": f.id,
            "symbol": inst.symbol if inst else str(f.instrument_id),
            "exchange": inst.exchange_code if inst else None,
            "model_version_label": f.model_version_label,
            "horizon_code": f.horizon_code,
            "target_date": f.target_date.isoformat() if f.target_date else None,
            "starting_price": f.starting_price,
            "expected_return_pct": f.expected_return_pct,
            "bullish_probability": f.bullish_probability,
            "neutral_probability": f.neutral_probability,
            "bearish_probability": f.bearish_probability,
            "forecast_low": f.forecast_low,
            "forecast_high": f.forecast_high,
            "volatility_estimate": f.volatility_estimate,
            "status": f.status,
            "data_freshness": f.data_freshness,
            "created_at": f.created_at.isoformat(),
            "outcome": {
                "actual_price": outcome.actual_price,
                "actual_return_pct": outcome.actual_return_pct,
                "actual_direction": outcome.actual_direction,
                "abs_error_pct": outcome.abs_error_pct,
                "hit_range": outcome.hit_range,
                "brier_score": outcome.brier_score,
            } if outcome else None,
        })
    return {
        "count": len(items),
        "accuracy_summary": TOOL_REGISTRY["get_prediction_accuracy"](db),
        "forecasts": items,
    }


@router.post("/backtests/run")
def run_backtest(payload: BacktestIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    return tool_run_backtest(
        db=db,
        symbol=payload.symbol,
        horizon_days=payload.horizon_days,
        transaction_cost_bps=payload.transaction_cost_bps,
        slippage_bps=payload.slippage_bps,
        exchange=payload.exchange,
        persist=True,
    )


@router.get("/backtests")
def list_backtests(limit: int = 20, db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(BacktestRun).order_by(BacktestRun.created_at.desc()).limit(limit).all()
    out = []
    for r in rows:
        inst = db.query(Instrument).filter_by(id=r.instrument_id).first()
        out.append({
            "id": r.id,
            "symbol": inst.symbol if inst else str(r.instrument_id),
            "model_name": r.model_name,
            "horizon_days": r.horizon_days,
            "start_date": r.start_date.isoformat() if r.start_date else None,
            "end_date": r.end_date.isoformat() if r.end_date else None,
            "transaction_cost_bps": r.transaction_cost_bps,
            "slippage_bps": r.slippage_bps,
            "metrics": r.metrics,
            "calibration": r.calibration,
            "equity_curve": r.equity_curve,
            "benchmark_curve": r.benchmark_curve,
            "created_at": r.created_at.isoformat(),
        })
    return {"count": len(out), "backtests": out}


# ------------------------------------------------------------------------------
# Watchlists (Authenticated User-Owned)
# ------------------------------------------------------------------------------
@router.get("/watchlists")
def list_watchlists(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    wls = db.query(UserWatchlist).filter_by(user_id=user.id).all()
    out = []
    for w in wls:
        items = db.query(UserWatchlistItem).filter_by(watchlist_id=w.id).all()
        item_list = []
        for it in items:
            inst = db.query(Instrument).filter_by(id=it.instrument_id).first()
            if inst:
                latest = tool_get_latest_market_data(db, inst.symbol, inst.exchange_code)
                item_list.append({
                    "id": it.id,
                    "symbol": inst.symbol,
                    "exchange": inst.exchange_code,
                    "display_name": inst.display_name,
                    "notes": it.notes,
                    "price": latest.get("price"),
                    "freshness": latest.get("freshness"),
                })
        out.append({"id": w.id, "name": w.name, "description": w.description, "items": item_list})
    return {"watchlists": out}


@router.post("/watchlists", status_code=201)
def create_watchlist(payload: WatchlistIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    wl = UserWatchlist(user_id=user.id, name=payload.name.strip(), description=payload.description)
    db.add(wl)
    db.commit()
    return {"id": wl.id, "name": wl.name}


@router.post("/watchlists/{watchlist_id}/items", status_code=201)
def add_watchlist_item(watchlist_id: str, payload: WatchlistItemIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    wl = db.query(UserWatchlist).filter_by(id=watchlist_id, user_id=user.id).first()
    if not wl:
        raise HTTPException(status_code=404, detail="Watchlist not found.")
    inst = db.query(Instrument).filter(func.upper(Instrument.symbol) == payload.symbol.upper().strip()).first()
    if not inst:
        raise HTTPException(status_code=404, detail=f"Instrument '{payload.symbol}' not found.")
    exists = db.query(UserWatchlistItem).filter_by(watchlist_id=wl.id, instrument_id=inst.id).first()
    if exists:
        return {"status": "ALREADY_EXISTS", "id": exists.id}
    item = UserWatchlistItem(watchlist_id=wl.id, instrument_id=inst.id, notes=payload.notes)
    db.add(item)
    db.commit()
    return {"status": "ADDED", "id": item.id, "symbol": inst.symbol}


@router.delete("/watchlists/{watchlist_id}/items/{item_id}")
def delete_watchlist_item(watchlist_id: str, item_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    wl = db.query(UserWatchlist).filter_by(id=watchlist_id, user_id=user.id).first()
    if not wl:
        raise HTTPException(status_code=404, detail="Watchlist not found.")
    item = db.query(UserWatchlistItem).filter_by(id=item_id, watchlist_id=wl.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    db.delete(item)
    db.commit()
    return {"status": "DELETED"}


# ------------------------------------------------------------------------------
# AI Analyst & Direct Tool Execution
# ------------------------------------------------------------------------------
@router.get("/analyst/tools")
def list_analyst_tools() -> dict[str, Any]:
    settings = get_settings()
    return {
        "gemini_model_id": settings.gemini_model_id,
        "gemini_configured": bool(settings.gemini_api_key),
        "tools": GEMINI_TOOL_DECLARATIONS,
    }


@router.post("/analyst/tools/{tool_name}")
def execute_analyst_tool(tool_name: str, args: dict[str, Any] = {}, db: Session = Depends(get_db)) -> dict[str, Any]:
    fn = TOOL_REGISTRY.get(tool_name)
    if not fn:
        raise HTTPException(status_code=404, detail=f"Unknown tool: {tool_name}")
    try:
        return {"tool": tool_name, "result": fn(db, **args)}
    except TypeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid tool arguments: {exc}")


@router.post("/analyst/chat")
async def analyst_chat(payload: ChatIn, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    result = await run_gemini_chat(db, payload.message, explanation_mode=payload.explanation_mode)
    # Persist chat history ONLY if authenticated user token is attached
    token = extract_bearer_token(request)
    if token:
        try:
            claims = decode_access_token(token)
            uid = claims["sub"]
            if db.query(User).filter_by(id=uid).first():
                db.add(UserChatHistory(user_id=uid, session_id=payload.session_id, role="user", content=payload.message))
                db.add(UserChatHistory(
                    user_id=uid,
                    session_id=payload.session_id,
                    role="assistant",
                    content=result.get("reply", ""),
                    model_id=result.get("model_id"),
                    tool_calls=result.get("tool_calls"),
                    citations=result.get("citations"),
                ))
                db.commit()
        except Exception:
            pass
    return result


# ------------------------------------------------------------------------------
# First-Time Setup Wizard Status
# ------------------------------------------------------------------------------
@router.get("/setup/status")
def setup_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    secrets_map = settings.secret_status_map()
    connected_providers = db.query(DataSourceRegistry).filter_by(connection_status="CONNECTED").count()
    hist_bars = db.query(HistoricalMarketDaily).count() + db.query(HistoricalMarket5m).count()
    return {
        "steps": [
            {"id": "database", "title": "Supabase PostgreSQL Database", "done": True, "detail": f"Active dialect: {'PostgreSQL' if settings.is_postgres else 'SQLite (zero-cost local dev)'}"},
            {"id": "gemini", "title": "Gemini API Configuration", "done": secrets_map["gemini_api_key"], "detail": f"Model ID: {settings.gemini_model_id}"},
            {"id": "breeze", "title": "ICICI Direct Breeze API (NSE)", "done": secrets_map["breeze_api_key"] and secrets_map["breeze_session_token"], "detail": "Optional; required for NSE streaming"},
            {"id": "alpaca", "title": "Alpaca Market Data (US IEX)", "done": secrets_map["alpaca_api_key"] and secrets_map["alpaca_api_secret"], "detail": "Optional; Basic plan uses IEX feed"},
            {"id": "twelvedata", "title": "Twelve Data", "done": secrets_map["twelvedata_api_key"], "detail": "Optional; credit-tracked"},
            {"id": "fred", "title": "FRED / ALFRED Macro", "done": secrets_map["fred_api_key"], "detail": "Optional; free St. Louis Fed key"},
            {"id": "public_apis", "title": "Public Key-Free APIs (World Bank, IMF, GDELT)", "done": connected_providers > 0, "detail": f"{connected_providers} provider(s) live-verified"},
            {"id": "historical_data", "title": "Historical Market Bars", "done": hist_bars > 0, "detail": f"{hist_bars} historical bar(s) archived"},
        ],
        "env_secret_flags": secrets_map,
        "security_note": "Secret values are NEVER returned to the browser. Configure secrets in backend `.env` or server secret manager.",
    }
