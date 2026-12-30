"""US and international market data connectors (Alpaca, Twelve Data, Alpha Vantage, Nasdaq Data Link, Yahoo)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.connectors.base import BaseConnector, ConnectorResult, ProviderStatus


class AlpacaConnector(BaseConnector):
    """E. Alpaca Market Data (free Basic plan uses IEX feed only — NOT consolidated SIP)."""

    provider_id = "alpaca"
    display_name = "Alpaca Market Data"
    supports_websocket = True
    minute_limit = 200
    delay_label = "IEX_FREE_PLAN_LIMITED"

    def is_configured(self) -> bool:
        return bool(self.settings.alpaca_api_key and self.settings.alpaca_api_secret)

    def _headers(self) -> dict[str, str]:
        return {
            "APCA-API-KEY-ID": self.settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": self.settings.alpaca_api_secret,
        }

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.NOT_CONFIGURED,
                message=(
                    "Set ALPACA_API_KEY and ALPACA_API_SECRET. Note: free Basic plans provide IEX "
                    "feed coverage only — NOT complete consolidated NASDAQ/NYSE SIP coverage."
                ),
            )
        feed = (self.settings.alpaca_data_feed or "iex").lower()
        url = f"{self.settings.alpaca_data_url.rstrip('/')}/v2/stocks/SPY/trades/latest"
        data, status_code, err = await self.request_json(db, url, headers=self._headers(), params={"feed": feed})
        if status_code in (401, 403):
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, err or "Alpaca auth failed", http_status=status_code)
        if status_code == 429:
            return ConnectorResult(False, self.provider_id, ProviderStatus.RATE_LIMITED, err or "Rate limited", http_status=429)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Unavailable", http_status=status_code)
        trade = data.get("trade", {})
        delay = "IEX_LIMITED" if feed == "iex" else "SIP_VERIFIED"
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE if feed == "iex" else ProviderStatus.CONNECTED,
            message=f"Alpaca API verified (feed={feed.upper()}). {'IEX represents partial US volume only.' if feed == 'iex' else 'Full feed active.'}",
            http_status=status_code,
            records=[{
                "symbol": "SPY",
                "exchange": "NYSE",
                "price": trade.get("p"),
                "volume": trade.get("s"),
                "observed_at": trade.get("t"),
                "feed_type": f"ALPACA_{feed.upper()}",
                "delay_label": delay,
                "currency": "USD",
            }] if trade.get("p") is not None else [],
            source_timestamp=trade.get("t"),
            delay_label=delay,
        )

    async def fetch_historical(
        self,
        db: Session,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        interval: str = "1Day",
    ) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Alpaca credentials not configured.")
        feed = (self.settings.alpaca_data_feed or "iex").lower()
        start = start_date or (datetime.now(timezone.utc) - timedelta(days=365)).date().isoformat()
        params = {"timeframe": interval, "start": start, "limit": 1000, "feed": feed, "adjustment": "all"}
        if end_date:
            params["end"] = end_date
        url = f"{self.settings.alpaca_data_url.rstrip('/')}/v2/stocks/{symbol.upper()}/bars"
        data, status_code, err = await self.request_json(db, url, headers=self._headers(), params=params)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Failed to fetch bars", http_status=status_code)
        bars = []
        for b in data.get("bars", []) or []:
            bars.append({
                "symbol": symbol.upper(),
                "interval_start": b["t"],
                "open": float(b["o"]),
                "high": float(b["h"]),
                "low": float(b["l"]),
                "close": float(b["c"]),
                "volume": float(b.get("v", 0)),
                "observation_count": int(b.get("n", 1)),
                "feed_type": f"ALPACA_{feed.upper()}",
                "currency": "USD",
            })
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE if feed == "iex" else ProviderStatus.CONNECTED,
            message=f"Retrieved {len(bars)} {interval} bars for {symbol.upper()} (feed={feed.upper()}).",
            records=bars,
            http_status=status_code,
            delay_label="IEX_LIMITED" if feed == "iex" else "SIP",
        )


class TwelveDataConnector(BaseConnector):
    """F. Twelve Data — credit-tracked free Basic tier."""

    provider_id = "twelvedata"
    display_name = "Twelve Data"
    supports_websocket = False  # Free Basic does not include continuous WS
    delay_label = "DELAYED_OR_EOD"

    def __init__(self, settings=None) -> None:
        super().__init__(settings)
        self.daily_limit = self.settings.twelvedata_daily_limit
        self.minute_limit = self.settings.twelvedata_minute_limit

    def is_configured(self) -> bool:
        return bool(self.settings.twelvedata_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.NOT_CONFIGURED,
                message="Set TWELVEDATA_API_KEY. Free Basic tier is credit-tracked (no continuous WebSocket assumed).",
            )
        url = "https://api.twelvedata.com/api_usage"
        data, status_code, err = await self.request_json(db, url, params={"apikey": self.settings.twelvedata_api_key}, credits=0.0)
        if status_code in (401, 403):
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, err or "Auth failed", http_status=status_code)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Error", http_status=status_code)
        if data.get("status") == "error":
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, str(data.get("message", "API error")), http_status=status_code)
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED,
            message="Twelve Data API key verified via /api_usage.",
            http_status=status_code,
            delay_label=self.delay_label,
            details=data,
        )

    async def fetch_historical(self, db: Session, symbol: str, start_date: Optional[str] = None, end_date: Optional[str] = None, interval: str = "1day") -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Twelve Data API key missing.")
        params = {"symbol": symbol, "interval": interval, "outputsize": 250, "apikey": self.settings.twelvedata_api_key}
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        data, status_code, err = await self.request_json(db, "https://api.twelvedata.com/time_series", params=params, credits=1.0)
        if err or not isinstance(data, dict) or data.get("status") == "error":
            msg = err or (data.get("message") if isinstance(data, dict) else "Invalid response")
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, str(msg), http_status=status_code)
        values = data.get("values", [])
        meta = data.get("meta", {})
        records = [{
            "symbol": symbol,
            "interval_start": v["datetime"],
            "open": float(v["open"]),
            "high": float(v["high"]),
            "low": float(v["low"]),
            "close": float(v["close"]),
            "volume": float(v.get("volume", 0) or 0),
            "currency": meta.get("currency", "USD"),
            "feed_type": "TWELVEDATA_TIME_SERIES",
        } for v in values]
        return ConnectorResult(True, self.provider_id, ProviderStatus.CONNECTED, f"Retrieved {len(records)} bars for {symbol}.", records=records, http_status=status_code, delay_label=self.delay_label)


class AlphaVantageConnector(BaseConnector):
    """G. Alpha Vantage — backup connector strictly enforcing free-tier daily quota (25 req/day)."""

    provider_id = "alphavantage"
    display_name = "Alpha Vantage"
    supports_websocket = False
    minute_limit = 5
    delay_label = "EOD_OR_DELAYED"

    def __init__(self, settings=None) -> None:
        super().__init__(settings)
        self.daily_limit = self.settings.alphavantage_daily_limit

    def is_configured(self) -> bool:
        return bool(self.settings.alphavantage_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.NOT_CONFIGURED,
                message="Set ALPHAVANTAGE_API_KEY (free tier limited to 25 requests/day).",
            )
        params = {"function": "GLOBAL_QUOTE", "symbol": "IBM", "apikey": self.settings.alphavantage_api_key}
        data, status_code, err = await self.request_json(db, "https://www.alphavantage.co/query", params=params)
        if status_code == 429:
            return ConnectorResult(False, self.provider_id, ProviderStatus.RATE_LIMITED, err or "Quota exhausted", http_status=429)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Error", http_status=status_code)
        if "Note" in data or "Information" in data:
            return ConnectorResult(False, self.provider_id, ProviderStatus.RATE_LIMITED, str(data.get("Information") or data.get("Note")), http_status=status_code)
        if "Error Message" in data:
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, str(data["Error Message"]), http_status=status_code)
        quote = data.get("Global Quote", {})
        return ConnectorResult(
            ok=bool(quote),
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED if quote else ProviderStatus.PARTIAL_COVERAGE,
            message="Alpha Vantage verified via GLOBAL_QUOTE (1 daily request consumed)." if quote else "Empty quote returned.",
            http_status=status_code,
            delay_label=self.delay_label,
            details={"symbol": quote.get("01. symbol"), "latest_day": quote.get("07. latest trading day")},
        )


class NasdaqDataLinkConnector(BaseConnector):
    """H. Nasdaq Data Link — financial & economic historical datasets."""

    provider_id = "nasdaq_datalink"
    display_name = "Nasdaq Data Link"
    supports_websocket = False
    delay_label = "HISTORICAL_DATASET"

    def is_configured(self) -> bool:
        return bool(self.settings.nasdaq_datalink_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.NOT_CONFIGURED,
                message="Set NASDAQ_DATALINK_API_KEY. Verify dataset-specific licensing (paid exchange feeds are not free).",
            )
        url = "https://data.nasdaq.com/api/v3/databases/WIKI/metadata.json"
        data, status_code, err = await self.request_json(db, url, params={"api_key": self.settings.nasdaq_datalink_api_key})
        if status_code in (401, 403):
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, err or "Auth failed", http_status=status_code)
        if err:
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err, http_status=status_code)
        return ConnectorResult(True, self.provider_id, ProviderStatus.CONNECTED, "Nasdaq Data Link metadata endpoint verified.", http_status=status_code, delay_label=self.delay_label)


class YahooFinanceConnector(BaseConnector):
    """I. Yahoo Finance — strictly supplementary manual reference ONLY."""

    provider_id = "yahoo_finance"
    display_name = "Yahoo Finance (Manual Ref)"
    supports_websocket = False
    delay_label = "UNOFFICIAL_MANUAL_ONLY"

    def is_configured(self) -> bool:
        return False

    async def test_connection(self, db: Session) -> ConnectorResult:
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.LICENSE_RESTRICTED,
            message=(
                "Yahoo Finance unofficial scraping is intentionally DISABLED for the automated "
                "production pipeline. Use authorized APIs (Alpaca/Twelve Data/Alpha Vantage) or "
                "verified manual CSV imports."
            ),
            delay_label=self.delay_label,
        )
