"""Calendar keys in the app's time zone. The week starts on Saturday."""
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import config

_TZ = ZoneInfo(config.TIMEZONE)


def now_ts() -> int:
    return int(time.time())


def today(ts: int | None = None) -> date:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), _TZ).date()


def day_key(d: date) -> str:
    return d.isoformat()


def week_start(d: date) -> date:
    # Monday is 0, so Saturday is 5.
    return d - timedelta(days=(d.weekday() - 5) % 7)


def week_key(d: date) -> str:
    return week_start(d).isoformat()


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def period_keys(d: date) -> dict[str, str]:
    return {"d": day_key(d), "w": week_key(d), "m": month_key(d), "a": "all"}


def previous_months(d: date, count: int) -> list[str]:
    keys = []
    year, month = d.year, d.month
    for _ in range(count):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        keys.append(f"{year:04d}-{month:02d}")
    return keys
