"""Dual Dataset Architecture (Dataset A rolling 5m + Dataset B permanent archive).

Workflow for every incoming market observation:
1. Validate & normalize via quality engine.
2. Persist idempotently into `live_market_ticks` (Dataset A).
3. Update active `live_market_5m` rolling bucket (Dataset A).
4. Update latest verified snapshot in `market_prices`.
5. When a 5-minute interval completes (or on startup recovery):
   a. Archive raw unarchived ticks into `market_raw_archive` (Dataset B).
   b. Aggregate completed 5m OHLCV bar from actual observations only (never fabricate).
      - Avoids double-counting cumulative volume ticks.
   c. Persist finalized 5m bar into `historical_market_5m` (Dataset B).
   d. Mark live ticks archived=TRUE ONLY after Dataset B commit succeeds.
   e. Prune expired raw rows from `live_market_ticks` ONLY if archived=TRUE AND
      verified present in `market_raw_archive` AND older than retention window.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.connectors.base import make_dedup_key
from app.core.calendars import floor_to_interval
from app.core.config import get_settings
from app.db.models import (
    HistoricalMarket5m,
    Instrument,
    LiveMarket5m,
    LiveMarketTick,
    MarketPrice,
    MarketRawArchive,
)
from app.services.quality import NormalizedObservation, validate_and_normalize_tick


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_interval_volume(ticks: list[LiveMarketTick]) -> float:
    """Calculate actual interval volume without double-counting cumulative volume feeds."""
    if not ticks:
        return 0.0
    ordered = sorted(ticks, key=lambda t: _ensure_utc(t.observed_at))
    if any(t.volume_is_cumulative for t in ordered):
        # Cumulative day volume: take non-negative deltas across consecutive ticks
        total = 0.0
        prev = ordered[0].volume
        for t in ordered[1:]:
            if t.volume >= prev:
                total += (t.volume - prev)
            else:
                # Session reset
                total += t.volume
            prev = t.volume
        return round(total, 4)
    return round(sum(t.volume for t in ordered), 4)


def ingest_tick(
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
) -> dict[str, Any]:
    """Validate, normalize, and write a single incoming tick into Dataset A safely."""
    norm, err = validate_and_normalize_tick(
        db=db,
        instrument=instrument,
        provider=provider,
        feed_type=feed_type,
        raw_price=raw_price,
        raw_volume=raw_volume,
        raw_timestamp=raw_timestamp,
        source_timezone=source_timezone,
        currency=currency,
        volume_is_cumulative=volume_is_cumulative,
        delay_label=delay_label,
        raw_payload=raw_payload,
    )
    if err or norm is None:
        db.commit()
        return {"accepted": False, "reason": err}

    return _persist_normalized_tick(db, norm)


def _persist_normalized_tick(db: Session, norm: NormalizedObservation) -> dict[str, Any]:
    dedup_key = make_dedup_key(
        norm.instrument_id,
        norm.provider,
        norm.observed_at.isoformat(),
        f"{norm.price:.6f}",
        f"{norm.volume:.4f}",
    )
    existing = db.query(LiveMarketTick).filter_by(dedup_key=dedup_key).first()
    if existing:
        return {"accepted": False, "duplicate": True, "dedup_key": dedup_key, "reason": "Duplicate tick suppressed."}

    tick = LiveMarketTick(
        dedup_key=dedup_key,
        instrument_id=norm.instrument_id,
        provider=norm.provider,
        feed_type=norm.feed_type,
        price=norm.price,
        volume=norm.volume,
        volume_is_cumulative=norm.volume_is_cumulative,
        currency=norm.currency,
        observed_at=norm.observed_at,
        received_at=norm.received_at,
        archived=False,
        quality_status=norm.quality_status,
        raw_payload=norm.raw_payload,
    )
    db.add(tick)
    db.flush()

    # Update rolling active 5m aggregation bucket
    interval_start = floor_to_interval(norm.observed_at, 300)
    interval_end = interval_start + timedelta(seconds=300)
    bucket_ticks = (
        db.query(LiveMarketTick)
        .filter(
            LiveMarketTick.instrument_id == norm.instrument_id,
            LiveMarketTick.provider == norm.provider,
            LiveMarketTick.observed_at >= interval_start,
            LiveMarketTick.observed_at < interval_end,
        )
        .order_by(LiveMarketTick.observed_at.asc(), LiveMarketTick.id.asc())
        .all()
    )
    if bucket_ticks:
        prices = [t.price for t in bucket_ticks]
        vol = _compute_interval_volume(bucket_ticks)
        live_bar = (
            db.query(LiveMarket5m)
            .filter_by(
                instrument_id=norm.instrument_id,
                provider=norm.provider,
                interval_start=interval_start,
            )
            .first()
        )
        if live_bar:
            live_bar.open = prices[0]
            live_bar.high = max(prices)
            live_bar.low = min(prices)
            live_bar.close = prices[-1]
            live_bar.volume = vol
            live_bar.observation_count = len(bucket_ticks)
            live_bar.quality_status = "PARTIAL"
        else:
            db.add(LiveMarket5m(
                instrument_id=norm.instrument_id,
                provider=norm.provider,
                feed_type=norm.feed_type,
                interval_start=interval_start,
                interval_end=interval_end,
                open=prices[0],
                high=max(prices),
                low=min(prices),
                close=prices[-1],
                volume=vol,
                observation_count=len(bucket_ticks),
                is_finalized=False,
                quality_status="PARTIAL",
            ))

    # Update latest reference snapshot (idempotent unique constraint)
    mp_exists = db.query(MarketPrice).filter_by(
        instrument_id=norm.instrument_id,
        provider=norm.provider,
        observed_at=norm.observed_at,
    ).first()
    if not mp_exists:
        db.add(MarketPrice(
            instrument_id=norm.instrument_id,
            provider=norm.provider,
            feed_type=norm.feed_type,
            price=norm.price,
            volume=norm.volume,
            currency=norm.currency,
            observed_at=norm.observed_at,
            received_at=norm.received_at,
            delay_label=norm.delay_label,
            quality_status=norm.quality_status,
        ))

    db.commit()
    return {
        "accepted": True,
        "duplicate": False,
        "dedup_key": dedup_key,
        "instrument_id": norm.instrument_id,
        "observed_at": norm.observed_at.isoformat(),
        "interval_start": interval_start.isoformat(),
        "warnings": norm.warnings,
    }


def archive_completed_5m_windows(
    db: Session,
    now_utc: Optional[datetime] = None,
    retention_seconds: Optional[int] = None,
) -> dict[str, int]:
    """Transaction-safe 5-minute archival + verified pruning workflow.

    Also serves as startup recovery: calling it on server restart immediately
    archives every completed unarchived 5-minute bucket without losing data.
    """
    settings = get_settings()
    ref_now = _ensure_utc(now_utc or datetime.now(timezone.utc))
    retention = retention_seconds if retention_seconds is not None else settings.live_window_seconds
    current_bucket_start = floor_to_interval(ref_now, 300)

    # Fetch ALL unarchived ticks whose 5-minute window has completed (< current_bucket_start)
    candidates = (
        db.query(LiveMarketTick)
        .filter(
            LiveMarketTick.archived == False,  # noqa: E712
            LiveMarketTick.observed_at < current_bucket_start,
        )
        .order_by(LiveMarketTick.observed_at.asc(), LiveMarketTick.id.asc())
        .all()
    )

    grouped: dict[tuple[int, str, datetime], list[LiveMarketTick]] = defaultdict(list)
    for t in candidates:
        obs = _ensure_utc(t.observed_at)
        b_start = floor_to_interval(obs, 300)
        grouped[(t.instrument_id, t.provider, b_start)].append(t)

    raw_archived = 0
    bars_archived = 0
    ticks_marked = 0

    for (instrument_id, provider, b_start), ticks in grouped.items():
        if not ticks:
            continue
        b_end = b_start + timedelta(seconds=300)

        # Step 1: Copy raw ticks idempotently into Dataset B (`market_raw_archive`)
        for t in ticks:
            exists_raw = db.query(MarketRawArchive).filter_by(dedup_key=t.dedup_key).first()
            if not exists_raw:
                db.add(MarketRawArchive(
                    dedup_key=t.dedup_key,
                    instrument_id=t.instrument_id,
                    provider=t.provider,
                    feed_type=t.feed_type,
                    price=t.price,
                    volume=t.volume,
                    currency=t.currency,
                    observed_at=_ensure_utc(t.observed_at),
                    received_at=_ensure_utc(t.received_at),
                    archived_at=ref_now,
                    quality_status=t.quality_status,
                    raw_payload=t.raw_payload,
                ))
                raw_archived += 1

        # Step 2: Aggregate OHLCV from ALL verified raw archive ticks in this bucket
        db.flush()
        archived_bucket_ticks = (
            db.query(MarketRawArchive)
            .filter(
                MarketRawArchive.instrument_id == instrument_id,
                MarketRawArchive.provider == provider,
                MarketRawArchive.observed_at >= b_start,
                MarketRawArchive.observed_at < b_end,
            )
            .order_by(MarketRawArchive.observed_at.asc(), MarketRawArchive.id.asc())
            .all()
        )
        if not archived_bucket_ticks:
            continue

        prices = [r.price for r in archived_bucket_ticks]
        # Compute volume safely using the original cumulative flags where available
        vol = _compute_interval_volume(ticks)
        first_rec = archived_bucket_ticks[0]

        hist_bar = (
            db.query(HistoricalMarket5m)
            .filter_by(
                instrument_id=instrument_id,
                provider=provider,
                interval_start=b_start,
            )
            .first()
        )
        if hist_bar:
            hist_bar.open = prices[0]
            hist_bar.high = max(prices)
            hist_bar.low = min(prices)
            hist_bar.close = prices[-1]
            hist_bar.volume = max(hist_bar.volume, vol)
            hist_bar.observation_count = len(archived_bucket_ticks)
            hist_bar.revision_number += 1
            hist_bar.quality_status = "VALID"
        else:
            db.add(HistoricalMarket5m(
                instrument_id=instrument_id,
                provider=provider,
                feed_type=first_rec.feed_type,
                interval_start=b_start,
                interval_end=b_end,
                open=prices[0],
                high=max(prices),
                low=min(prices),
                close=prices[-1],
                volume=vol,
                observation_count=len(archived_bucket_ticks),
                currency=first_rec.currency,
                quality_status="VALID",
                source_timestamp=_ensure_utc(archived_bucket_ticks[-1].observed_at),
            ))
            bars_archived += 1

        # Update rolling live_market_5m flag
        live_bar = (
            db.query(LiveMarket5m)
            .filter_by(instrument_id=instrument_id, provider=provider, interval_start=b_start)
            .first()
        )
        if live_bar:
            live_bar.is_finalized = True
            live_bar.quality_status = "ARCHIVED"

        # Step 3: Commit Dataset B FIRST before marking Dataset A archived
        db.commit()

        # Step 4: Verify existence in Dataset B, then mark live ticks archived=TRUE
        for t in ticks:
            verified = db.query(MarketRawArchive.id).filter_by(dedup_key=t.dedup_key).first()
            if verified:
                t.archived = True
                t.archived_at = ref_now
                ticks_marked += 1
        db.commit()

    # Step 5: Safe pruning of expired live ticks ONLY if verified in Dataset B
    cutoff = ref_now - timedelta(seconds=retention)
    expired = (
        db.query(LiveMarketTick)
        .filter(
            LiveMarketTick.archived == True,  # noqa: E712
            LiveMarketTick.observed_at < cutoff,
        )
        .all()
    )
    pruned = 0
    for t in expired:
        still_in_archive = db.query(MarketRawArchive.id).filter_by(dedup_key=t.dedup_key).first()
        if still_in_archive:
            db.delete(t)
            pruned += 1
    if pruned:
        db.commit()

    # Prune finalized rolling 5m display cache older than retention * 2
    old_live_bars = (
        db.query(LiveMarket5m)
        .filter(LiveMarket5m.is_finalized == True, LiveMarket5m.interval_end < cutoff)  # noqa: E712
        .all()
    )
    for lb in old_live_bars:
        db.delete(lb)
    if old_live_bars:
        db.commit()

    return {
        "raw_ticks_archived": raw_archived,
        "bars_5m_archived": bars_archived,
        "ticks_marked_archived": ticks_marked,
        "live_ticks_pruned": pruned,
    }


def get_dual_storage_summary(db: Session) -> dict[str, Any]:
    """Return real counts and freshness across Dataset A (rolling) and Dataset B (archive)."""
    settings = get_settings()
    unarchived = db.query(LiveMarketTick).filter_by(archived=False).count()
    return {
        "dataset_a_rolling_live": {
            "window_seconds": settings.live_window_seconds,
            "live_ticks": db.query(LiveMarketTick).count(),
            "unarchived_ticks": unarchived,
            "live_5m_buckets": db.query(LiveMarket5m).count(),
        },
        "dataset_b_permanent_archive": {
            "raw_archive_ticks": db.query(MarketRawArchive).count(),
            "historical_5m_bars": db.query(HistoricalMarket5m).count(),
        },
    }
