"""Shared conversions. The database uses fixed-width UTC, the UI uses local days."""
import json
import math
import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from dateutil import parser

from app.config import LOCAL_TZ


def now_utc() -> datetime:
    return datetime.now(UTC)


def stamp(moment: datetime | None = None) -> str:
    return (moment or now_utc()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_date(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, datetime):
            result = value
        elif isinstance(value, int | float) or re.fullmatch(r"[0-9]{10,13}(?:\.\d+)?", str(value)):
            ts = float(value)
            result = datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, UTC)
        else:
            result = parser.parse(str(value).strip())
        if result.tzinfo is None:
            result = result.replace(tzinfo=LOCAL_TZ)
        return result.astimezone(UTC)
    except (OverflowError, ValueError, TypeError, OSError):
        return None


def today() -> date:
    return now_utc().astimezone(LOCAL_TZ).date()


def day_range(day: date | None, days: int) -> tuple[str, str]:
    end = datetime.combine((day or today()) + timedelta(days=1), time.min, LOCAL_TZ)
    return stamp(end - timedelta(days=days)), stamp(end)


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=str)


def count(value: Any) -> int:
    """Accept native counts and copy/pasted 1.2K, 2万 or 3,245."""
    if value is None or isinstance(value, bool):
        return 0
    match = re.fullmatch(r"\+?(\d+(?:\.\d+)?)\s*([kmb万亿]?)",
                         str(value).strip().lower().replace(",", "").replace("，", ""))
    if not match:
        return 0
    number = float(match[1]) * {"":1,"k":1e3,"m":1e6,"b":1e9,"万":1e4,"亿":1e8}[match[2]]
    return min(int(number), 10**15) if math.isfinite(number) else 0
