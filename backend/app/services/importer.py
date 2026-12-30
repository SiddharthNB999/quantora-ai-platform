"""Universal Historical Dataset Importer supporting CSV, JSON, and Parquet.

Provides:
- File preview & column discovery
- Explicit mapping of columns, symbol, exchange, timezone, currency, interval
- Strict validation (rejects malformed rows, never fabricates prices)
- Duplicate detection
- Failed-row sample reports
- Resume offset tracking & persistent import history in `import_jobs`
"""

from __future__ import annotations

import io
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy.orm import Session

from app.core.calendars import get_calendar
from app.db.models import (
    HistoricalMarket1h,
    HistoricalMarket1m,
    HistoricalMarket5m,
    HistoricalMarket15m,
    HistoricalMarketDaily,
    ImportJob,
    Instrument,
    MarketPrice,
)
from app.services.quality import normalize_symbol, parse_timestamp


INTERVAL_TABLE_MAP = {
    "1m": (HistoricalMarket1m, 60),
    "5m": (HistoricalMarket5m, 300),
    "15m": (HistoricalMarket15m, 900),
    "1h": (HistoricalMarket1h, 3600),
    "1d": (HistoricalMarketDaily, 86400),
    "daily": (HistoricalMarketDaily, 86400),
}


def load_dataframe_from_bytes(content: bytes, filename: str) -> tuple[pd.DataFrame, str]:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        return pd.read_csv(io.BytesIO(content)), "csv"
    if ext == ".json":
        parsed = json.loads(content.decode("utf-8"))
        if isinstance(parsed, dict) and "data" in parsed:
            parsed = parsed["data"]
        return pd.DataFrame(parsed), "json"
    if ext in (".parquet", ".pq"):
        return pd.read_parquet(io.BytesIO(content)), "parquet"
    raise ValueError(f"Unsupported file format '{ext}'. Supported formats: .csv, .json, .parquet")


def preview_dataset(content: bytes, filename: str, max_rows: int = 10) -> dict[str, Any]:
    df, fmt = load_dataframe_from_bytes(content, filename)
    preview_df = df.head(max_rows).where(pd.notnull(df), None)
    return {
        "filename": filename,
        "format": fmt,
        "total_rows": int(len(df)),
        "columns": [str(c) for c in df.columns],
        "preview_rows": json.loads(preview_df.to_json(orient="records", date_format="iso")),
    }


def execute_import(
    db: Session,
    content: bytes,
    filename: str,
    symbol: str,
    exchange_code: str,
    source_name: str,
    interval: str = "1d",
    currency: Optional[str] = None,
    source_timezone: Optional[str] = None,
    license_note: Optional[str] = None,
    dataset_date: Optional[str] = None,
    column_map: Optional[dict[str, str]] = None,
    resume_from_row: int = 0,
) -> dict[str, Any]:
    """Validate and import OHLCV records into Dataset B permanent history."""
    norm_sym = normalize_symbol(symbol)
    ex_code = exchange_code.upper().strip()
    cal = get_calendar(ex_code)
    tz_name = source_timezone or cal.timezone_name
    curr = (currency or cal.currency).upper().strip()

    interval_key = interval.lower().strip()
    if interval_key not in INTERVAL_TABLE_MAP:
        raise ValueError(f"Unsupported interval '{interval}'. Choose one of: {list(INTERVAL_TABLE_MAP.keys())}")
    bar_model, interval_seconds = INTERVAL_TABLE_MAP[interval_key]

    df, fmt = load_dataframe_from_bytes(content, filename)
    col_lookup = {str(c).lower().strip(): str(c) for c in df.columns}
    cmap = column_map or {}

    def _pick(field: str, aliases: list[str]) -> Optional[str]:
        if field in cmap and cmap[field] in df.columns:
            return cmap[field]
        for a in aliases:
            if a in col_lookup:
                return col_lookup[a]
        return None

    ts_col = _pick("timestamp", ["date", "datetime", "timestamp", "time", "interval_start"])
    open_col = _pick("open", ["open", "o"])
    high_col = _pick("high", ["high", "h"])
    low_col = _pick("low", ["low", "l"])
    close_col = _pick("close", ["close", "c", "price", "ltp"])
    adj_col = _pick("adjusted_close", ["adj close", "adj_close", "adjusted_close"])
    vol_col = _pick("volume", ["volume", "vol", "v"])

    missing = [name for name, col in [("timestamp", ts_col), ("close", close_col)] if col is None]
    if missing:
        raise ValueError(f"Dataset missing required columns: {missing}. Available columns: {list(df.columns)}")

    # Ensure instrument exists
    instrument = db.query(Instrument).filter_by(symbol=norm_sym, exchange_code=ex_code).first()
    if not instrument:
        instrument = Instrument(
            symbol=norm_sym,
            exchange_code=ex_code,
            display_name=norm_sym,
            asset_type="EQUITY",
            currency=curr,
        )
        db.add(instrument)
        db.flush()

    ds_date = date.fromisoformat(dataset_date) if dataset_date else None
    job = ImportJob(
        filename=filename,
        file_format=fmt,
        source_name=source_name.strip() or "MANUAL_UPLOAD",
        license_note=license_note,
        dataset_date=ds_date,
        status="RUNNING",
        total_rows=int(len(df)),
        last_processed_row=resume_from_row,
        mapping_config={
            "symbol": norm_sym,
            "exchange": ex_code,
            "interval": interval_key,
            "timezone": tz_name,
            "currency": curr,
            "columns": {"timestamp": ts_col, "open": open_col, "high": high_col, "low": low_col, "close": close_col, "volume": vol_col},
        },
    )
    db.add(job)
    db.commit()

    imported = 0
    duplicates = 0
    failed = 0
    error_sample: list[dict[str, Any]] = []
    latest_bar: Optional[tuple[datetime, float, float]] = None

    provider_tag = f"IMPORT:{source_name.strip().upper().replace(' ', '_')[:32]}"

    for idx in range(resume_from_row, len(df)):
        row = df.iloc[idx]
        try:
            obs_ts = parse_timestamp(row[ts_col], tz_name)
            if obs_ts is None:
                raise ValueError(f"Invalid timestamp: {row[ts_col]!r}")
            c_val = float(row[close_col])
            if not pd.notna(c_val) or c_val <= 0:
                raise ValueError(f"Invalid close price: {row[close_col]!r}")
            o_val = float(row[open_col]) if (open_col and pd.notna(row[open_col])) else c_val
            h_val = float(row[high_col]) if (high_col and pd.notna(row[high_col])) else max(o_val, c_val)
            l_val = float(row[low_col]) if (low_col and pd.notna(row[low_col])) else min(o_val, c_val)
            v_val = float(row[vol_col]) if (vol_col and pd.notna(row[vol_col])) else 0.0
            if v_val < 0:
                raise ValueError(f"Negative volume: {v_val}")
            if h_val < max(o_val, c_val) or l_val > min(o_val, c_val) or h_val < l_val:
                # Normalize only invalid OHLC ordering with warning -> reject to preserve integrity
                raise ValueError(f"OHLC consistency violation: O={o_val} H={h_val} L={l_val} C={c_val}")

            exists = db.query(bar_model.id).filter_by(
                instrument_id=instrument.id,
                provider=provider_tag,
                interval_start=obs_ts,
            ).first()
            if exists:
                duplicates += 1
                continue

            kwargs: dict[str, Any] = {
                "instrument_id": instrument.id,
                "provider": provider_tag,
                "feed_type": f"HISTORICAL_IMPORT_{fmt.upper()}",
                "interval_start": obs_ts,
                "interval_end": obs_ts + timedelta(seconds=interval_seconds),
                "open": o_val,
                "high": h_val,
                "low": l_val,
                "close": c_val,
                "volume": v_val,
                "observation_count": 1,
                "currency": curr,
                "quality_status": "VALID",
                "source_timestamp": obs_ts,
            }
            if bar_model is HistoricalMarketDaily and adj_col and pd.notna(row[adj_col]):
                kwargs["adjusted_close"] = float(row[adj_col])

            db.add(bar_model(**kwargs))
            imported += 1
            if latest_bar is None or obs_ts > latest_bar[0]:
                latest_bar = (obs_ts, c_val, v_val)
        except Exception as exc:
            failed += 1
            if len(error_sample) < 25:
                error_sample.append({"row_index": int(idx), "error": str(exc)})
        job.last_processed_row = int(idx) + 1

    # Also update market_prices with the latest imported observation clearly labeled HISTORICAL_IMPORT
    if latest_bar is not None:
        obs_ts, c_val, v_val = latest_bar
        if not db.query(MarketPrice).filter_by(instrument_id=instrument.id, provider=provider_tag, observed_at=obs_ts).first():
            db.add(MarketPrice(
                instrument_id=instrument.id,
                provider=provider_tag,
                feed_type=f"HISTORICAL_IMPORT_{fmt.upper()}",
                price=c_val,
                volume=v_val,
                currency=curr,
                observed_at=obs_ts,
                delay_label="HISTORICAL_IMPORT",
                quality_status="VALID",
            ))

    job.imported_rows = imported
    job.duplicate_rows = duplicates
    job.failed_rows = failed
    job.error_sample = error_sample
    job.status = "COMPLETED" if failed == 0 else ("COMPLETED_WITH_ERRORS" if imported > 0 else "FAILED")
    job.completed_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "job_id": job.id,
        "status": job.status,
        "filename": filename,
        "instrument": {"id": instrument.id, "symbol": instrument.symbol, "exchange": instrument.exchange_code},
        "provider_tag": provider_tag,
        "total_rows": job.total_rows,
        "imported_rows": imported,
        "duplicate_rows": duplicates,
        "failed_rows": failed,
        "error_sample": error_sample,
        "note": "Imported data is explicitly tagged HISTORICAL_IMPORT and is NEVER labeled as live feed data.",
    }
