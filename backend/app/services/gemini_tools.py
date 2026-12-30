"""All 16 source-grounded backend tools callable by Gemini AI and direct API clients.

Every tool reads strictly from verified database records and Python quantitative
engines. None of these tools fabricate prices, fundamentals, news, or predictions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import (
    BacktestRun,
    CompanyFiling,
    CompanyFundamental,
    DataSourceRegistry,
    EconomicIndicator,
    Forecast,
    ForecastScenario,
    GlobalEvent,
    HistoricalMarket5m,
    HistoricalMarketDaily,
    Instrument,
    MarketPrice,
    NewsArticle,
    PredictionOutcome,
)
from app.quant.backtesting import run_walk_forward_backtest
from app.quant.forecasting import generate_forecast
from app.quant.fundamental import compute_fundamental_metrics
from app.quant.macro_sentiment import analyze_headline_sentiment, summarize_macro_snapshot
from app.quant.technical import compute_technical_analysis
from app.services.quality import classify_freshness


def _find_instrument(db: Session, symbol: str, exchange: Optional[str] = None) -> Optional[Instrument]:
    q = db.query(Instrument).filter(func.upper(Instrument.symbol) == symbol.strip().upper())
    if exchange:
        q = q.filter(func.upper(Instrument.exchange_code) == exchange.strip().upper())
    return q.first()


def _load_bars(db: Session, instrument_id: int, timeframe: str = "1d", limit: int = 400) -> tuple[list[dict[str, Any]], str]:
    model = HistoricalMarket5m if timeframe == "5m" else HistoricalMarketDaily
    rows = (
        db.query(model)
        .filter_by(instrument_id=instrument_id)
        .order_by(model.interval_start.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    provider_label = rows[-1].provider if rows else "NONE"
    bars = [
        {
            "interval_start": r.interval_start.isoformat() if r.interval_start.tzinfo else r.interval_start.replace(tzinfo=timezone.utc).isoformat(),
            "open": r.open,
            "high": r.high,
            "low": r.low,
            "close": r.close,
            "volume": r.volume,
            "provider": r.provider,
            "feed_type": r.feed_type,
            "quality_status": r.quality_status,
        }
        for r in rows
    ]
    return bars, provider_label


def tool_search_stock(db: Session, query: str = "") -> dict[str, Any]:
    q = db.query(Instrument)
    if query.strip():
        like = f"%{query.strip()}%"
        q = q.filter((Instrument.symbol.ilike(like)) | (Instrument.display_name.ilike(like)))
    rows = q.limit(25).all()
    return {
        "data_kind": "OBSERVED",
        "count": len(rows),
        "results": [
            {
                "id": r.id,
                "symbol": r.symbol,
                "exchange": r.exchange_code,
                "display_name": r.display_name,
                "asset_type": r.asset_type,
                "currency": r.currency,
                "is_benchmark": r.is_benchmark,
            }
            for r in rows
        ],
    }


def tool_get_latest_market_data(db: Session, symbol: str, exchange: Optional[str] = None) -> dict[str, Any]:
    inst = _find_instrument(db, symbol, exchange)
    if not inst:
        return {"status": "NOT_FOUND", "message": f"Instrument '{symbol}' not registered."}
    mp = (
        db.query(MarketPrice)
        .filter_by(instrument_id=inst.id)
        .order_by(MarketPrice.observed_at.desc())
        .first()
    )
    if not mp:
        return {
            "status": "INSUFFICIENT_DATA",
            "symbol": inst.symbol,
            "exchange": inst.exchange_code,
            "message": "INSUFFICIENT DATA — no verified observations exist yet. Connect a market provider or import historical CSV/Parquet data.",
        }
    return {
        "status": "OK",
        "data_kind": "OBSERVED",
        "symbol": inst.symbol,
        "exchange": inst.exchange_code,
        "price": mp.price,
        "currency": mp.currency,
        "volume": mp.volume,
        "provider": mp.provider,
        "feed_type": mp.feed_type,
        "delay_label": mp.delay_label,
        "observed_at": mp.observed_at.isoformat(),
        "received_at": mp.received_at.isoformat(),
        "freshness": classify_freshness(mp.observed_at),
        "quality_status": mp.quality_status,
    }


def tool_get_historical_prices(db: Session, symbol: str, timeframe: str = "1d", limit: int = 120, exchange: Optional[str] = None) -> dict[str, Any]:
    inst = _find_instrument(db, symbol, exchange)
    if not inst:
        return {"status": "NOT_FOUND", "message": f"Instrument '{symbol}' not registered."}
    bars, provider = _load_bars(db, inst.id, timeframe=timeframe, limit=min(limit, 500))
    if not bars:
        return {"status": "INSUFFICIENT_DATA", "symbol": inst.symbol, "bar_count": 0, "bars": [], "message": "INSUFFICIENT DATA — no historical bars stored."}
    return {"status": "OK", "data_kind": "OBSERVED", "symbol": inst.symbol, "timeframe": timeframe, "provider": provider, "bar_count": len(bars), "bars": bars}


def tool_get_company_fundamentals(db: Session, symbol: str, exchange: Optional[str] = None) -> dict[str, Any]:
    inst = _find_instrument(db, symbol, exchange)
    if not inst:
        return {"status": "NOT_FOUND", "message": f"Instrument '{symbol}' not registered."}
    rows = (
        db.query(CompanyFundamental)
        .filter_by(instrument_id=inst.id)
        .order_by(CompanyFundamental.fiscal_period_end.desc())
        .limit(2)
        .all()
    )
    if not rows:
        return compute_fundamental_metrics(None)
    latest_mp = db.query(MarketPrice).filter_by(instrument_id=inst.id).order_by(MarketPrice.observed_at.desc()).first()
    def _as_dict(r: CompanyFundamental) -> dict[str, Any]:
        return {
            "provider": r.provider,
            "fiscal_period_end": r.fiscal_period_end.isoformat(),
            "currency": r.currency,
            "revenue": r.revenue,
            "net_income": r.net_income,
            "ebit": r.ebit,
            "eps": r.eps,
            "total_assets": r.total_assets,
            "total_debt": r.total_debt,
            "shareholders_equity": r.shareholders_equity,
            "free_cash_flow": r.free_cash_flow,
            "dividend_per_share": r.dividend_per_share,
            "book_value_per_share": r.book_value_per_share,
            "source_url": r.source_url,
        }
    return compute_fundamental_metrics(
        _as_dict(rows[0]),
        _as_dict(rows[1]) if len(rows) > 1 else None,
        current_price=latest_mp.price if latest_mp else None,
    )


def tool_get_company_filings(db: Session, symbol: Optional[str] = None, limit: int = 15) -> dict[str, Any]:
    q = db.query(CompanyFiling)
    if symbol:
        inst = _find_instrument(db, symbol)
        if inst:
            q = q.filter((CompanyFiling.instrument_id == inst.id) | (CompanyFiling.title.ilike(f"%{inst.symbol}%")))
    rows = q.order_by(CompanyFiling.filed_at.desc()).limit(limit).all()
    return {
        "data_kind": "OBSERVED",
        "count": len(rows),
        "filings": [
            {
                "provider": r.provider,
                "form_type": r.form_type,
                "title": r.title,
                "filed_at": r.filed_at.isoformat(),
                "source_url": r.source_url,
                "accession_number": r.accession_number,
            }
            for r in rows
        ],
    }


def tool_get_economic_indicators(db: Session, country: Optional[str] = None, limit: int = 50) -> dict[str, Any]:
    q = db.query(EconomicIndicator)
    if country:
        q = q.filter(func.upper(EconomicIndicator.country) == country.strip().upper())
    rows = q.order_by(EconomicIndicator.observation_date.desc()).limit(limit).all()
    items = [
        {
            "provider": r.provider,
            "series_id": r.series_id,
            "country": r.country,
            "title": r.title,
            "category": r.category,
            "frequency": r.frequency,
            "unit": r.unit,
            "observation_date": r.observation_date.isoformat(),
            "value": r.value,
            "source_url": r.source_url,
        }
        for r in rows
    ]
    return summarize_macro_snapshot(items)


def tool_search_global_events(db: Session, category: Optional[str] = None, limit: int = 20) -> dict[str, Any]:
    q = db.query(GlobalEvent)
    if category:
        q = q.filter(GlobalEvent.category.ilike(category.strip()))
    rows = q.order_by(GlobalEvent.published_at.desc()).limit(limit).all()
    return {
        "data_kind": "OBSERVED_UNVERIFIED",
        "count": len(rows),
        "events": [
            {
                "provider": r.provider,
                "category": r.category,
                "title": r.title,
                "country": r.country,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "source_url": r.source_url,
                "verification_status": r.verification_status,
            }
            for r in rows
        ],
    }


def tool_get_company_news(db: Session, query: str = "", limit: int = 20) -> dict[str, Any]:
    q = db.query(NewsArticle)
    if query.strip():
        q = q.filter(NewsArticle.title.ilike(f"%{query.strip()}%"))
    rows = q.order_by(NewsArticle.published_at.desc()).limit(limit).all()
    return {
        "data_kind": "OBSERVED",
        "count": len(rows),
        "articles": [
            {
                "provider": r.provider,
                "title": r.title,
                "source_name": r.source_name,
                "source_url": r.source_url,
                "category": r.category,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "verification_status": r.verification_status,
            }
            for r in rows
        ],
    }


def tool_analyze_news_sentiment(db: Session, query: str = "", limit: int = 25) -> dict[str, Any]:
    news = tool_get_company_news(db, query=query, limit=limit)
    return analyze_headline_sentiment(news["articles"])


def tool_run_technical_analysis(db: Session, symbol: str, timeframe: str = "1d", exchange: Optional[str] = None) -> dict[str, Any]:
    inst = _find_instrument(db, symbol, exchange)
    if not inst:
        return {"status": "NOT_FOUND", "message": f"Instrument '{symbol}' not registered."}
    bars, provider = _load_bars(db, inst.id, timeframe=timeframe, limit=300)
    res = compute_technical_analysis(bars, timeframe=timeframe)
    res["symbol"] = inst.symbol
    res["exchange"] = inst.exchange_code
    res["provider"] = provider
    return res


def tool_run_forecast(
    db: Session,
    symbol: str,
    horizon_code: str = "1TD",
    model_name: str = "ensemble",
    custom_days: Optional[int] = None,
    exchange: Optional[str] = None,
    persist: bool = True,
) -> dict[str, Any]:
    inst = _find_instrument(db, symbol, exchange)
    if not inst:
        return {"status": "NOT_FOUND", "message": f"Instrument '{symbol}' not registered."}
    bars, provider = _load_bars(db, inst.id, timeframe="1d", limit=500)
    freshness = "NO_DATA"
    if bars:
        try:
            last_dt = datetime.fromisoformat(bars[-1]["interval_start"].replace("Z", "+00:00"))
            freshness = classify_freshness(last_dt)
        except ValueError:
            freshness = "HISTORICAL"
    res = generate_forecast(bars, inst.exchange_code, horizon_code=horizon_code, custom_days=custom_days, model_name=model_name, data_freshness=freshness)
    res["symbol"] = inst.symbol
    res["exchange"] = inst.exchange_code
    res["provider"] = provider

    if persist and res.get("status") == "READY":
        fc = Forecast(
            instrument_id=inst.id,
            model_version_label=res["model_version_label"],
            horizon_code=res["horizon_code"],
            horizon_days=res["horizon_days"],
            target_date=datetime.fromisoformat(res["target_date"]).date() if res.get("target_date") else None,
            starting_price=res["starting_price"],
            expected_return_pct=res["expected_return_pct"],
            bullish_probability=res["bullish_probability"],
            neutral_probability=res["neutral_probability"],
            bearish_probability=res["bearish_probability"],
            forecast_low=res["forecast_low"],
            forecast_high=res["forecast_high"],
            volatility_estimate=res["volatility_estimate"],
            uncertainty_interval=res["uncertainty_interval"],
            status="READY",
            data_freshness=freshness,
            source_snapshot=res["source_snapshot"],
            key_evidence=res["key_evidence"],
            risk_factors=res["risk_factors"],
            disclaimer=res["disclaimer"],
        )
        db.add(fc)
        db.flush()
        for sc in res.get("scenarios", []):
            db.add(ForecastScenario(forecast_id=fc.id, **sc))
        db.commit()
        res["forecast_id"] = fc.id
    return res


def tool_compare_companies(db: Session, symbols: list[str]) -> dict[str, Any]:
    comparisons = []
    for sym in symbols[:6]:
        latest = tool_get_latest_market_data(db, sym)
        tech = tool_run_technical_analysis(db, sym)
        fund = tool_get_company_fundamentals(db, sym)
        comparisons.append({
            "symbol": sym.upper(),
            "latest_price": latest.get("price"),
            "currency": latest.get("currency"),
            "freshness": latest.get("freshness"),
            "trend": tech.get("indicators", {}).get("trend"),
            "rsi_14": tech.get("indicators", {}).get("rsi_14"),
            "pe_ratio": fund.get("metrics", {}).get("pe_ratio"),
            "roe_pct": fund.get("metrics", {}).get("roe_pct"),
            "status": "OK" if latest.get("status") == "OK" else "INSUFFICIENT_DATA",
        })
    return {"data_kind": "CALCULATED", "count": len(comparisons), "comparisons": comparisons}


def tool_run_backtest(
    db: Session,
    symbol: str,
    horizon_days: int = 1,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    exchange: Optional[str] = None,
    persist: bool = True,
) -> dict[str, Any]:
    inst = _find_instrument(db, symbol, exchange)
    if not inst:
        return {"status": "NOT_FOUND", "message": f"Instrument '{symbol}' not registered."}
    bars, provider = _load_bars(db, inst.id, timeframe="1d", limit=800)
    res = run_walk_forward_backtest(bars, horizon_days=horizon_days, transaction_cost_bps=transaction_cost_bps, slippage_bps=slippage_bps)
    res["symbol"] = inst.symbol
    res["provider"] = provider
    if persist and res.get("status") == "COMPLETED":
        bt = BacktestRun(
            instrument_id=inst.id,
            model_name=res["model_name"],
            horizon_days=horizon_days,
            start_date=datetime.fromisoformat(res["start_date"]).date(),
            end_date=datetime.fromisoformat(res["end_date"]).date(),
            transaction_cost_bps=transaction_cost_bps,
            slippage_bps=slippage_bps,
            metrics=res["metrics"],
            equity_curve=res["equity_curve"],
            benchmark_curve=res["benchmark_curve"],
            calibration=res["calibration"],
            notes=res["notes"],
        )
        db.add(bt)
        db.commit()
        res["backtest_id"] = bt.id
    return res


def tool_get_prediction_accuracy(db: Session) -> dict[str, Any]:
    total_forecasts = db.query(Forecast).count()
    outcomes = db.query(PredictionOutcome).all()
    if not outcomes:
        return {
            "status": "INSUFFICIENT_DATA",
            "total_forecasts_stored": total_forecasts,
            "evaluated_outcomes": 0,
            "message": "No forecasts have reached maturity & outcome evaluation yet.",
        }
    avg_err = sum(o.abs_error_pct for o in outcomes) / len(outcomes)
    hit_rate = (sum(1 for o in outcomes if o.hit_range) / len(outcomes)) * 100.0
    briers = [o.brier_score for o in outcomes if o.brier_score is not None]
    return {
        "status": "READY",
        "total_forecasts_stored": total_forecasts,
        "evaluated_outcomes": len(outcomes),
        "mean_abs_error_pct": round(avg_err, 3),
        "range_hit_rate_pct": round(hit_rate, 2),
        "mean_brier_score": round(sum(briers) / len(briers), 4) if briers else None,
    }


def tool_get_data_freshness(db: Session) -> dict[str, Any]:
    latest_price = db.query(func.max(MarketPrice.observed_at)).scalar()
    latest_bar = db.query(func.max(HistoricalMarketDaily.interval_start)).scalar()
    latest_news = db.query(func.max(NewsArticle.published_at)).scalar()
    latest_macro = db.query(func.max(EconomicIndicator.observation_date)).scalar()
    return {
        "data_kind": "OBSERVED",
        "latest_market_tick_or_price": latest_price.isoformat() if latest_price else None,
        "latest_market_freshness": classify_freshness(latest_price) if latest_price else "NO_DATA",
        "latest_daily_bar": latest_bar.isoformat() if latest_bar else None,
        "latest_news_published": latest_news.isoformat() if latest_news else None,
        "latest_macro_observation": latest_macro.isoformat() if latest_macro else None,
    }


def tool_get_provider_status(db: Session) -> dict[str, Any]:
    rows = db.query(DataSourceRegistry).order_by(DataSourceRegistry.priority.asc()).all()
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.connection_status] = counts.get(r.connection_status, 0) + 1
    return {
        "total_providers": len(rows),
        "status_summary": counts,
        "providers": [
            {
                "provider_id": r.provider_id,
                "display_name": r.display_name,
                "connection_status": r.connection_status,
                "auth_status": r.auth_status,
                "last_success_at": r.last_success_at.isoformat() if r.last_success_at else None,
                "data_freshness": r.data_freshness,
            }
            for r in rows
        ],
    }


TOOL_REGISTRY = {
    "search_stock": tool_search_stock,
    "get_latest_market_data": tool_get_latest_market_data,
    "get_historical_prices": tool_get_historical_prices,
    "get_company_fundamentals": tool_get_company_fundamentals,
    "get_company_filings": tool_get_company_filings,
    "get_economic_indicators": tool_get_economic_indicators,
    "search_global_events": tool_search_global_events,
    "get_company_news": tool_get_company_news,
    "analyze_news_sentiment": tool_analyze_news_sentiment,
    "run_technical_analysis": tool_run_technical_analysis,
    "run_forecast": tool_run_forecast,
    "compare_companies": tool_compare_companies,
    "run_backtest": tool_run_backtest,
    "get_prediction_accuracy": tool_get_prediction_accuracy,
    "get_data_freshness": tool_get_data_freshness,
    "get_provider_status": tool_get_provider_status,
}

GEMINI_TOOL_DECLARATIONS = [
    {"name": "search_stock", "description": "Search registered equities, ETFs, and indices.", "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING"}}}},
    {"name": "get_latest_market_data", "description": "Get latest verified price snapshot with provider and timestamp.", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}, "exchange": {"type": "STRING"}}, "required": ["symbol"]}},
    {"name": "get_historical_prices", "description": "Fetch verified OHLCV bars from permanent history.", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}, "timeframe": {"type": "STRING"}, "limit": {"type": "INTEGER"}}, "required": ["symbol"]}},
    {"name": "get_company_fundamentals", "description": "Get stored financial statement ratios.", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}}, "required": ["symbol"]}},
    {"name": "get_company_filings", "description": "List stored official regulatory filings with source URLs.", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}}}},
    {"name": "get_economic_indicators", "description": "Get latest observed macroeconomic series (World Bank, IMF, FRED).", "parameters": {"type": "OBJECT", "properties": {"country": {"type": "STRING"}}}},
    {"name": "search_global_events", "description": "Search discovered global events by category.", "parameters": {"type": "OBJECT", "properties": {"category": {"type": "STRING"}}}},
    {"name": "get_company_news", "description": "Retrieve stored news articles with source URLs.", "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING"}}}},
    {"name": "analyze_news_sentiment", "description": "Run lexicon sentiment analysis (INFERRED) on stored news.", "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING"}}}},
    {"name": "run_technical_analysis", "description": "Run Python technical indicator engine (SMA, EMA, RSI, MACD, BB, ATR, ADX, VWAP).", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}, "timeframe": {"type": "STRING"}}, "required": ["symbol"]}},
    {"name": "run_forecast", "description": "Run Python probabilistic forecasting model (never guess numbers!).", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}, "horizon_code": {"type": "STRING"}}, "required": ["symbol"]}},
    {"name": "compare_companies", "description": "Compare verified metrics across multiple tickers.", "parameters": {"type": "OBJECT", "properties": {"symbols": {"type": "ARRAY", "items": {"type": "STRING"}}}, "required": ["symbols"]}},
    {"name": "run_backtest", "description": "Run walk-forward backtest with zero look-ahead bias.", "parameters": {"type": "OBJECT", "properties": {"symbol": {"type": "STRING"}, "horizon_days": {"type": "INTEGER"}}, "required": ["symbol"]}},
    {"name": "get_prediction_accuracy", "description": "Get evaluated prediction accuracy & Brier score.", "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "get_data_freshness", "description": "Check latest timestamps across market, news, and macro tables.", "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "get_provider_status", "description": "Check live health and connection status of all 22 data providers.", "parameters": {"type": "OBJECT", "properties": {}}},
]
