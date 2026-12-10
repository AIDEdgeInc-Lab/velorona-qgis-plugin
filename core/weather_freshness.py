"""Velorona Map's rule for the readings behind a weather verdict (web/mwexposure.js endpointReading, evidence standard Stage 1).

The two endpoint readings drive the verdict, so both must be current: the older one decides. A reading older than 2 h, without a time, or more
than 1 h ahead of the clock withholds the verdict; the numbers are still calculated and shown. Open-Meteo gives ``current.time`` in the site's
own time (timezone=auto), so a reading is dated only when the provider also said its UTC offset. Pure Python; the library has no such rule."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional, Tuple

OLD_S = 2 * 3600
FUTURE_S = 3600
UNDATED = "Reading time not reported. Weather verdict withheld."
SHOWN_NOTE = "The older of the two endpoint readings."
NOT_CURRENT = "The numbers come from that reading and are not a current verdict."


def utc_time(timestamp, utc_offset_seconds) -> Optional[datetime]:
    """The reading's UTC time, or None when it cannot be known: no time, unreadable, or a site-local time with no offset."""
    try:
        moment = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if moment.tzinfo is None:
            if utc_offset_seconds is None:
                return None
            moment = moment.replace(tzinfo=timezone(timedelta(seconds=utc_offset_seconds)))
        return moment.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def endpoint_reading(readings: Iterable[Tuple[object, object]], now: float) -> Tuple[Optional[str], Optional[str]]:
    """``readings`` = (timestamp, utc offset or None) per endpoint; ``now`` is a Unix time.
    Returns (the older reading's UTC time "YYYY-MM-DDTHH:MM:SSZ" or None, the sentence that withholds the verdict or None)."""
    times = [utc_time(ts, offset) for ts, offset in readings]
    if not times or any(t is None or t.timestamp() - now > FUTURE_S for t in times):
        return None, UNDATED
    oldest = min(times)
    reading_utc = oldest.strftime("%Y-%m-%dT%H:%M:%SZ")
    age = now - oldest.timestamp()
    if age <= OLD_S:
        return reading_utc, None
    day = oldest.strftime("%Y-%m-%d")
    day_text = "" if day == datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d") else day + " "
    return reading_utc, f"Reading {int(age // 3600)} h old ({day_text}{oldest.strftime('%H:%M')} UTC). Weather verdict withheld."


def reading_shown(reading_utc: Optional[str]) -> str:
    return f"{reading_utc[:10]} {reading_utc[11:16]} UTC" if reading_utc else "time not reported"
