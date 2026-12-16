"""Licence expiry and the data pack's own review flags, for US records that carry them. Same words as Velorona Map's "FCC record review".

About the licence record only: never a weather or terrain status, and never a statement about whether a link is operating. A flag without
an entry below is printed by its own name; no FCC code is defined here."""

from __future__ import annotations

from datetime import date
from typing import Optional

from .record_source import is_fcc

SCOPE = "About the licence record only: not a weather or terrain result, and not a sign of whether the link is operating."

FLAG_TEXT = {
    "long_path_review": "The path on record is longer than 250 km. Check the filed coordinates.",
    "endpoint_outside_expected_region": "An endpoint is outside the areas where US licences normally are. Check the filed coordinates.",
    "outside_expected_region": "This location is outside the areas where US licences normally are. Check the filed coordinates.",
    "no_frequency": "The record lists no frequency for this path.",
    "unusual_frequency": "A filed frequency is outside the usual 0.9 to 100 GHz range.",
    "expiration_before_source_date": "The expiry date on record is earlier than the FCC file date.",
    "licence_date_missing_or_unparseable": "A grant or expiry date is missing or unreadable in the record.",
}


def _text(attrs, key: str) -> str:
    value = attrs.get(key)
    return "" if value is None or str(value) == "NULL" else str(value)


def _flags(attrs) -> list:
    return [f.strip() for f in _text(attrs, "flags").split(",") if f.strip()]


def needs_attention(attrs, today: Optional[str] = None) -> bool:
    attrs = attrs or {}
    expiry = _text(attrs, "expiration_date")
    return is_fcc(attrs) and (bool(_flags(attrs)) or bool(expiry) and expiry < (today or date.today().isoformat()))


def lines(attrs, today: Optional[str] = None) -> list:
    """Sentences for one record; empty for a record that is not from the FCC or carries neither a date nor a flag."""
    attrs = attrs or {}
    if not is_fcc(attrs):
        return []
    expiry = _text(attrs, "expiration_date")
    passed = bool(expiry) and expiry < (today or date.today().isoformat())
    out = []
    if passed:
        out.append(f"Expiry date on record ({expiry}) has passed. The FCC file dated {_text(attrs, 'source_file_updated') or 'unknown'} "
                   "still lists this licence as active.")
    elif expiry:
        out.append(f"Licence expiry date on record: {expiry}.")
    out += [FLAG_TEXT.get(f, f"Flagged in the data pack: {f}.") for f in _flags(attrs)
            if not (passed and f == "expiration_before_source_date")]
    return out + [SCOPE] if out else []
