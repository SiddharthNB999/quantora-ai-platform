"""Background ingestion & archival scheduler (APScheduler).

Responsibilities:
- Startup recovery of any unarchived completed 5-minute intervals
- Periodic 5-minute archival sweep & verified rolling-cache pruning
- Optional market-session-aware scheduled connector sync jobs (never fabricates data)
- Records job outcomes in `ingestion_jobs`
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config import get_settings
from app.db.models import IngestionJob
from app.db.session import SessionLocal
from app.services.dual_storage import archive_completed_5m_windows

logger = logging.getLogger("quantora.scheduler")

_scheduler: Optional[AsyncIOScheduler] = None


def _run_archival_sweep(job_type: str = "SCHEDULED_5M_ARCHIVAL") -> dict[str, int]:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        job = IngestionJob(
            provider_id="dual_storage",
            job_type=job_type,
            status="RUNNING",
            started_at=now,
        )
        db.add(job)
        db.commit()
        try:
            summary = archive_completed_5m_windows(db, now_utc=now)
            job.status = "COMPLETED"
            job.records_received = summary["raw_ticks_archived"]
            job.records_accepted = summary["bars_5m_archived"]
            job.meta = summary
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return summary
        except Exception as exc:
            logger.exception("Archival sweep failed")
            job.status = "FAILED"
            job.error_message = str(exc)[:1000]
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return {"raw_ticks_archived": 0, "bars_5m_archived": 0, "ticks_marked_archived": 0, "live_ticks_pruned": 0}


def start_scheduler() -> None:
    global _scheduler
    settings = get_settings()
    if not settings.enable_background_scheduler:
        logger.info("Background scheduler disabled by ENABLE_BACKGROUND_SCHEDULER=false")
        return

    # Always run startup recovery sweep immediately so no unarchived ticks are lost
    recovery = _run_archival_sweep(job_type="STARTUP_RECOVERY_5M")
    logger.info("Startup 5m archival recovery complete: %s", recovery)

    if _scheduler is None:
        _scheduler = AsyncIOScheduler(timezone="UTC")
        _scheduler.add_job(
            _run_archival_sweep,
            trigger="interval",
            seconds=max(60, settings.archive_interval_seconds),
            id="quantora_5m_archival",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        _scheduler.start()
        logger.info("Background scheduler started (5m archival every %ss)", settings.archive_interval_seconds)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("Background scheduler stopped.")
