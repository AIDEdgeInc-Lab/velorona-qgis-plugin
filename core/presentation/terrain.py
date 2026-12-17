"""Terrain-clearance brief: aei_link_clearance's result, said plainly.

Nothing is recalculated. `available` and `required` are the library's own
`terrain_clearance_m` and `required_clearance_m` at its critical point; the
margin is their difference. The library's `clearance_ratio` and
`percent_fresnel_clear` stay available under `technical`.

Status mapping (a presentation of the library's own classification, no new
threshold):

    obstructed (< 30 % of first Fresnel zone cleared)       -> CRITICAL
    marginal   (30-60 %)                                    -> AT RISK
    clear but ratio < COMFORTABLE (1.3, strictly below)     -> WATCH
    clear                                                   -> CLEAR
    no profile                                              -> NO DATA

COMFORTABLE (1.3) is aei_link_clearance.explain.COMFORTABLE_MARGIN_RATIO. It is a PROVISIONAL operational threshold carried over from
QGIS 1.1.4 (owner decision P2): not physics-validated and not operator-validated. near_threshold (the library's elevation-uncertainty
check) is a verification FLAG shown beside the status; it never changes the status (owner decision P3).
"""

from __future__ import annotations

import math
from .. import elevation_source
from .edges import edge_text, pair_text
from .model import link_title, AT_RISK, CLEAR, CRITICAL, NO_DATA, NOT_DETERMINED, WATCH, Brief, Fact, exact, fmt, signed
from ..record_source import TYPED_HEIGHT_PREFIXES
from ..terrain_rules import decided_point, near_site_text

# Mirrors of library constants, kept in sync by tests/test_presentation_terrain.py
# so this module stays importable without the aei_* packages (QGIS-free tests).
COMFORTABLE_MARGIN_RATIO = 1.3   # provisional carried-over operational threshold (P2); the single definition in the plugin
ELEVATION_UNCERTAINTY_M = 15.0
CLEAR_THRESHOLD = 0.60
OBSTRUCTED_THRESHOLD = 0.30
# The library's definition (aei_link_clearance.terrain.analyze_link), stated wherever
# the critical / "tightest" point appears. Do not shorten it to "lowest clearance".
CRITICAL_POINT_DEFINITION = (
    "The critical (tightest) point is where the Fresnel-zone clearance fraction (clearance divided by the "
    "first Fresnel radius) is lowest. It is not necessarily where the absolute terrain clearance in metres is lowest.")
ELEVATION_SOURCE = "Open-Meteo Elevation API (Copernicus DEM GLO-90, 90 m surface model)"


def critical_point(r):
    """The point that decided the verdict: the lowest fraction-of-Fresnel-zone clearance, not counting points next to an antenna."""
    return decided_point(r)


def terrain_status(r) -> tuple:
    """(status, one-line reason, plain answer) from the library's own result."""
    if not r.profile:
        return (NO_DATA, "Elevation data could not be retrieved for this path.",
                "No answer: there is no elevation data for this path.")

    available, required = r.terrain_clearance_m, r.required_clearance_m
    margin = available - required
    # The Map puts the near-antenna note in front of every verdict that has one, red and orange included.
    near = near_site_text(r)
    before = f"{near} Rest of the path: " if near else ""

    have, need = pair_text(available, required)
    if r.los_status == "obstructed":
        if available < 0:
            reason = (f"Terrain rises {edge_text(-available, (0.0,))} m above the line of sight at the tightest point, "
                      f"{need} m of clearance is required.")
        else:
            reason = (f"Clearance is {have} m at the tightest point, less than half of the "
                      f"{need} m required.")
        return (CRITICAL, before + reason, "The terrain blocks or nearly blocks the path.")
    if r.los_status == "marginal":
        return (AT_RISK, before + f"Clearance is {edge_text(-margin, (0.0,))} m below the required minimum at the tightest point.",
                "Terrain is closer to the path than recommended.")
    if near:       # never red from near-antenna points alone
        return (WATCH, near, "Check for an obstruction next to the antenna.")
    if r.clearance_ratio < COMFORTABLE_MARGIN_RATIO:
        return (WATCH, "Clearance is above the minimum, but the margin is small.",
                "Terrain clears the path, with little room to spare.")
    return (CLEAR, "Available terrain clearance is well above the required minimum.",
            "Terrain is well above the required clearance.")


def heights_by_user(result) -> bool:
    """True when the person typed at least one antenna height for this run (the Map's ``heightsByUser``). A record's own height and a column of
    the user's own layer are not "typed"."""
    origins = getattr(result, "height_origins", None)
    if origins:
        return any(source.startswith(TYPED_HEIGHT_PREFIXES) for _kind, source in origins.values())
    return not (result.site_a_height_from_feature and result.site_b_height_from_feature)


def outcome_note(result) -> str:
    """The qualifiers shown after the status, same words and order as the Map's terrainOutcomeText. Empty when there is none."""
    r = result.result
    if not r.profile:
        return ""
    parts = [("(near threshold: verify)", r.near_threshold), ("(check near-site obstruction)", near_site_text(r)),
             ("(your antenna heights)", heights_by_user(result))]
    return " ".join(text for text, on in parts if on)


RATIO_EDGES = (0.0, 0.5, 1.0, COMFORTABLE_MARGIN_RATIO)        # line of sight, obstructed, required minimum, WATCH
FRESNEL_EDGES = (0.0, OBSTRUCTED_THRESHOLD, CLEAR_THRESHOLD)


def fresnel_pct_text(share: float) -> str:
    return edge_text(share, FRESNEL_EDGES, 0, scale=100.0)


def ratio_value(r) -> str:
    return "unbounded" if math.isinf(r.clearance_ratio) else f"{edge_text(r.clearance_ratio, RATIO_EDGES, 2)}×"


def ratio_meaning(r) -> str:
    """What the ratio means at this value. Negative is valid, not an error: the
    library divides clearance by the requirement without clamping, so it is below
    zero exactly when the terrain is above the line of sight."""
    if r.terrain_clearance_m < 0:
        return ("Negative: the terrain is above the line of sight, so there is no clearance at all "
                "(1× would be exactly the minimum)")
    if r.clearance_ratio < 1:
        return "Below 1×: less clearance than the required minimum (1× is exactly the minimum)"
    return "1× is exactly the minimum"


def margin_phrase(available: float, required: float) -> str:
    """Margin in words. A negative margin means the terrain intrudes into the
    clearance the link needs; when clearance itself is negative it is above the line of sight."""
    margin = available - required
    if margin >= 0:
        return f"{edge_text(margin, (0.0,))} m above the minimum"
    text = f"Terrain is inside the required clearance envelope by {edge_text(-margin, (0.0,))} m"
    if available < 0:
        text += f" and {edge_text(-available, (0.0,))} m above the line of sight"
    return text


def _explanation(r) -> str:
    if not r.profile:
        return "Elevation data could not be retrieved for this path."
    avail, req = r.terrain_clearance_m, r.required_clearance_m
    ratio = ratio_value(r)
    have, need = pair_text(avail, req)
    if avail < 0:
        text = (f"Terrain is {edge_text(-avail, (0.0,))} m above the line of sight at the critical point; {need} m of "
                f"clearance is required, so the path is short by {fmt(req - avail)} m.")
    elif avail < req:
        text = (f"{have} m available vs {need} m required at the critical point: short by "
                f"{edge_text(req - avail, (0.0,))} m (available is {ratio} the required minimum).")
    else:
        text = (f"{have} m available vs {need} m required at the critical point: {edge_text(avail - req, (0.0,))} m "
                f"of margin ({ratio} the required minimum).")
    if r.near_threshold:
        text += (f" A difference of about {fmt(ELEVATION_UNCERTAINTY_M, 0)} m in elevation could change the "
                 f"result; verify with a survey before relying on it.")
    return text


def terrain_explanation(r) -> str:
    """The sentence shown wherever the library's explain() used to be shown: a direct physical comparison, with the ratio as a multiple and no
    percentages; the near-antenna note comes first when there is one. The library's own explain() text is still produced and kept in the data."""
    near = near_site_text(r)
    return f"{near} Rest of the path: {_explanation(r)}" if near else _explanation(r)


def terrain_brief(result) -> Brief:
    """`result` is a TerrestrialAnalysisResult (duck-typed)."""
    r = result.result
    status, reason, answer = terrain_status(r)
    crit = critical_point(r)
    available, required = r.terrain_clearance_m, r.required_clearance_m
    margin = available - required
    location = f"{result.site_a_name} → {result.site_b_name}"
    heading = link_title((getattr(result, "record", None) or {}).get("authorization_number"))

    where = ""
    if crit is not None:
        where = f"{fmt(crit.distance_from_a_km)} km from {result.site_a_name}"

    have, need = pair_text(available, required)
    margin_text = edge_text(margin, (0.0,))
    key_facts = [
        Fact("Path", f"{fmt(r.distance_km)} km", f"Analysis frequency {exact(r.frequency_ghz)} GHz", "Link distance"),
        Fact("Clearance available", f"{have} m",
             f"at the critical point{', ' + where if where else ''}"
             + (f"; negative means the terrain is {edge_text(-available, (0.0,))} m above the line of sight" if available < 0 else ""),
             "Terrain clearance at the point with the lowest Fresnel-zone clearance fraction"),
        Fact("Clearance required", f"{need} m", "60% of the first Fresnel zone at that point", "Minimum required"),
        Fact("Margin", f"{'+' if margin > 0 else ''}{margin_text} m", margin_phrase(available, required),
             "Positive means there is room to spare"),
    ]
    technical = [
        Fact("Critical point", where or NOT_DETERMINED, "lowest Fresnel-zone clearance fraction", CRITICAL_POINT_DEFINITION),
        Fact("Clearance ratio", ratio_value(r), "available / required clearance", ratio_meaning(r)),
        Fact("First Fresnel radius", f"{fmt(r.first_fresnel_radius_m)} m", "at the tightest point",
             "Radius of the zone that should stay mostly free of obstacles"),
        Fact("Fresnel zone clear", f"{fresnel_pct_text(r.percent_fresnel_clear)}% of the first Fresnel radius",
             f"clear ≥{CLEAR_THRESHOLD * 100:.0f}%, marginal ≥{OBSTRUCTED_THRESHOLD * 100:.0f}%",
             "Negative means the terrain is above the line of sight" if r.percent_fresnel_clear < 0
             else "Share of the first Fresnel radius that is clear at the critical point"),
        Fact("Bearing", f"{fmt(r.bearing_deg)}°", "from Site A to Site B"),
        Fact("Effective earth radius factor k", exact(r.k_factor), "standard atmosphere (ITU-R P.530 median)"),
        Fact("Analysis frequency", f"{exact(r.frequency_ghz)} GHz", frequency_origin_text(result)),
        Fact("Antenna height A", f"{exact(result.site_a_height_m)} m", _height_origin_text(result, "a", result.site_a_height_from_feature)),
        Fact("Antenna height B", f"{exact(result.site_b_height_m)} m", _height_origin_text(result, "b", result.site_b_height_from_feature)),
    ]
    evidence = [
        Fact("Evidence", f"{len(r.profile)} elevation samples along the path"),
        Fact("Elevation source", ELEVATION_SOURCE if elevation_source.is_online(result) else elevation_source.source_of(result)),
        Fact("Calculation", "aei_link_clearance.analyze_link (ITU-R P.530 Fresnel zone, earth-curvature adjusted)"),
        Fact("Site A source", result.site_a_source),
        Fact("Site B source", result.site_b_source),
        Fact("Frequency source", frequency_origin_text(result)),
    ]
    caveats = [
        CRITICAL_POINT_DEFINITION,
        (f"Elevation comes from a 90 m surface model; a different but equally valid source can differ by about "
         f"{fmt(ELEVATION_UNCERTAINTY_M, 0)} m at one point.") if elevation_source.is_online(result) else
        (f"Elevation comes from the raster you chose ({elevation_source.source_of(result)}). Velorona does not know whether it is a surface or "
         f"bare-earth model, its vertical datum or its vintage; its values are used as metres. A different but equally valid source can differ by about "
         f"{fmt(ELEVATION_UNCERTAINTY_M, 0)} m at one point."),
    ]
    if r.near_threshold:
        caveats.append("Result is near a classification boundary: a survey could move it to the next status.")

    inspect = ""
    if crit is not None and status != CLEAR:
        inspect = (f"Inspect the terrain about {fmt(crit.distance_from_a_km)} km from {result.site_a_name} "
                   f"(lat {crit.latitude:.5f}, lon {crit.longitude:.5f}).")

    return Brief(
        kind="terrain", title="Terrain clearance", location=location, heading=heading, status=status, reason=reason, answer=answer,
        key_facts=key_facts, technical=technical, evidence=evidence, caveats=caveats, inspect=inspect, status_note=outcome_note(result),
        data={
            "link_id": r.link_id, "distance_km": r.distance_km, "bearing_deg": r.bearing_deg,
            "frequency_ghz": r.frequency_ghz, "frequency_origin_text": frequency_origin_text(result), "k_factor": r.k_factor,
            "first_fresnel_radius_m": r.first_fresnel_radius_m, "required_clearance_m": required,
            "terrain_clearance_m": available, "margin_m": margin, "clearance_ratio": r.clearance_ratio,
            "percent_fresnel_clear": r.percent_fresnel_clear, "los_status": r.los_status,
            "near_threshold": r.near_threshold, "samples": len(r.profile),
            "elevation_source": elevation_source.source_of(result),
            "critical_distance_from_a_km": crit.distance_from_a_km if crit else None,
            "critical_latitude": crit.latitude if crit else None,
            "critical_longitude": crit.longitude if crit else None,
            "site_a_name": result.site_a_name, "site_b_name": result.site_b_name,
            "profile": profile_rows(r),
            "explanation": terrain_explanation(r),
            "library_explanation": getattr(result, "explanation", ""),
        },
    )


def _origin(from_feature: bool) -> str:
    return "from the feature's own attribute" if from_feature else "entered by you in the analysis dialog"


def _height_origin_text(result, which: str, from_feature: bool) -> str:
    """Where an antenna height came from, as the Evidence view and the exports state it: a link-record run carries the origin of each value
    (the record's own value is Observed; a default or an override is Assumed). Only an analysis that carries no origin falls back to the
    two-site wording."""
    found = (getattr(result, "height_origins", None) or {}).get(which)
    if found:
        return f"{found[0].lower()}: {found[1]}"
    return _origin(from_feature)


def frequency_origin_text(result) -> str:
    """Where the analysis frequency came from (same sources as the Evidence view and the exports)."""
    found = getattr(result, "frequency_origin", None)
    if found:
        return f"{found[0].lower()}: {found[1]}"
    return "assumed: entered by you in the analysis dialog"


def profile_rows(r) -> list:
    """The full sampled profile, one dict per sample, for the workbook."""
    crit = critical_point(r)
    rows = []
    for i, p in enumerate(r.profile):
        rows.append({
            "sample": i + 1, "distance_from_a_km": p.distance_from_a_km, "latitude": p.latitude,
            "longitude": p.longitude, "ground_elevation_m": p.ground_elevation_m,
            "earth_bulge_m": p.earth_bulge_m, "terrain_adjusted_m": p.terrain_adjusted_m,
            "los_height_m": p.los_height_m, "fresnel_radius_m": p.fresnel_radius_m,
            "clearance_m": p.clearance_m, "percent_fresnel_clear": p.percent_fresnel_clear,
            "critical": p is crit,
        })
    return rows

