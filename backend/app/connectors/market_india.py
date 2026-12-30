"""Indian market data connectors (NSE/BSE/Breeze/TrueData).

Never fabricates prices, never claims BSE coverage from Breeze, never bypasses
exchange restrictions or commercial licensing.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.connectors.base import BaseConnector, ConnectorResult, ProviderStatus


class BreezeConnector(BaseConnector):
    """A. ICICI Direct Breeze API — official documented REST & WebSocket interface."""

    provider_id = "breeze"
    display_name = "ICICI Direct Breeze API"
    supports_websocket = True
    daily_limit = 5000
    minute_limit = 100
    delay_label = "REALTIME_WS_OR_HIST"

    BASE_URL = "https://api.icicidirect.com/breezeapi/api/v1"

    def is_configured(self) -> bool:
        return bool(
            self.settings.breeze_api_key
            and self.settings.breeze_api_secret
            and self.settings.breeze_session_token
        )

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.NOT_CONFIGURED,
                message=(
                    "Breeze credentials missing. Set BREEZE_API_KEY, BREEZE_API_SECRET, "
                    "and BREEZE_SESSION_TOKEN (generated daily via official ICICI Direct login). "
                    "Note: Breeze covers eligible NSE instruments; do not assume BSE coverage or "
                    "unrestricted 1-second history for every symbol."
                ),
            )
        # Official customerdetails endpoint confirms session validity without placing orders
        url = f"{self.BASE_URL}/customerdetails"
        data, status_code, err = await self.request_json(
            db,
            url,
            method="GET",
            params={"SessionToken": self.settings.breeze_session_token, "AppKey": self.settings.breeze_api_key},
        )
        if status_code in (401, 403):
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, err or "Auth failed", http_status=status_code)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Invalid response", http_status=status_code)
        if data.get("Status") == 200 or data.get("Success"):
            return ConnectorResult(
                ok=True,
                provider_id=self.provider_id,
                status=ProviderStatus.CONNECTED,
                message="ICICI Direct Breeze session verified via customerdetails endpoint.",
                http_status=status_code,
                delay_label=self.delay_label,
                details={"notes": "Eligible NSE equities/indices/F&O only; verify exchange permissions."},
            )
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.AUTHENTICATION_FAILED,
            message=str(data.get("Error") or "Breeze rejected session token."),
            http_status=status_code,
        )

    async def connect_websocket(self, symbols: list[str], on_message) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Configure Breeze API credentials before starting WebSocket feed.")
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE,
            message=(
                "Breeze Socket.IO live streaming adapter requires an active daily session token "
                "and verified eligible NSE instrument tokens from the official ICICI security master."
            ),
            details={"requested_symbols": symbols, "max_note": "Verify current Breeze subscription limits."},
        )


class NSEIndiaConnector(BaseConnector):
    """B. NSE India official exchange reference connector."""

    provider_id = "nse_india"
    display_name = "NSE India (Reference)"
    supports_websocket = False
    delay_label = "PUBLIC_REFERENCE_EOD"

    def is_configured(self) -> bool:
        return bool(self.settings.nse_enable_public_ref)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.LICENSE_RESTRICTED,
                message=(
                    "NSE India commercial/real-time feeds require licensed exchange authorization. "
                    "Public website endpoints are NOT an authorized real-time API. "
                    "Use Breeze API (if eligible) or authorized EOD CSV imports."
                ),
            )
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE,
            message=(
                "NSE reference mode enabled for metadata & official announcement links only. "
                "Unrestricted automated scraping of nseindia.com is intentionally disabled to respect exchange terms."
            ),
            delay_label=self.delay_label,
        )


class BSEIndiaConnector(BaseConnector):
    """C. BSE India independent reference connector (separate from NSE & Breeze)."""

    provider_id = "bse_india"
    display_name = "BSE India (Independent)"
    supports_websocket = False
    delay_label = "PUBLIC_REFERENCE_EOD"

    def is_configured(self) -> bool:
        return bool(self.settings.bse_enable_public_ref)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.LICENSE_RESTRICTED,
                message=(
                    "BSE India data is independent from NSE/Breeze. Commercial BSE feeds require "
                    "official licensing. Keep disabled or use authorized corporate announcement / EOD imports."
                ),
            )
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE,
            message="BSE independent reference connector enabled for metadata & CSV backfill; live scraping intentionally disabled.",
            delay_label=self.delay_label,
        )


class TrueDataConnector(BaseConnector):
    """D. TrueData optional connector — disabled until approved API access is verified."""

    provider_id = "truedata"
    display_name = "TrueData (Optional)"
    supports_websocket = True
    delay_label = "REALTIME_LICENSED"

    def is_configured(self) -> bool:
        return bool(self.settings.truedata_enabled and self.settings.truedata_username and self.settings.truedata_password)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.settings.truedata_enabled:
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.LICENSE_RESTRICTED,
                message=(
                    "TrueData is intentionally disabled until approved commercial API access is verified. "
                    "A charting terminal subscription does NOT grant API access."
                ),
            )
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Set TRUEDATA_USERNAME and TRUEDATA_PASSWORD.")
        url = "https://auth.truedata.in/token"
        data, status_code, err = await self.request_json(db, url, method="GET")
        if err:
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, err, http_status=status_code)
        return ConnectorResult(False, self.provider_id, ProviderStatus.PARTIAL_COVERAGE, "TrueData token endpoint reachable; complete OAuth POST verification with licensed API credentials.")
