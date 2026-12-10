"""The two terrain rules Velorona Map and aei-link-clearance apply, here so they hold with any supported library release:

* sample the path about every 200 m (50 to 500 points) instead of always 50;
* ground within 200 m of an antenna never gives marginal or obstructed on its own -- it is reported as "check near-site obstruction".

Applied to the library's own profile; with a library that already does both, re-applying changes nothing.
"""
import math
from dataclasses import dataclass, fields
from typing import Optional

from aei_link_clearance import LinkClearanceResult

MIN_SAMPLES, MAX_SAMPLES, SPACING_M, NEAR_SITE_KM = 50, 500, 200, 0.2
CLEAR, OBSTRUCTED, ELEVATION_UNCERTAINTY_M = 0.60, 0.30, 15.0      # the library's own thresholds
_RANK = {"clear": 0, "marginal": 1, "obstructed": 2}


def sample_count(distance_km: float) -> int:
    if not math.isfinite(distance_km):
        return MIN_SAMPLES
    return max(MIN_SAMPLES, min(MAX_SAMPLES, math.ceil(distance_km * 1000 / SPACING_M) + 1))


def _classify(fraction: float) -> str:
    return "clear" if fraction >= CLEAR else "marginal" if fraction >= OBSTRUCTED else "obstructed"


@dataclass(frozen=True)
class SiteAwareResult(LinkClearanceResult):
    near_site_distance_km: Optional[float] = None
    near_site_percent_fresnel_clear: Optional[float] = None


def apply_near_site_rule(result: LinkClearanceResult) -> SiteAwareResult:
    values = {f.name: getattr(result, f.name) for f in fields(result)}
    interior = [p for p in result.profile if p.percent_fresnel_clear is not None]
    near_km = min(NEAR_SITE_KM, result.distance_km / 4)

    def is_near(p):
        return p.distance_from_a_km <= near_km or result.distance_km - p.distance_from_a_km <= near_km

    far = [p for p in interior if not is_near(p)]
    if not far:
        return SiteAwareResult(**values)
    critical = min(far, key=lambda p: p.percent_fresnel_clear)
    fraction, radius = critical.percent_fresnel_clear, critical.fresnel_radius_m
    status, required = _classify(fraction), CLEAR * radius
    swing = ELEVATION_UNCERTAINTY_M / radius if radius > 0 else 0.0
    near = min((p for p in interior if is_near(p)), key=lambda p: p.percent_fresnel_clear, default=None)
    if near is not None and _RANK[_classify(near.percent_fresnel_clear)] <= _RANK[status]:
        near = None
    values.update(
        first_fresnel_radius_m=radius, required_clearance_m=required, terrain_clearance_m=critical.clearance_m,
        clearance_ratio=critical.clearance_m / required if required > 0 else float("inf"), los_status=status,
        obstruction_distance_km=None if status == "clear" else critical.distance_from_a_km, percent_fresnel_clear=fraction,
        near_threshold=bool(swing) and any(fraction - swing < t < fraction + swing for t in (CLEAR, OBSTRUCTED)),
        near_site_distance_km=None if near is None else near.distance_from_a_km,
        near_site_percent_fresnel_clear=None if near is None else near.percent_fresnel_clear)
    return SiteAwareResult(**values)


def decided_point(r):
    """The profile point that decided the verdict. With the near-antenna rule that is the lowest point further than 200 m from either antenna,
    even when a point next to an antenna is lower (that one is reported by near_site_text instead)."""
    interior = [p for p in r.profile if p.percent_fresnel_clear is not None]
    if not interior:
        return r.profile[len(r.profile) // 2] if r.profile else None
    distance = getattr(r, "distance_km", None)
    if distance is not None:
        near_km = min(NEAR_SITE_KM, distance / 4)
        interior = [p for p in interior if near_km < p.distance_from_a_km < distance - near_km] or interior
    return min(interior, key=lambda p: p.percent_fresnel_clear)


def near_site_text(result) -> str:
    """"" unless the near-site rule flagged this result."""
    where = getattr(result, "near_site_distance_km", None)
    if where is None:
        return ""
    return (f"Check near-site obstruction: the ground model blocks the path {where:.2f} km from Site A, "
            "within 200 m of an antenna; verify on site.")
