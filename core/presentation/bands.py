"""Exposure-band helpers: classification uses the library's unrounded values; rounding is for display only.

Library 0.2.1 (calculation version 2) reports `exact_attenuation_db` and `exposure_ratio_exact`; older libraries do not, and then the
rounded values are used exactly as before. Nothing here defines a threshold: the 0.3 / 0.7 bands belong to the library and the
"attenuation >= fade margin" test is the definition of the margin.
"""

from __future__ import annotations

from .edges import edge_text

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
    """Percent of the fade margin, one decimal; more only where one decimal would cross or land on a band edge (69.97, never 70.0)."""
    return edge_text(ratio, _EDGES, 1, scale=100.0)


def db_below_text(db: float, fade_db: float, d: int = 2) -> str:
    """dB with d decimals, more where needed to stay on the right side of 30 %, 70 % and the whole margin: 31.996 of 32 reads "31.996"."""
    if not fade_db > 0:
        return f"{db:.{d}f}"
    return edge_text(db / fade_db, _EDGES, d, scale=fade_db)


def fade_left_text(db_text: str, fade_db: float) -> str:
    """Fade margin remaining, worked from the dB value as shown, so that the two add up to the margin and a positive remainder never reads 0.0."""
    if db_text[:1] in "<>":
        return f"{'>' if db_text[0] == '<' else '<'}{round(fade_db - float(db_text[1:]), 6):g}"
    left = round(fade_db - float(db_text), 9)
    shown = len(db_text.partition(".")[2])
    start = min(6, max(shown, len(repr(float(fade_db)).partition(".")[2].rstrip("0"))))    # a margin of 32.004 dB keeps its decimals
    needed = next((n for n in range(start, 7) if left == 0 or round(left, n) != 0), 6)
    text = f"{left:.{needed}f}"
    if float(text) == 0:
        return text.lstrip("-")
    return text if left < 0 else f"+{text}"
