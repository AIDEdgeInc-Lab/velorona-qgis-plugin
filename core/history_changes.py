"""'What changed': the comparison rules are the shared ``aei-history-contract`` (Python reference, ``summarize_changes`` / ``render_text``), not a copy.
This module only adapts the plugin's rows to the contract's plain dicts and adds the timeline's "N hours ago" text, which the contract does not
define. Nothing here decides what counts as a change.

The contract's rules, for reference: values are compared only with the same entity, metric, kind AND source; ``then`` is the stored row nearest to
now - n hours within max(30 min, 25 % of n); "unchanged" means equal at the displayed precision; a missing value is ``no_data``, never 0; the text is
built from fields only.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

from .history_store import HistoryRecord, parse_utc, utc_text
from .presentation.edges import edge_text

DEFAULT_WINDOWS_H = (1, 3, 6, 24)


def contract():
    """The shared package; raises ``HistoryUnavailable`` (a plain-language ImportError) when it is not installed."""
    try:
        import aei_history_contract
    except ImportError as exc:                                       # pragma: no cover - exercised through history_store.HistoryUnavailable
        from .history_store import HistoryUnavailable
        raise HistoryUnavailable() from exc
    return aei_history_contract


def compute_changes(records: Iterable[HistoryRecord], entity_id: str, now_epoch: float, n_hours: float, entity_label: Optional[str] = None) -> dict:
    """The contract's ChangeSummary for ``entity_id`` over ``n_hours`` (plus ``entity_label`` for the sentences)."""
    if n_hours <= 0:
        raise ValueError("n_hours must be positive")
    c = contract()
    summary = c.summarize_changes([r.to_dict() for r in records if r.entity_id == entity_id], entity_id, utc_text(now_epoch), n_hours)
    summary["entity_label"] = entity_label or entity_id
    return summary


BAND_EDGES = (0.3, 0.7, 1.0)    # share of the fade margin: the library's two bands and the margin itself
_BANDED = ("exposure_ratio", "rain_attenuation_estimate")


def margin_of(attenuation_db, ratio) -> Optional[float]:
    """The fade margin behind a stored attenuation, from the ratio stored at the same time. None when either is missing or zero."""
    if not attenuation_db or not ratio:
        return None
    return round(attenuation_db / ratio, 6)


def value_text(metric: str, value: float, margin: Optional[float] = None) -> str:
    """A stored number at the contract's precision, with more decimals only where that precision would read as another band."""
    places = contract().PRECISION.get(metric, 1)
    if metric == "exposure_ratio":
        return edge_text(value, BAND_EDGES, places)
    if metric == "rain_attenuation_estimate" and margin:
        return edge_text(value / margin, BAND_EDGES, places, scale=margin)
    return contract().format_fixed(value, places)


def margins(records: Iterable[HistoryRecord]) -> dict:
    """{(entity, time): fade margin} for every time both derived numbers are stored."""
    pairs: dict = {}
    for r in records:
        if r.metric in _BANDED and isinstance(r.value, float):
            pairs.setdefault((r.entity_id, r.ts), {})[r.metric] = r.value
    return {k: margin_of(v.get("rain_attenuation_estimate"), v.get("exposure_ratio")) for k, v in pairs.items()}


def sentences(summary: dict, label: Optional[str] = None, known_margins: Optional[dict] = None) -> List[str]:
    """The contract's sentences. Only the two numbers that have bands may get more decimals than the contract prints."""
    c = contract()
    out = []
    for ch in summary["changes"]:
        text = c.render_text(ch, summary["n_hours"], label or summary["entity_label"])
        metric = ch["metric"]
        if metric in _BANDED and isinstance(ch.get("now"), float) and isinstance(ch.get("then"), float):
            unit = "" if ch["unit"] in ("enum", "wmo_code") else " " + ch["unit"]
            for key, stamp in (("now", "now_ts_actual"), ("then", "then_ts_actual")):
                margin = (known_margins or {}).get((summary["entity_id"], ch[stamp]))
                plain = c.format_fixed(ch[key], c.PRECISION[metric])
                shown = value_text(metric, ch[key], margin)
                head, anchor = (": ", " now, ") if key == "now" else (" now, ", " ")
                text = text.replace(f"{head}{plain}{unit}{anchor}", f"{head}{shown}{unit}{anchor}", 1)
        out.append(text)
    return out


def age_text(now_epoch: float, ts: str) -> str:
    """'N hours ago' for the timeline (display only; not part of the contract)."""
    seconds = max(0.0, now_epoch - parse_utc(ts))
    if seconds < 90:
        return "just now"
    if seconds < 3600:
        return f"{round(seconds / 60)} min ago"
    hours = seconds / 3600
    return f"{hours:.0f} h ago" if hours >= 10 else f"{hours:.1f} h ago"
