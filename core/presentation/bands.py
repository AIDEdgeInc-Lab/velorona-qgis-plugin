"""Exposure-band helpers: classification uses the library's unrounded values; rounding is for display only.

Library 0.2.1 (calculation version 2) reports `exact_attenuation_db` and `exposure_ratio_exact`; older libraries do not, and then the
rounded values are used exactly as before. Nothing here defines a threshold: the 0.3 / 0.7 bands belong to the library and the
"attenuation >= fade margin" test is the definition of the margin.
"""

from __future__ import annotations

_EDGES = (30.0, 70.0, 100.0)    # percent of the fade margin


def exact_attenuation_db(exp) -> float:
    att = exp.attenuation
    v = getattr(att, "exact_attenuation_db", None)
    # a library without the field, or an object built by hand with the default 0.0, falls back to the rounded value
    return att.predicted_attenuation_db if v is None or (v == 0.0 and att.predicted_attenuation_db > 0.0) else v


def exact_ratio(exp) -> float:
    v = getattr(exp, "exposure_ratio_exact", None)
    return exp.exposure_ratio if v is None or (v == 0.0 and exp.exposure_ratio > 0.0) else v


def _band(pct: float) -> int:
    return sum(1 for e in _EDGES if pct >= e)


def ratio_pct_text(ratio: float) -> str:
    """Percent of the fade margin, one decimal; more decimals only where one decimal would cross a band edge (69.97, never 70.0)."""
    pct = ratio * 100.0
    for d in (1, 2, 3, 4):
        t = f"{pct:.{d}f}"
        if _band(float(t)) == _band(pct):
            return t
    return f"{int(pct * 1e4) / 1e4:.4f}"


def db_below_text(db: float, fade_db: float, d: int = 2) -> str:
    """dB with d decimals, never rounded up to the fade margin when the unrounded value is below it."""
    t = f"{db:.{d}f}"
    if db < fade_db and float(t) >= fade_db:
        f = 10 ** d
        return f"{int(db * f) / f:.{d}f}"
    return t
