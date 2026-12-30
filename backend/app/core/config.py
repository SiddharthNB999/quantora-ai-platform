"""Centralized application configuration loaded from environment variables.

Never hardcodes API keys, never silently substitutes models, and keeps all
private secrets strictly server-side.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: str = "development"
    app_name: str = "QUANTORA AI"
    app_version: str = "1.0.0"
    log_level: str = "INFO"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Security
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    credential_encryption_key: str = ""
    api_rate_limit_per_minute: int = 120

    # Database
    database_url: str = f"sqlite:///{ROOT_DIR / 'data' / 'quantora.db'}"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""

    # Gemini AI (server-side only; zero silent model substitution)
    gemini_api_key: str = ""
    gemini_model_id: str = "gemini-3.5-flash"

    # Dual Dataset Storage & Archival
    live_window_seconds: int = 300
    archive_interval_seconds: int = 300
    enable_background_scheduler: bool = True

    # Market Data Providers
    breeze_api_key: str = ""
    breeze_api_secret: str = ""
    breeze_session_token: str = ""

    nse_enable_public_ref: bool = False
    bse_enable_public_ref: bool = False

    truedata_enabled: bool = False
    truedata_username: str = ""
    truedata_password: str = ""

    alpaca_api_key: str = ""
    alpaca_api_secret: str = ""
    alpaca_data_feed: str = "iex"
    alpaca_paper_trading: bool = True
    alpaca_base_url: str = "https://paper-api.alpaca.markets"
    alpaca_data_url: str = "https://data.alpaca.markets"

    twelvedata_api_key: str = ""
    twelvedata_daily_limit: int = 800
    twelvedata_minute_limit: int = 8

    alphavantage_api_key: str = ""
    alphavantage_daily_limit: int = 25

    nasdaq_datalink_api_key: str = ""
    yahoo_manual_reference_only: bool = True

    # Economic & Government Data Sources
    fred_api_key: str = ""
    rbi_dbie_enabled: bool = False
    mospi_api_key: str = ""
    datagovin_api_key: str = ""
    bea_api_key: str = ""
    bls_api_key: str = ""
    worldbank_enabled: bool = True
    imf_enabled: bool = True

    # Filings
    sec_user_agent: str = ""

    # News
    gdelt_enabled: bool = True

    # Kaggle
    kaggle_username: str = ""
    kaggle_key: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_jwt_secret(self) -> str:
        if self.jwt_secret_key and self.jwt_secret_key != "CHANGE_ME_GENERATE_A_STRONG_RANDOM_SECRET":
            return self.jwt_secret_key
        # Ephemeral dev secret — never a static hardcoded production key
        return _EPHEMERAL_DEV_SECRET

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def upload_dir(self) -> Path:
        path = ROOT_DIR / "data" / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def secret_status_map(self) -> dict[str, bool]:
        """Return ONLY boolean configuration flags — never secret values."""
        return {
            "supabase_url": bool(self.supabase_url),
            "supabase_jwt_secret": bool(self.supabase_jwt_secret),
            "gemini_api_key": bool(self.gemini_api_key),
            "breeze_api_key": bool(self.breeze_api_key),
            "breeze_api_secret": bool(self.breeze_api_secret),
            "breeze_session_token": bool(self.breeze_session_token),
            "truedata_username": bool(self.truedata_username),
            "truedata_password": bool(self.truedata_password),
            "alpaca_api_key": bool(self.alpaca_api_key),
            "alpaca_api_secret": bool(self.alpaca_api_secret),
            "twelvedata_api_key": bool(self.twelvedata_api_key),
            "alphavantage_api_key": bool(self.alphavantage_api_key),
            "nasdaq_datalink_api_key": bool(self.nasdaq_datalink_api_key),
            "fred_api_key": bool(self.fred_api_key),
            "mospi_api_key": bool(self.mospi_api_key),
            "datagovin_api_key": bool(self.datagovin_api_key),
            "bea_api_key": bool(self.bea_api_key),
            "bls_api_key": bool(self.bls_api_key),
            "sec_user_agent": bool(self.sec_user_agent),
            "kaggle_username": bool(self.kaggle_username),
            "kaggle_key": bool(self.kaggle_key),
        }


_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)


@lru_cache
def get_settings() -> Settings:
    return Settings()
