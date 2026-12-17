"""Exposure-band helpers: classification uses the library's unrounded values; rounding is for display only.

Library 0.2.1 (calculation version 2) reports `exact_attenuation_db` and `exposure_ratio_exact`; older libraries do not, and then the
rounded values are used exactly as before. Nothing here defines a threshold: the 0.3 / 0.7 bands belong to the library and the
"attenuation >= fade margin" test is the definition of the margin.
"""

from __future__ import annotations

import math

_EDGES = (0.3, 0.7, 1.0)       # share of the fade margin


def exact_attenuation_db(exp) -> float:
    att = exp.attenuation
    v = getattr(att, "exact_attenuation_db", None)
    # a library without the field, or an object built by hand with the default 0.0, falls back to the rounded value
    return att.predicted_attenuation_db if v is None or (v == 0.0 and att.predicted_attenuation_db > 0.0) else v


def exact_ratio(exp) -> float:
    v = getattr(exp, "exposure_ratio_exact", None)
    return exp.exposure_ratio if v is None or (v == 0.0 and exp.exposure_ratio > 0.0) else v


def _band(ratio: float) -> int:
    return sum(1 for e in _EDGES if ratio >= e)


def ratio_pct_text(ratio: float) -> str:
    """Percent of the fade margin, one decimal; more decimals only where one decimal would cross a band edge (69.97, never 70.0)."""
    pct = ratio * 100.0
    for d in (1, 2, 3, 4):
        t = f"{pct:.{d}f}"
        if _band(float(t) / 100.0) == _band(ratio):
            return t
    return f"{int(pct * 1e4) / 1e4:.4f}"


def _db_band(db: float, fade_db: float) -> int:
    """The band of a dB value, by the same division the library classifies with."""
    return _band(db / fade_db) if fade_db > 0 else 0


def db_below_text(db: float, fade_db: float, d: int = 2) -> str:
    """dB with d decimals that stays in the same band (30 %, 70 %, the whole margin) as the unrounded value: 31.996 of 32 is never "32.0",
    22.39 of 32 is never "22.4". More decimals are used only where d would cross a band edge. As Velorona Map's dbBelowText at the margin."""
    want = _db_band(db, fade_db)
    for places in range(d, 5):
        t = f"{db:.{places}f}"
        if _db_band(float(t), fade_db) == want:
            return t
        if places >= 2:
            f = 10 ** places
            for cut in (math.floor(db * f), math.ceil(db * f)):     # down first: a value under an edge is shown under it
                t = f"{cut / f:.{places}f}"
                if _db_band(float(t), fade_db) == want:
                    return t
    return repr(float(db))


def fade_left_text(db_text: str, fade_db: float) -> str:
    """Fade margin remaining, worked from the dB value as shown, so that the two add up to the margin and a positive remainder never reads 0.0."""
    left = round(fade_db - float(db_text), 9)
    shown = len(db_text.partition(".")[2])
    start = min(4, max(shown, len(repr(float(fade_db)).partition(".")[2].rstrip("0"))))    # a margin of 32.004 dB keeps its decimals
    needed = next((n for n in range(start, 5) if left == 0 or round(left, n) != 0), 4)
    text = f"{left:.{needed}f}"
    if float(text) == 0:
        return text.lstrip("-")
    return text if left < 0 else f"+{text}"
