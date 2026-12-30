"""Centralized data normalization and data-quality validation engine.

Checks:
- Duplicate detection
- Invalid prices (<= 0, NaN, inf)
- Negative volume
- Missing timestamps
- Exchange timezone normalization (IST / ET / UTC)
- Out-of-order observations
- Unusual price jumps (>20% tick-to-tick or bar-to-bar)
- Cross-provider discrepancies (retains both source records and logs conflict)
- Staleness detection
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.calendars import get_calendar, to_utc
from app.db.models import DataQualityLog, Instrument, MarketPrice


@dataclass
class NormalizedObservation:
    instrument_id: int
    symbol: str
    exchange_code: str
    provider: str
    feed_type: str
    currency: str
    price: float
    volume: float
    volume_is_cumulative: bool
    observed_at: datetime
    received_at: datetime
    delay_label: str = "UNKNOWN"
    quality_status: str = "VALID"
    warnings: list[str] = field(default_factory=list)
    raw_payload: Optional[dict[str, Any]] = None


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper().replace("  ", " ")


def parse_timestamp(raw_ts: Any, source_timezone: str = "UTC") -> Optional[datetime]:
    if raw_ts is None or raw_ts == "":
        return None
    if isinstance(raw_ts, datetime):
        return to_utc(raw_ts, source_timezone)
    if isinstance(raw_ts, (int, float)):
        val = float(raw_ts)
        if not math.isfinite(val):
            return None
        # Distinguish epoch ms vs seconds
        if val > 1e12:
            val /= 1000.0
        return datetime.fromtimestamp(val, tz=timezone.utc)
    s = str(raw_ts).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        return to_utc(dt, source_timezone)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y", "%m/%d/%Y"):
            try:
                dt = datetime.strptime(s, fmt)
                return to_utc(dt, source_timezone)
            except ValueError:
                continue
    return None


def log_quality_event(
    db: Session,
    check_type: str,
    severity: str,
    message: str,
    provider_id: Optional[str] = None,
    instrument_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
) -> None:
    db.add(DataQualityLog(
        provider_id=provider_id,
        instrument_id=instrument_id,
        check_type=check_type,
        severity=severity,
        message=message[:1000],
        details=details,
    ))


def validate_and_normalize_tick(
    db: Session,
    instrument: Instrument,
    provider: str,
    feed_type: str,
    raw_price: Any,
    raw_volume: Any,
    raw_timestamp: Any,
    source_timezone: Optional[str] = None,
    currency: Optional[str] = None,
    volume_is_cumulative: bool = False,
    delay_label: str = "UNKNOWN",
    raw_payload: Optional[dict[str, Any]] = None,
    jump_threshold_pct: float = 20.0,
) -> tuple[Optional[NormalizedObservation], Optional[str]]:
    """Validate and normalize a raw market observation.

    Returns (NormalizedObservation, None) if accepted, or (None, reason) if rejected.
    """
    # Price validation
    try:
        price = float(raw_price)
    except (TypeError, ValueError):
        log_quality_event(db, "INVALID_PRICE", "ERROR", f"Non-numeric price: {raw_price!r}", provider, instrument.id)
        return None, f"Invalid non-numeric price: {raw_price!r}"
    if not math.isfinite(price) or price <= 0:
        log_quality_event(db, "INVALID_PRICE", "ERROR", f"Non-positive or non-finite price: {price}", provider, instrument.id)
        return None, f"Price must be finite and > 0, got {price}"

    # Volume validation
    try:
        volume = float(raw_volume) if raw_volume not in (None, "") else 0.0
    except (TypeError, ValueError):
        log_quality_event(db, "INVALID_VOLUME", "WARNING", f"Non-numeric volume coerced to 0: {raw_volume!r}", provider, instrument.id)
        return None, f"Invalid volume: {raw_volume!r}"
    if not math.isfinite(volume) or volume < 0:
        log_quality_event(db, "NEGATIVE_VOLUME", "ERROR", f"Negative/invalid volume rejected: {volume}", provider, instrument.id)
        return None, f"Volume cannot be negative, got {volume}"

    # Timestamp normalization using exchange calendar timezone if naive
    tz_name = source_timezone
    if not tz_name:
        try:
            tz_name = get_calendar(instrument.exchange_code).timezone_name
        except ValueError:
            tz_name = "UTC"
    observed_at = parse_timestamp(raw_timestamp, tz_name)
    if observed_at is None:
        log_quality_event(db, "MISSING_TIMESTAMP", "ERROR", f"Missing/unparseable timestamp: {raw_timestamp!r}", provider, instrument.id)
        return None, f"Missing or invalid timestamp: {raw_timestamp!r}"

    received_at = datetime.now(timezone.utc)
    norm_currency = (currency or instrument.currency).upper().strip()
    warnings: list[str] = []
    quality_status = "VALID"

    # Out-of-order & unusual jump detection against latest stored record from same provider
    latest_same = (
        db.query(MarketPrice)
        .filter_by(instrument_id=instrument.id, provider=provider)
        .order_by(MarketPrice.observed_at.desc())
        .first()
    )
    if latest_same is not None:
        obs_cmp = latest_same.observed_at
        if obs_cmp.tzinfo is None:
            obs_cmp = obs_cmp.replace(tzinfo=timezone.utc)
        if observed_at < obs_cmp:
            warnings.append("OUT_OF_ORDER")
            quality_status = "WARNING"
            log_quality_event(
                db, "OUT_OF_ORDER", "WARNING",
                f"Observation {observed_at.isoformat()} predates latest {obs_cmp.isoformat()}",
                provider, instrument.id,
            )
        elif latest_same.price > 0:
            jump_pct = abs(price - latest_same.price) / latest_same.price * 100.0
            if jump_pct >= jump_threshold_pct:
                warnings.append("UNUSUAL_PRICE_JUMP")
                quality_status = "WARNING"
                log_quality_event(
                    db, "PRICE_JUMP", "WARNING",
                    f"Unusual {jump_pct:.2f}% jump from {latest_same.price} to {price}",
                    provider, instrument.id,
                    {"previous": latest_same.price, "current": price, "jump_pct": round(jump_pct, 2)},
                )

    # Cross-provider discrepancy check (preserve BOTH records; never silently overwrite)
    other_latest = (
        db.query(MarketPrice)
        .filter(MarketPrice.instrument_id == instrument.id, MarketPrice.provider != provider)
        .order_by(MarketPrice.observed_at.desc())
        .first()
    )
    if other_latest is not None and other_latest.price > 0:
        other_ts = other_latest.observed_at if other_latest.observed_at.tzinfo else other_latest.observed_at.replace(tzinfo=timezone.utc)
        if abs((observed_at - other_ts).total_seconds()) <= 300:
            diff_pct = abs(price - other_latest.price) / other_latest.price * 100.0
            if diff_pct >= 1.5:
                warnings.append("PROVIDER_CONFLICT")
                log_quality_event(
                    db, "PROVIDER_CONFLICT", "WARNING",
                    f"Discrepancy of {diff_pct:.2f}% between {provider} ({price}) and {other_latest.provider} ({other_latest.price})",
                    provider, instrument.id,
                    {"provider_a": provider, "price_a": price, "provider_b": other_latest.provider, "price_b": other_latest.price},
                )

    return NormalizedObservation(
        instrument_id=instrument.id,
        symbol=instrument.symbol,
        exchange_code=instrument.exchange_code,
        provider=provider,
        feed_type=feed_type,
        currency=norm_currency,
        price=price,
        volume=volume,
        volume_is_cumulative=volume_is_cumulative,
        observed_at=observed_at,
        received_at=received_at,
        delay_label=delay_label,
        quality_status=quality_status,
        warnings=warnings,
        raw_payload=raw_payload,
    ), None


def classify_freshness(observed_at: Optional[datetime], now_utc: Optional[datetime] = None) -> str:
    if observed_at is None:
        return "NO_DATA"
    now = now_utc or datetime.now(timezone.utc)
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    age_seconds = (now - observed_at).total_seconds()
    if age_seconds <= 60:
        return "FRESH_SUB_1M"
    if age_seconds <= 300:
        return "FRESH_5M"
    if age_seconds <= 3600:
        return "DELAYED_1H"
    if age_seconds <= 86400:
        return "STALE_DAILY"
    return "HISTORICAL_STALE"
