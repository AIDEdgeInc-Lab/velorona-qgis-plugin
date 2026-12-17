"""Rounding for display that never contradicts a classification (2.1.2).

A status is decided on the unrounded value. A shown number gets the usual decimals, and MORE decimals only where the usual ones would put it on the
other side of a boundary, or make a value that is off a boundary read as exactly that boundary. It is always an ordinary rounding of the real value
(never truncated); where even six decimals are not enough it is written as an inequality ("<32"). Display only: nothing here is used to decide."""

from __future__ import annotations

import math
from typing import Iterable, Sequence, Tuple

MOST = 6    # decimals before an inequality is used instead


def _fixed(value: float, places: int) -> str:
    text = f"{value:.{places}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def _on(value: float, edge: float) -> bool:
    return math.isclose(value, edge, rel_tol=1e-12, abs_tol=1e-12)


def _agrees(shown: float, value: float, edge: float) -> bool:
    return (shown >= edge) == (value >= edge) and (shown != edge or _on(value, edge))     # every boundary belongs to the band above it


def places_for(value: float, edges: Iterable[float], decimals: int, scale: float = 1.0) -> int:
    """The decimals needed to show ``value * scale`` truthfully against ``edges`` (given in the units of ``value``); MOST + 1 when none is enough."""
    edges = tuple(edges)
    for places in range(decimals, MOST + 1):
        shown = float(f"{value * scale:.{places}f}") / scale
        if all(_agrees(shown, value, e) for e in edges):
            return places
    return MOST + 1


def edge_text(value: float, edges: Sequence[float], decimals: int = 1, scale: float = 1.0) -> str:
    """``value * scale`` as text. ``edges`` are the classification boundaries, in the units of ``value``."""
    if not math.isfinite(value):
        return f"{value * scale:.{decimals}f}"
    places = places_for(value, edges, decimals, scale)
    if places <= MOST:
        return _fixed(value * scale, places)
    shown = float(f"{value * scale:.{MOST}f}") / scale
    edge = next(e for e in edges if not _agrees(shown, value, e))
    return f"{'<' if value < edge else '>'}{round(edge * scale, MOST):g}"


def pair_places(a: float, b: float, decimals: int = 1) -> int:
    """Decimals at which two measured values compare the same way as the unrounded ones (12.79 m available against 12.83 m required)."""
    want = (a > b) - (a < b)
    for places in range(decimals, MOST + 1):
        x, y = float(f"{a:.{places}f}"), float(f"{b:.{places}f}")
        if _on(a, b) or ((x > y) - (x < y)) == want:
            return places
    return MOST


def pair_text(a: float, b: float, decimals: int = 1) -> Tuple[str, str]:
    places = pair_places(a, b, decimals)
    return _fixed(a, places), _fixed(b, places)


def excel_places(number_format: str, places: int) -> str:
    """The same Excel number format ("0.00", "+0.0;-0.0;0.0") with at least ``places`` decimals. The cell keeps the full value either way."""
    parts = []
    for part in number_format.split(";"):
        head, _, tail = part.partition(".")
        parts.append(f"{head}.{'0' * max(len(tail), min(places, MOST))}")
    return ";".join(parts)
