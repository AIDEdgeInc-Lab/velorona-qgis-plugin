"""Velorona Map's observation-only sentences (evidence standard Stage 1) over the bundled libraries' own text: the same numbers and bands, no
consequence. The libraries keep their sentences until their next release (not published for this), so the plugin writes these itself, as the
Map's web/explain.js and web/mwexposure.js do. Pure Python."""

from __future__ import annotations

from dataclasses import replace

from aei_link_clearance import explain as library_explain
from aei_mw_exposure.exposure import DEFAULT_HIGH_THRESHOLD, DEFAULT_MODERATE_THRESHOLD

_MODERATE_PCT, _HIGH_PCT = int(DEFAULT_MODERATE_THRESHOLD * 100), int(DEFAULT_HIGH_THRESHOLD * 100)


def terrain_explanation(result) -> str:
    """The library's explain() sentence for a LinkClearanceResult, with Map's wording for the two that stated a consequence."""
    from .presentation.edges import edge_text
    if not result.near_threshold and result.los_status == "marginal":
        below = edge_text(abs((result.clearance_ratio - 1) * 100), (0.0,), 0)
        return f"Marginal -- {below}% below the 60% first Fresnel clearance figure used here."
    if not result.near_threshold and result.los_status != "clear":
        where = f" (~{result.obstruction_distance_km:.1f} km from Site A)" if result.obstruction_distance_km is not None else ""
        return f"Obstructed -- the ground model is {edge_text(abs(result.terrain_clearance_m), (0.0,), 0)} m above the line of sight{where}."
    return library_explain(result)


def observation_only(exposure):
    """The library's LinkExposure with Map's operational note."""
    from .presentation.bands import db_below_text, exact_attenuation_db
    from .presentation.model import exact
    att = db_below_text(exact_attenuation_db(exposure), exposure.link.fade_margin_db, 1)
    margin = exact(exposure.link.fade_margin_db)
    if exposure.severity == "high":
        note = (f"Estimated attenuation ({att} dB) is at or above {_HIGH_PCT}% of the stated fade margin ({margin} dB). "
                "Calculated from model rain; no outage or hardware data used.")
    elif exposure.severity == "moderate":
        note = f"Estimated attenuation ({att} dB) is {_MODERATE_PCT}% to {_HIGH_PCT}% of the stated fade margin ({margin} dB)."
    else:
        note = f"Estimated attenuation ({att} dB) is below {_MODERATE_PCT}% of the stated fade margin ({margin} dB)."
    return replace(exposure, operational_note=note)
