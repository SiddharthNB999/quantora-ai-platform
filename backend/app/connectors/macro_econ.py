"""Economic and government data connectors (FRED, ALFRED, RBI, MoSPI, data.gov.in, BEA, BLS, World Bank, IMF)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.connectors.base import BaseConnector, ConnectorResult, ProviderStatus
from app.db.models import EconomicIndicator, EconomicVintage


class FREDConnector(BaseConnector):
    """J. Federal Reserve Economic Data (FRED API)."""

    provider_id = "fred"
    display_name = "FRED (Federal Reserve)"
    minute_limit = 60
    delay_label = "OFFICIAL_MACRO_SCHEDULE"

    def is_configured(self) -> bool:
        return bool(self.settings.fred_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Set FRED_API_KEY (free key available at fred.stlouisfed.org).")
        params = {"series_id": "CPIAUCSL", "api_key": self.settings.fred_api_key, "file_type": "json", "limit": 1, "sort_order": "desc"}
        data, status_code, err = await self.request_json(db, "https://api.stlouisfed.org/fred/series/observations", params=params)
        if status_code in (400, 401, 403):
            return ConnectorResult(False, self.provider_id, ProviderStatus.AUTHENTICATION_FAILED, err or "Invalid FRED key", http_status=status_code)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Unavailable", http_status=status_code)
        obs = data.get("observations", [])
        return ConnectorResult(
            ok=bool(obs),
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED if obs else ProviderStatus.PARTIAL_COVERAGE,
            message=f"FRED connected. Latest CPIAUCSL observation: {obs[0]['date']} = {obs[0]['value']}" if obs else "Connected, no observations.",
            http_status=status_code,
            source_timestamp=obs[0]["date"] if obs else None,
            delay_label=self.delay_label,
        )

    async def sync_series(self, db: Session, series_id: str, title: str, country: str = "US", category: str = "Macro", unit: str = "", limit: int = 120) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "FRED_API_KEY required.")
        params = {"series_id": series_id, "api_key": self.settings.fred_api_key, "file_type": "json", "limit": limit, "sort_order": "desc"}
        data, status_code, err = await self.request_json(db, "https://api.stlouisfed.org/fred/series/observations", params=params)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Failed", http_status=status_code)
        saved = 0
        for row in data.get("observations", []):
            raw_val = row.get("value")
            if raw_val in (None, ".", ""):
                continue
            obs_date = date.fromisoformat(row["date"])
            val = float(raw_val)
            exists = db.query(EconomicIndicator).filter_by(provider=self.provider_id, series_id=series_id, observation_date=obs_date).first()
            if not exists:
                db.add(EconomicIndicator(
                    provider=self.provider_id,
                    series_id=series_id,
                    country=country,
                    title=title,
                    category=category,
                    unit=unit,
                    observation_date=obs_date,
                    value=val,
                    source_url=f"https://fred.stlouisfed.org/series/{series_id}",
                ))
                saved += 1
        db.commit()
        return ConnectorResult(True, self.provider_id, ProviderStatus.CONNECTED, f"Synced {saved} new observations for {series_id}.", http_status=status_code, delay_label=self.delay_label)


class ALFREDConnector(BaseConnector):
    """K. ALFRED — Point-in-time historical economic vintages (prevents look-ahead bias)."""

    provider_id = "alfred"
    display_name = "ALFRED (Macro Vintages)"
    delay_label = "POINT_IN_TIME_VINTAGE"

    def is_configured(self) -> bool:
        return bool(self.settings.fred_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Uses FRED_API_KEY for ALFRED vintage queries.")
        params = {
            "series_id": "GDP",
            "api_key": self.settings.fred_api_key,
            "file_type": "json",
            "realtime_start": "2020-01-01",
            "limit": 1,
            "sort_order": "desc",
        }
        data, status_code, err = await self.request_json(db, "https://api.stlouisfed.org/fred/series/observations", params=params)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Unavailable", http_status=status_code)
        obs = data.get("observations", [])
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED,
            message=f"ALFRED vintage endpoint verified ({len(obs)} vintage sample returned).",
            http_status=status_code,
            delay_label=self.delay_label,
        )

    def store_vintage(self, db: Session, series_id: str, observation_date: date, vintage_date: date, value: Optional[float]) -> bool:
        existing = db.query(EconomicVintage).filter_by(
            provider=self.provider_id,
            series_id=series_id,
            observation_date=observation_date,
            vintage_date=vintage_date,
        ).first()
        if existing:
            return False
        prior = db.query(EconomicVintage).filter(
            EconomicVintage.provider == self.provider_id,
            EconomicVintage.series_id == series_id,
            EconomicVintage.observation_date == observation_date,
            EconomicVintage.vintage_date < vintage_date,
        ).first()
        db.add(EconomicVintage(
            provider=self.provider_id,
            series_id=series_id,
            observation_date=observation_date,
            vintage_date=vintage_date,
            value=value,
            revision_flag=prior is not None,
        ))
        db.commit()
        return True


class RBIConnector(BaseConnector):
    """L. RBI Database on Indian Economy (DBIE)."""

    provider_id = "rbi_dbie"
    display_name = "RBI Database (DBIE)"
    delay_label = "OFFICIAL_PUBLICATION_SCHEDULE"

    def is_configured(self) -> bool:
        return bool(self.settings.rbi_dbie_enabled)

    async def test_connection(self, db: Session) -> ConnectorResult:
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE if self.is_configured() else ProviderStatus.NOT_CONFIGURED,
            message=(
                "RBI DBIE does not expose an unrestricted real-time JSON API for all series. "
                "Import official CSV/Excel releases via the Historical Dataset Importer to preserve "
                "publication dates and revision metadata."
            ),
            delay_label=self.delay_label,
        )


class MoSPIConnector(BaseConnector):
    """M. MoSPI eSankhyiki (Indian CPI, GDP, IIP)."""

    provider_id = "mospi"
    display_name = "MoSPI eSankhyiki"
    delay_label = "OFFICIAL_RELEASE_SCHEDULE"

    def is_configured(self) -> bool:
        return bool(self.settings.mospi_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Configure MOSPI_API_KEY or import authorized eSankhyiki CSV releases.")
        return ConnectorResult(False, self.provider_id, ProviderStatus.PARTIAL_COVERAGE, "MoSPI key recorded; dataset-specific endpoints require verification per release code.")


class DataGovInConnector(BaseConnector):
    """N. data.gov.in Open Government Data Platform India."""

    provider_id = "datagovin"
    display_name = "data.gov.in (OGD India)"
    delay_label = "DEPARTMENT_UPDATE_SCHEDULE"

    def is_configured(self) -> bool:
        return bool(self.settings.datagovin_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Set DATAGOVIN_API_KEY (free registration at data.gov.in).")
        return ConnectorResult(False, self.provider_id, ProviderStatus.PARTIAL_COVERAGE, "data.gov.in key configured; supply a specific resource_id to fetch official departmental datasets.")


class BEAConnector(BaseConnector):
    """O. US Bureau of Economic Analysis (BEA)."""

    provider_id = "bea"
    display_name = "US BEA"
    delay_label = "QUARTERLY_OR_MONTHLY_RELEASE"

    def is_configured(self) -> bool:
        return bool(self.settings.bea_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Set BEA_API_KEY (free registration at apps.bea.gov).")
        params = {"UserID": self.settings.bea_api_key, "method": "GETDATASETLIST", "ResultFormat": "JSON"}
        data, status_code, err = await self.request_json(db, "https://apps.bea.gov/api/data", params=params)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Unavailable", http_status=status_code)
        datasets = data.get("BEAAPI", {}).get("Results", {}).get("Dataset", [])
        return ConnectorResult(bool(datasets), self.provider_id, ProviderStatus.CONNECTED if datasets else ProviderStatus.AUTHENTICATION_FAILED, f"BEA verified ({len(datasets)} datasets accessible).", http_status=status_code, delay_label=self.delay_label)


class BLSConnector(BaseConnector):
    """P. US Bureau of Labor Statistics (BLS)."""

    provider_id = "bls"
    display_name = "US BLS"
    delay_label = "MONTHLY_RELEASE_SCHEDULE"

    def is_configured(self) -> bool:
        return bool(self.settings.bls_api_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Set BLS_API_KEY for higher v2 quotas (free registration at bls.gov/developers).")
        url = "https://api.bls.gov/publicAPI/v2/timeseries/data/CUSR0000SA0"
        data, status_code, err = await self.request_json(db, url)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Unavailable", http_status=status_code)
        ok = data.get("status") == "REQUEST_SUCCEEDED"
        return ConnectorResult(ok, self.provider_id, ProviderStatus.CONNECTED if ok else ProviderStatus.PROVIDER_UNAVAILABLE, f"BLS status: {data.get('status')}", http_status=status_code, delay_label=self.delay_label)


class WorldBankConnector(BaseConnector):
    """Q. World Bank Open Data API — public, no API key required."""

    provider_id = "worldbank"
    display_name = "World Bank Open Data"
    delay_label = "ANNUAL_OR_QUARTERLY_PUBLIC"

    def is_configured(self) -> bool:
        return bool(self.settings.worldbank_enabled)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Enable WORLDBANK_ENABLED=true.")
        url = "https://api.worldbank.org/v2/country/IND;USA/indicator/NY.GDP.MKTP.KD.ZG"
        data, status_code, err = await self.request_json(db, url, params={"format": "json", "per_page": 6})
        if err or not isinstance(data, list) or len(data) < 2:
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "World Bank API unavailable", http_status=status_code)
        rows = data[1] or []
        saved = 0
        records = []
        for item in rows:
            val = item.get("value")
            yr = item.get("date")
            country = item.get("countryiso3code", "")
            if val is None or not yr:
                continue
            obs_date = date(int(yr), 12, 31)
            series_id = f"WB_GDP_GROWTH_{country}"
            if not db.query(EconomicIndicator).filter_by(provider=self.provider_id, series_id=series_id, observation_date=obs_date).first():
                db.add(EconomicIndicator(
                    provider=self.provider_id,
                    series_id=series_id,
                    country=country,
                    title=f"GDP growth (annual %) — {item.get('country', {}).get('value', country)}",
                    category="GDP",
                    frequency="ANNUAL",
                    unit="%",
                    observation_date=obs_date,
                    value=float(val),
                    source_url="https://data.worldbank.org/indicator/NY.GDP.MKTP.KD.ZG",
                ))
                saved += 1
            records.append({"country": country, "year": yr, "value": float(val)})
        db.commit()
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED,
            message=f"World Bank Open Data verified. Retrieved {len(records)} GDP observations ({saved} newly stored).",
            records=records,
            http_status=status_code,
            delay_label=self.delay_label,
        )


class IMFConnector(BaseConnector):
    """R. IMF DataMapper API — public, no API key required."""

    provider_id = "imf"
    display_name = "IMF DataMapper"
    delay_label = "OFFICIAL_PUBLIC_SCHEDULE"

    def is_configured(self) -> bool:
        return bool(self.settings.imf_enabled)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Enable IMF_ENABLED=true.")
        url = "https://www.imf.org/external/datamapper/api/v1/PCPIPCH/IND/USA"
        data, status_code, err = await self.request_json(db, url)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "IMF API unavailable", http_status=status_code)
        vals = data.get("values", {}).get("PCPIPCH", {})
        saved = 0
        for iso, series in vals.items():
            if iso not in ("IND", "USA"):
                continue
            for yr_str, v in list(series.items())[-5:]:
                if v is None:
                    continue
                try:
                    yr = int(yr_str)
                except ValueError:
                    continue
                obs_date = date(yr, 12, 31)
                series_id = f"IMF_CPI_{iso}"
                if not db.query(EconomicIndicator).filter_by(provider=self.provider_id, series_id=series_id, observation_date=obs_date).first():
                    db.add(EconomicIndicator(
                        provider=self.provider_id,
                        series_id=series_id,
                        country=iso,
                        title=f"IMF Inflation rate (CPI %) — {iso}",
                        category="Inflation",
                        frequency="ANNUAL",
                        unit="%",
                        observation_date=obs_date,
                        value=float(v),
                        source_url="https://www.imf.org/external/datamapper/PCPIPCH@WEO",
                    ))
                    saved += 1
        db.commit()
        return ConnectorResult(
            ok=bool(vals),
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED if vals else ProviderStatus.PARTIAL_COVERAGE,
            message=f"IMF DataMapper verified for IND/USA inflation ({saved} newly stored).",
            http_status=status_code,
            delay_label=self.delay_label,
        )
