"""Base connector architecture for all QUANTORA AI data providers.

Every provider implements:
- Configuration & authentication validation
- Quota-checked HTTP requests with API usage logging & exponential backoff
- WebSocket support declaration & lifecycle hooks (where officially available)
- Source & collection timestamp preservation
- Honest status reporting (never reports CONNECTED without a live passing test)
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Optional

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import ApiUsageLog, DataSourceRegistry


class ProviderStatus(str, Enum):
    CONNECTED = "CONNECTED"
    NOT_CONFIGURED = "NOT CONFIGURED"
    AUTHENTICATION_FAILED = "AUTHENTICATION FAILED"
    RATE_LIMITED = "RATE LIMITED"
    PROVIDER_UNAVAILABLE = "PROVIDER UNAVAILABLE"
    LICENSE_RESTRICTED = "LICENSE RESTRICTED"
    STALE = "STALE"
    PARTIAL_COVERAGE = "PARTIAL COVERAGE"


@dataclass
class ConnectorResult:
    ok: bool
    provider_id: str
    status: ProviderStatus
    message: str
    records: list[dict[str, Any]] = field(default_factory=list)
    http_status: Optional[int] = None
    source_timestamp: Optional[str] = None
    collected_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    delay_label: str = "UNKNOWN"
    details: dict[str, Any] = field(default_factory=dict)


def make_dedup_key(*parts: object) -> str:
    joined = "|".join(str(p) for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:40]


class BaseConnector(ABC):
    provider_id: str = "base"
    display_name: str = "Base Provider"
    supports_websocket: bool = False
    daily_limit: Optional[int] = None
    minute_limit: Optional[int] = None
    delay_label: str = "UNKNOWN"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True only when required credentials/access flags are present."""

    @abstractmethod
    async def test_connection(self, db: Session) -> ConnectorResult:
        """Perform an actual non-destructive API health/auth test against the official endpoint."""

    async def fetch_sample(self, db: Session, symbol: Optional[str] = None) -> ConnectorResult:
        """Fetch a minimal real sample record to confirm payload format."""
        return await self.test_connection(db)

    async def fetch_historical(
        self,
        db: Session,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        interval: str = "1day",
    ) -> ConnectorResult:
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.NOT_CONFIGURED if not self.is_configured() else ProviderStatus.PARTIAL_COVERAGE,
            message=f"{self.display_name} historical sync requires verified endpoint configuration or is not applicable.",
            delay_label=self.delay_label,
        )

    async def connect_websocket(self, symbols: list[str], on_message: Any) -> ConnectorResult:
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE,
            message=f"{self.display_name} does not enable WebSocket streaming in this plan/configuration.",
        )

    def check_quota(self, db: Session) -> tuple[bool, dict[str, Any]]:
        """Check rolling minute and daily API usage recorded in api_usage_logs."""
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        minute_ago = now - timedelta(seconds=60)

        daily_used = (
            db.query(func.coalesce(func.sum(ApiUsageLog.credits_used), 0.0))
            .filter(ApiUsageLog.provider_id == self.provider_id, ApiUsageLog.created_at >= day_start)
            .scalar()
            or 0.0
        )
        minute_used = (
            db.query(func.coalesce(func.sum(ApiUsageLog.credits_used), 0.0))
            .filter(ApiUsageLog.provider_id == self.provider_id, ApiUsageLog.created_at >= minute_ago)
            .scalar()
            or 0.0
        )
        info = {
            "daily_used": float(daily_used),
            "daily_limit": self.daily_limit,
            "daily_remaining": (self.daily_limit - float(daily_used)) if self.daily_limit is not None else None,
            "minute_used": float(minute_used),
            "minute_limit": self.minute_limit,
        }
        if self.daily_limit is not None and daily_used >= self.daily_limit:
            return False, info
        if self.minute_limit is not None and minute_used >= self.minute_limit:
            return False, info
        return True, info

    def log_usage(
        self,
        db: Session,
        endpoint: str,
        method: str = "GET",
        http_status: Optional[int] = None,
        credits_used: float = 1.0,
        latency_ms: Optional[int] = None,
        succeeded: bool = True,
        error_message: Optional[str] = None,
    ) -> None:
        db.add(ApiUsageLog(
            provider_id=self.provider_id,
            endpoint=endpoint[:500],
            method=method,
            http_status=http_status,
            credits_used=credits_used,
            latency_ms=latency_ms,
            succeeded=succeeded,
            error_message=error_message[:500] if error_message else None,
        ))
        db.commit()

    def update_registry_status(self, db: Session, result: ConnectorResult) -> None:
        row = db.query(DataSourceRegistry).filter_by(provider_id=self.provider_id).first()
        if not row:
            return
        now = datetime.now(timezone.utc)
        row.connection_status = result.status.value
        if result.ok:
            row.last_success_at = now
            row.last_error = None
            row.data_freshness = "FRESH"
            row.auth_status = "VALID" if self.is_configured() else "NOT_REQUIRED"
        else:
            row.last_failure_at = now
            row.last_error = result.message[:500]
            if result.status == ProviderStatus.AUTHENTICATION_FAILED:
                row.auth_status = "INVALID"
            elif result.status == ProviderStatus.NOT_CONFIGURED:
                row.auth_status = "MISSING"
        row.updated_at = now
        db.commit()

    async def request_json(
        self,
        db: Session,
        url: str,
        method: str = "GET",
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        credits: float = 1.0,
        retries: int = 2,
        timeout: float = 12.0,
    ) -> tuple[Optional[Any], Optional[int], Optional[str]]:
        """Quota-aware HTTP request with exponential backoff and usage logging."""
        allowed, quota = self.check_quota(db)
        if not allowed:
            self.log_usage(db, url, method, http_status=429, credits_used=0.0, succeeded=False, error_message="Quota exhausted locally")
            return None, 429, f"Rate limit/quota exhausted: {quota}"

        last_err: Optional[str] = None
        for attempt in range(retries + 1):
            t0 = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                    resp = await client.request(method, url, params=params, headers=headers)
                latency = int((time.monotonic() - t0) * 1000)
                if resp.status_code == 429:
                    self.log_usage(db, url, method, 429, credits, latency, False, "HTTP 429 Rate Limited")
                    return None, 429, "Provider returned HTTP 429 Rate Limited."
                if resp.status_code in (401, 403):
                    self.log_usage(db, url, method, resp.status_code, credits, latency, False, f"HTTP {resp.status_code} Auth/Access denied")
                    return None, resp.status_code, f"HTTP {resp.status_code}: Authentication or access denied."
                resp.raise_for_status()
                self.log_usage(db, url, method, resp.status_code, credits, latency, True)
                return resp.json(), resp.status_code, None
            except httpx.TimeoutException as exc:
                last_err = f"Timeout contacting {url}: {exc}"
            except httpx.HTTPError as exc:
                last_err = f"HTTP error contacting {url}: {exc}"
            except ValueError as exc:
                last_err = f"Invalid JSON response from {url}: {exc}"
                break
            if attempt < retries:
                await asyncio.sleep(0.5 * (2 ** attempt))

        self.log_usage(db, url, method, None, credits, None, False, last_err)
        return None, None, last_err or "Unknown request error"
