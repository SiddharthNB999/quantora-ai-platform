"""Exchange trading calendars, sessions, holidays, and DST-aware timezone handling.

Explicitly models:
- India: NSE, BSE (Asia/Kolkata, IST UTC+05:30, no DST)
- United States: NASDAQ, NYSE (America/New_York, EST/EDT with automatic DST via zoneinfo)
- Global expansion placeholders (FX, Commodities, Macro)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, FrozenSet, Optional
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ExchangeCalendar:
    code: str
    name: str
    country: str
    currency: str
    timezone_name: str
    regular_open: time
    regular_close: time
    pre_market_open: Optional[time]
    after_hours_close: Optional[time]
    weekend_days: FrozenSet[int]  # 0=Mon .. 6=Sun
    holidays: FrozenSet[date]

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)


# Official published fixed/major exchange holidays (expandable via DB/calendar sync).
# Always disclose that holiday schedules should be verified against exchange circulars.
IN_HOLIDAYS_2025_2026: FrozenSet[date] = frozenset({
    # 2025
    date(2025, 1, 26), date(2025, 2, 26), date(2025, 3, 14), date(2025, 3, 31),
    date(2025, 4, 10), date(2025, 4, 14), date(2025, 4, 18), date(2025, 5, 1),
    date(2025, 8, 15), date(2025, 8, 27), date(2025, 10, 2), date(2025, 10, 21),
    date(2025, 10, 22), date(2025, 11, 5), date(2025, 12, 25),
    # 2026 (major national/known holidays; verify annual NSE/BSE circulars)
    date(2026, 1, 26), date(2026, 3, 3), date(2026, 3, 26), date(2026, 4, 3),
    date(2026, 4, 14), date(2026, 5, 1), date(2026, 8, 15), date(2026, 10, 2),
    date(2026, 10, 20), date(2026, 11, 9), date(2026, 11, 24), date(2026, 12, 25),
})

US_HOLIDAYS_2025_2026: FrozenSet[date] = frozenset({
    # 2025
    date(2025, 1, 1), date(2025, 1, 20), date(2025, 2, 17), date(2025, 4, 18),
    date(2025, 5, 26), date(2025, 6, 19), date(2025, 7, 4), date(2025, 9, 1),
    date(2025, 11, 27), date(2025, 12, 25),
    # 2026
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
})


EXCHANGE_CALENDARS: Dict[str, ExchangeCalendar] = {
    "NSE": ExchangeCalendar(
        code="NSE",
        name="National Stock Exchange of India",
        country="IN",
        currency="INR",
        timezone_name="Asia/Kolkata",
        regular_open=time(9, 15),
        regular_close=time(15, 30),
        pre_market_open=time(9, 0),
        after_hours_close=time(16, 0),
        weekend_days=frozenset({5, 6}),
        holidays=IN_HOLIDAYS_2025_2026,
    ),
    "BSE": ExchangeCalendar(
        code="BSE",
        name="Bombay Stock Exchange",
        country="IN",
        currency="INR",
        timezone_name="Asia/Kolkata",
        regular_open=time(9, 15),
        regular_close=time(15, 30),
        pre_market_open=time(9, 0),
        after_hours_close=time(16, 0),
        weekend_days=frozenset({5, 6}),
        holidays=IN_HOLIDAYS_2025_2026,
    ),
    "NASDAQ": ExchangeCalendar(
        code="NASDAQ",
        name="NASDAQ Stock Market",
        country="US",
        currency="USD",
        timezone_name="America/New_York",
        regular_open=time(9, 30),
        regular_close=time(16, 0),
        pre_market_open=time(4, 0),
        after_hours_close=time(20, 0),
        weekend_days=frozenset({5, 6}),
        holidays=US_HOLIDAYS_2025_2026,
    ),
    "NYSE": ExchangeCalendar(
        code="NYSE",
        name="New York Stock Exchange",
        country="US",
        currency="USD",
        timezone_name="America/New_York",
        regular_open=time(9, 30),
        regular_close=time(16, 0),
        pre_market_open=time(4, 0),
        after_hours_close=time(20, 0),
        weekend_days=frozenset({5, 6}),
        holidays=US_HOLIDAYS_2025_2026,
    ),
}


def get_calendar(exchange_code: str) -> ExchangeCalendar:
    code = exchange_code.upper().strip()
    if code not in EXCHANGE_CALENDARS:
        raise ValueError(f"Unsupported exchange code: {exchange_code}")
    return EXCHANGE_CALENDARS[code]


def is_trading_day(exchange_code: str, dt_or_date: date | datetime) -> bool:
    cal = get_calendar(exchange_code)
    d = dt_or_date.astimezone(cal.tz).date() if isinstance(dt_or_date, datetime) else dt_or_date
    return d.weekday() not in cal.weekend_days and d not in cal.holidays


def get_market_session_status(
    exchange_code: str,
    now_utc: Optional[datetime] = None,
) -> dict[str, object]:
    """Return timezone-aware session status for an exchange."""
    cal = get_calendar(exchange_code)
    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)
    local_dt = ref_utc.astimezone(cal.tz)
    local_date = local_dt.date()
    local_time = local_dt.time()

    if local_date.weekday() in cal.weekend_days:
        session = "CLOSED_WEEKEND"
    elif local_date in cal.holidays:
        session = "HOLIDAY"
    elif cal.regular_open <= local_time < cal.regular_close:
        session = "OPEN"
    elif cal.pre_market_open and cal.pre_market_open <= local_time < cal.regular_open:
        session = "PRE_MARKET"
    elif cal.after_hours_close and cal.regular_close <= local_time < cal.after_hours_close:
        session = "AFTER_HOURS"
    else:
        session = "CLOSED"

    next_td = next_trading_day(exchange_code, local_date if session in {"PRE_MARKET", "OPEN"} else local_date + timedelta(days=1))
    next_open_local = datetime.combine(next_td, cal.regular_open, tzinfo=cal.tz)

    return {
        "exchange": cal.code,
        "name": cal.name,
        "currency": cal.currency,
        "timezone": cal.timezone_name,
        "local_time": local_dt.isoformat(),
        "utc_time": ref_utc.isoformat(),
        "dst_active": bool(local_dt.dst() and local_dt.dst() != timedelta(0)),
        "session_status": session,
        "is_open": session == "OPEN",
        "regular_hours": f"{cal.regular_open.strftime('%H:%M')}–{cal.regular_close.strftime('%H:%M')} {local_dt.tzname()}",
        "next_session_open_utc": next_open_local.astimezone(timezone.utc).isoformat(),
    }


def next_trading_day(exchange_code: str, start_date: date) -> date:
    d = start_date
    for _ in range(30):
        if is_trading_day(exchange_code, d):
            return d
        d += timedelta(days=1)
    return d


def add_trading_days(exchange_code: str, start_date: date, trading_days: int) -> date:
    if trading_days <= 0:
        return start_date
    d = start_date
    counted = 0
    while counted < trading_days:
        d += timedelta(days=1)
        if is_trading_day(exchange_code, d):
            counted += 1
    return d


def floor_to_interval(dt: datetime, interval_seconds: int = 300) -> datetime:
    """Floor a timezone-aware datetime to the start of its exact interval bucket (e.g. 5m = 300s)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    epoch = int(dt_utc.timestamp())
    floored = (epoch // interval_seconds) * interval_seconds
    return datetime.fromtimestamp(floored, tz=timezone.utc)


def ceil_to_interval(dt: datetime, interval_seconds: int = 300) -> datetime:
    start = floor_to_interval(dt, interval_seconds)
    return start + timedelta(seconds=interval_seconds)


def to_utc(dt: datetime, source_timezone: str = "UTC") -> datetime:
    """Convert naive or aware datetime into UTC using explicit exchange/source timezone."""
    if dt.tzinfo is None:
        tz = ZoneInfo(source_timezone)
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)
