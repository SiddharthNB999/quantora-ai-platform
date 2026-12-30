"""Filings, news, global events, and Kaggle dataset connectors."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.connectors.base import BaseConnector, ConnectorResult, ProviderStatus
from app.db.models import CompanyFiling, GlobalEvent, NewsArticle


EVENT_CATEGORY_KEYWORDS = {
    "Financial crisis": ["crash", "default", "bank run", "liquidity crisis", "collapse", "contagion"],
    "Geopolitical": ["war", "sanction", "missile", "border", "nato", "conflict", "tariff"],
    "Regulatory": ["sec ", "sebi", "rbi ", "regulation", "antitrust", "ban", "compliance", "penalty"],
    "Banking": ["bank", "fed ", "interest rate", "central bank", "repo rate", "credit", "deposit"],
    "Energy": ["oil", "opec", "crude", "gas", "renewable", "solar", "pipeline", "lng"],
    "Technology": ["ai ", "semiconductor", "chip", "cloud", "software", "cyber", "apple", "nvidia"],
    "Natural disaster": ["earthquake", "hurricane", "flood", "cyclone", "drought", "wildfire"],
    "Political": ["election", "parliament", "senate", "president", "minister", "budget", "policy"],
    "Corporate": ["earnings", "dividend", "merger", "acquisition", "ipo", "buyback", "guidance"],
    "Economic": ["gdp", "inflation", "cpi", "jobs", "unemployment", "recession", "pmi", "yield"],
}


def classify_event_category(text: str) -> str:
    lowered = f" {text.lower()} "
    for category, keywords in EVENT_CATEGORY_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return category
    return "Other"


class SECEdgarConnector(BaseConnector):
    """S. SEC EDGAR official API — requires compliant fair-access User-Agent."""

    provider_id = "sec_edgar"
    display_name = "SEC EDGAR"
    minute_limit = 600  # Fair access max 10 req/sec
    delay_label = "OFFICIAL_REGULATORY_FILINGS"

    def is_configured(self) -> bool:
        ua = self.settings.sec_user_agent.strip()
        return bool(ua and "@" in ua)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.NOT_CONFIGURED,
                message="Set SEC_USER_AGENT='QuantoraAI your-email@domain.com' per SEC fair-access policy.",
            )
        url = "https://data.sec.gov/submissions/CIK0000320193.json"  # Apple Inc. public filing index
        headers = {"User-Agent": self.settings.sec_user_agent, "Accept": "application/json"}
        data, status_code, err = await self.request_json(db, url, headers=headers)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "Unavailable", http_status=status_code)
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])[:5]
        dates = recent.get("filingDate", [])[:5]
        accessions = recent.get("accessionNumber", [])[:5]
        saved = 0
        for form, fdate, acc in zip(forms, dates, accessions):
            if not db.query(CompanyFiling).filter_by(accession_number=acc).first():
                acc_nodash = acc.replace("-", "")
                db.add(CompanyFiling(
                    provider=self.provider_id,
                    form_type=form,
                    accession_number=acc,
                    title=f"{data.get('name', 'AAPL')} Form {form}",
                    filed_at=datetime.fromisoformat(f"{fdate}T00:00:00+00:00"),
                    source_url=f"https://www.sec.gov/Archives/edgar/data/320193/{acc_nodash}/",
                ))
                saved += 1
        db.commit()
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED,
            message=f"SEC EDGAR verified for {data.get('name')} ({saved} recent filing links saved).",
            http_status=status_code,
            delay_label=self.delay_label,
        )


class IndianFilingsConnector(BaseConnector):
    """T. Indian Exchange Corporate Announcements (NSE/BSE/IR metadata)."""

    provider_id = "indian_filings"
    display_name = "Indian Exchange Filings"
    delay_label = "OFFICIAL_ANNOUNCEMENT_REF"

    def is_configured(self) -> bool:
        return bool(self.settings.nse_enable_public_ref or self.settings.bse_enable_public_ref)

    async def test_connection(self, db: Session) -> ConnectorResult:
        return ConnectorResult(
            ok=False,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE if self.is_configured() else ProviderStatus.NOT_CONFIGURED,
            message=(
                "Indian corporate announcements (annual reports, quarterly results, dividends, splits, M&A) "
                "must be sourced from authorized NSE/BSE feeds or official company IR releases. "
                "Unrestricted scraping is disabled."
            ),
            delay_label=self.delay_label,
        )


class GDELTConnector(BaseConnector):
    """U. GDELT Project 2.0 DOC API — public, zero API key required."""

    provider_id = "gdelt"
    display_name = "GDELT Project 2.0"
    minute_limit = 20
    delay_label = "PUBLIC_NEWS_DISCOVERY"

    def is_configured(self) -> bool:
        return bool(self.settings.gdelt_enabled)

    async def test_connection(self, db: Session) -> ConnectorResult:
        return await self.fetch_news(db, query="(stock market OR inflation OR central bank OR earnings)", max_records=15)

    async def fetch_news(self, db: Session, query: str = "(stock market OR economy)", max_records: int = 20) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(False, self.provider_id, ProviderStatus.NOT_CONFIGURED, "Enable GDELT_ENABLED=true.")
        url = "https://api.gdeltproject.org/api/v2/doc/doc"
        params = {"query": query, "mode": "ArtList", "maxrecords": max_records, "format": "json", "sort": "DateDesc"}
        data, status_code, err = await self.request_json(db, url, params=params, timeout=15.0)
        if status_code == 429:
            return ConnectorResult(False, self.provider_id, ProviderStatus.RATE_LIMITED, err or "GDELT rate limited (HTTP 429).", http_status=429)
        if err or not isinstance(data, dict):
            return ConnectorResult(False, self.provider_id, ProviderStatus.PROVIDER_UNAVAILABLE, err or "GDELT unavailable", http_status=status_code)
        articles = data.get("articles", []) or []
        saved_news = 0
        saved_events = 0
        for art in articles:
            title = (art.get("title") or "").strip()
            art_url = (art.get("url") or "").strip()
            if not title or not art_url:
                continue
            dedup_hash = hashlib.sha256(f"{title}|{art_url}".encode("utf-8")).hexdigest()
            cat = classify_event_category(title)
            pub_dt = None
            seendate = art.get("seendate")
            if seendate and len(seendate) >= 15:
                try:
                    pub_dt = datetime.strptime(seendate[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
                except ValueError:
                    pub_dt = None
            if not db.query(NewsArticle).filter_by(dedup_hash=dedup_hash).first():
                db.add(NewsArticle(
                    dedup_hash=dedup_hash,
                    provider=self.provider_id,
                    title=title,
                    source_name=art.get("domain"),
                    source_url=art_url,
                    language=art.get("language", "en"),
                    category=cat,
                    published_at=pub_dt,
                    verification_status="DISCOVERED_UNVERIFIED",
                ))
                saved_news += 1
            if not db.query(GlobalEvent).filter_by(dedup_hash=dedup_hash).first() and cat != "Other":
                db.add(GlobalEvent(
                    dedup_hash=dedup_hash,
                    provider=self.provider_id,
                    category=cat,
                    title=title,
                    country=art.get("sourcecountry"),
                    published_at=pub_dt,
                    source_url=art_url,
                    relevance_notes="Auto-classified by keyword rules; verify source before drawing financial conclusions.",
                    verification_status="DISCOVERED_UNVERIFIED",
                ))
                saved_events += 1
        db.commit()
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.CONNECTED,
            message=f"GDELT 2.0 verified. Discovered {len(articles)} articles ({saved_news} news & {saved_events} events newly stored).",
            http_status=status_code,
            delay_label=self.delay_label,
        )


class KaggleConnector(BaseConnector):
    """V. Kaggle Datasets — supports manual CSV/Parquet uploads with provenance tracking."""

    provider_id = "kaggle"
    display_name = "Kaggle Datasets"
    delay_label = "HISTORICAL_DATASET_UPLOAD"

    def is_configured(self) -> bool:
        return bool(self.settings.kaggle_username and self.settings.kaggle_key)

    async def test_connection(self, db: Session) -> ConnectorResult:
        if not self.is_configured():
            return ConnectorResult(
                ok=False,
                provider_id=self.provider_id,
                status=ProviderStatus.PARTIAL_COVERAGE,
                message=(
                    "Manual CSV/Parquet upload via the Historical Dataset Importer is READY. "
                    "Optional API downloads require KAGGLE_USERNAME and KAGGLE_KEY."
                ),
                delay_label=self.delay_label,
            )
        return ConnectorResult(
            ok=True,
            provider_id=self.provider_id,
            status=ProviderStatus.PARTIAL_COVERAGE,
            message="Kaggle credentials present. Always record dataset license and date; never treat Kaggle files as live data.",
            delay_label=self.delay_label,
        )
