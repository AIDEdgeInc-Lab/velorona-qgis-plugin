"""Terrestrial Path Clearance engine -- calls aei_link_clearance.analyze_link
and explain() unmodified. This module only adapts QGIS features into that
function's arguments; no Fresnel/terrain math lives here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from aei_link_clearance import LinkClearanceResult, analyze_link
import aei_link_clearance as _library
from aei_link_clearance import terrain as _library_terrain

from .. import elevation_source, terrain_rules, wording
from ..provider_retry import classify
from ..record_source import (frequency_ghz_from_record, frequency_origin, height_origin, is_licence_record, record_labels)
from ..validation import NoDataError, require_corrected_clearance, require_elevation_seam, terrain_input_reasons

from ..features import feature_attr, feature_id_name, feature_to_latlon

# Bounds carry their own basis, because an out-of-range value is accepted,
# computed and exported typed "Calculated" -- a physically meaningless number
# wearing the same authority as a real one. Each "basis" below says where the
# limit comes from; where no citable source exists it says so explicitly
# rather than presenting an engineering judgment as derived.
PARAM_SPEC = [
    {"key": "site_a_height_m", "label": "Site A antenna height", "type": "float",
     "default": None, "suffix": " m", "min": 0.1, "max": 1000.0,
     "basis": "Conservative engineering limit, not a derived bound: no library or "
              "standard constrains antenna height. 1000 m clears the CN Tower (553 m) "
              "and the tallest guyed mast (~628 m) with margin."},
    {"key": "site_b_height_m", "label": "Site B antenna height", "type": "float",
     "default": None, "suffix": " m", "min": 0.1, "max": 1000.0,
     "basis": "Conservative engineering limit, not a derived bound: no library or "
              "standard constrains antenna height. 1000 m clears the CN Tower (553 m) "
              "and the tallest guyed mast (~628 m) with margin."},
    {"key": "frequency_ghz", "label": "Frequency", "type": "float", "decimals": 5,
     "default": 7.0, "suffix": " GHz", "min": 0.1, "max": 100.0,
     "basis": "Lower bound derived: aei_link_clearance.fresnel.fresnel_radius_m and "
              "terrain.py both raise ValueError for a non-positive frequency. The "
              "0.1-100 GHz envelope is a conservative engineering limit, not a model "
              "range -- Fresnel geometry has no frequency ceiling. It brackets the "
              "loaded ISED Fixed Service data (915.1 MHz to 85.75 GHz) so it cannot "
              "exclude a real record."},
]


@dataclass
class TerrestrialAnalysisResult:
    kind: str
    site_a_name: str
    site_b_name: str
    site_a_source: str
    site_b_source: str
    site_a_height_m: float
    site_b_height_m: float
    site_a_height_from_feature: bool
    site_b_height_from_feature: bool
    result: LinkClearanceResult
    explanation: str
    # Where the frequency came from, as (type, source note) with type in the evidence vocabulary. None = the two-site flow, where the value
    # is entered by the user and is Assumed. Set by the link-record flow (frequency-origin channel, see core/record_source.py).
    frequency_origin: Optional[Tuple[str, str]] = None
    # Same for the two antenna heights, as {"a": (type, source), "b": (type, source)}; None = decided by the *_from_feature flags (two-site flow).
    height_origins: Optional[dict] = None
    # The selected link record (id, source, attribution) when the analysis was started from one; None for two free sites.
    record: Optional[dict] = None


def build_params(entries) -> dict:
    """Dialog values for two free sites. No antenna height is pre-filled: nothing on a selected site is an antenna height (a tower's
    height_above_ground_m is the height of the structure), so the user enters both."""
    return {p["key"]: p["default"] for p in PARAM_SPEC}


def analyze_endpoints(lat_a, lon_a, lat_b, lon_b, params: dict, link_id: str, elevation_provider=None) -> LinkClearanceResult:
    """QGIS-free boundary of the terrain decision: library guard, explicit NO DATA validation, then the unmodified library call.

    ``elevation_provider``: a library provider chosen by the user (a local DEM), or None for the shared online provider. Caching and 429
    backoff for the online service are the library's (aei-link-clearance >= 0.3, the pinned range)."""
    require_corrected_clearance(_library_terrain)
    require_elevation_seam(_library)
    reasons = terrain_input_reasons(lat_a, lon_a, lat_b, lon_b, params["site_a_height_m"], params["site_b_height_m"], params["frequency_ghz"])
    if reasons:
        raise NoDataError("terrain", reasons)

    # Imported here, after the library-convention guard above, so an old library fails with the clear message rather than an ImportError.
    import requests
    from aei_link_clearance.elevation import ElevationDataError
    inputs = dict(
        link_id=link_id,
        site_a_lat=lat_a, site_a_lon=lon_a, site_a_height_m=params["site_a_height_m"],
        site_b_lat=lat_b, site_b_lon=lon_b, site_b_height_m=params["site_b_height_m"],
        frequency_ghz=params["frequency_ghz"],
    )
    # params["n_samples"]: only for callers that supply a fixed profile (the parity harness); the dialog and batch never set it.
    inputs["n_samples"] = params.get("n_samples") or terrain_rules.sample_count(_library_terrain.haversine_distance(lat_a, lon_a, lat_b, lon_b))
    try:
        return terrain_rules.apply_near_site_rule(analyze_link(**inputs, elevation_provider=elevation_provider or elevation_source.online_provider()))
    except ElevationDataError as exc:
        known = elevation_source.failure_reason(exc)
        if known is None:                       # bad data from the service (null/NaN/wrong count): deterministic, not transient
            raise NoDataError("terrain", [elevation_source.bad_reply(exc)], transient=False) from exc
        raise NoDataError("terrain", [known[0]], transient=known[1]) from exc
    except requests.exceptions.RequestException as exc:   # only a custom provider can let this through
        failure = classify(exc)
        raise NoDataError("terrain", [elevation_source.request_failed(failure.reason(exc))], transient=failure.transient) from exc


def prepare(entries) -> dict:
    """Everything the two-site analysis needs from QGIS objects, read in the GUI thread: plain values only, so the analysis itself can run in a worker."""
    (layer_a, feat_a), (layer_b, feat_b) = entries
    lat_a, lon_a = feature_to_latlon(layer_a, feat_a)
    lat_b, lon_b = feature_to_latlon(layer_b, feat_b)
    id_a, name_a = feature_id_name(feat_a, "Selected site A")
    id_b, name_b = feature_id_name(feat_b, "Selected site B")
    return {"a": (lat_a, lon_a), "b": (lat_b, lon_b), "id_a": id_a, "id_b": id_b, "name_a": name_a, "name_b": name_b,
            "source_a": feature_attr(feat_a, "source", "Selected QGIS feature"), "source_b": feature_attr(feat_b, "source", "Selected QGIS feature"),
            "height_from_feature_a": False, "height_from_feature_b": False}


def analyze_prepared(prep: dict, params: dict, elevation_provider=None) -> TerrestrialAnalysisResult:
    """The two-site analysis on plain values (no QGIS objects): safe to run in a worker thread."""
    result = analyze_endpoints(*prep["a"], *prep["b"], params, f"{prep['id_a']}__{prep['id_b']}", elevation_provider)
    return TerrestrialAnalysisResult(
        kind="terrestrial", site_a_name=prep["name_a"], site_b_name=prep["name_b"],
        site_a_source=prep["source_a"], site_b_source=prep["source_b"],
        site_a_height_m=params["site_a_height_m"], site_b_height_m=params["site_b_height_m"],
        site_a_height_from_feature=prep["height_from_feature_a"], site_b_height_from_feature=prep["height_from_feature_b"],
        result=result, explanation=wording.terrain_explanation(result),
        frequency_origin=frequency_origin(None, "", params["frequency_ghz"]),
    )


def analyze(entries, params: dict, elevation_provider=None) -> TerrestrialAnalysisResult:
    return analyze_prepared(prepare(entries), params, elevation_provider)


def _finite(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") else None


def attribute_heights(link_attrs: dict) -> Tuple[Optional[float], Optional[float]]:
    """The antenna heights the attributes carry (site_a_height_m / site_b_height_m), whatever the layer: used as the values to analyse. Whether
    they are a record's own (Observed) or the user's data (Assumed) is record_heights' question. A value that is not a finite number is absent."""
    return _finite(link_attrs.get("site_a_height_m")), _finite(link_attrs.get("site_b_height_m"))


def record_heights(link_attrs: dict) -> Tuple[Optional[float], Optional[float], str]:
    """(height_a_m, height_b_m, source text) a LICENCE record itself carries, or None for a height it does not carry.

    Only a licence record (record_source.is_licence_record: ISED Fixed Service or FCC ULS) that states where its heights came from
    (``height_source``, written by Velorona's own loaders) has record heights; the Canadian snapshot (schema /1.1, ISED column 29) does. The same
    columns on a layer of the user's own are user-supplied (attribute_heights, typed Assumed) -- 2.0.1 fix: they used to be typed Observed.
    A value that is not a finite number is treated as absent here -- explicit range validation (0.1-1000 m, NO DATA outside) happens at the analysis boundary."""
    source = str(link_attrs.get("height_source") or "").strip()
    if not (is_licence_record(link_attrs) and source):
        return None, None, ""
    a, b = attribute_heights(link_attrs)
    return a, b, source


def attribute_frequency_ghz(link_attrs: dict) -> Optional[float]:
    """A per-link frequency the user's own layer carries in a ``frequency_ghz`` column (Velorona Map's link_template.csv column), used when the
    link is not a licence record publishing frequencies. Typed Assumed (user-provided)."""
    v = _finite(link_attrs.get("frequency_ghz"))
    return v if v is not None and not is_licence_record(link_attrs) else None


def build_link_params(link_attrs: dict) -> Tuple[dict, Optional[float], str]:
    """Dialog defaults for a terrain analysis started from ONE selected link record: (defaults, record_ghz, record_note).

    The frequency is the highest published on the record (the same rule as the Velorona Map). Antenna heights come from the record when it
    carries them (extract), otherwise they stay empty and no verdict is given until the user enters them."""
    defaults = {p["key"]: p["default"] for p in PARAM_SPEC}
    record_ghz, note = frequency_ghz_from_record(link_attrs.get("frequencies_mhz"))
    if record_ghz is not None:
        defaults["frequency_ghz"] = record_ghz
    elif attribute_frequency_ghz(link_attrs) is not None:
        defaults["frequency_ghz"] = attribute_frequency_ghz(link_attrs)
    height_a, height_b = attribute_heights(link_attrs)
    if height_a is not None:
        defaults["site_a_height_m"] = height_a
    if height_b is not None:
        defaults["site_b_height_m"] = height_b
    return defaults, record_ghz, note


def analyze_link_record(link_attrs: dict, site_a_point, site_b_point, params: dict, elevation_provider=None,
                        user_where: Optional[str] = None) -> TerrestrialAnalysisResult:
    """Terrain clearance for a Fixed Service link record, using the endpoints and the frequency the record carries.

    ``params`` are the values the user confirmed in the dialog. The frequency is typed Observed only if it still equals the record's own
    value; an overridden value is Assumed (spec F.1). Pairing comes from the record, never from proximity."""
    labels = record_labels(link_attrs)
    authorization = str(link_attrs.get("authorization_number") or link_attrs.get("id") or "link")
    source = str(link_attrs.get("source") or labels.extract)
    record_ghz, note = frequency_ghz_from_record(link_attrs.get("frequencies_mhz"))
    origin = frequency_origin(record_ghz, note, params["frequency_ghz"], labels,
                              user_ghz=attribute_frequency_ghz(link_attrs), user_where=user_where or "layer attribute 'frequency_ghz'")
    height_a, height_b, height_source = record_heights(link_attrs)
    user_a, user_b = attribute_heights(link_attrs)
    height_origins = {"a": height_origin(height_a, params["site_a_height_m"], height_source, user_m=user_a,
                                         user_where=user_where or "layer attribute 'site_a_height_m'"),
                      "b": height_origin(height_b, params["site_b_height_m"], height_source, user_m=user_b,
                                         user_where=user_where or "layer attribute 'site_b_height_m'")}

    result = analyze_endpoints(site_a_point[0], site_a_point[1], site_b_point[0], site_b_point[1], params, authorization, elevation_provider)
    return TerrestrialAnalysisResult(
        kind="terrestrial", site_a_name=f"Site A of {authorization}", site_b_name=f"Site B of {authorization}",
        site_a_source=source, site_b_source=source,
        site_a_height_m=params["site_a_height_m"], site_b_height_m=params["site_b_height_m"],
        site_a_height_from_feature=False, site_b_height_from_feature=False,
        result=result, explanation=wording.terrain_explanation(result), frequency_origin=origin, height_origins=height_origins,
        record={"id": link_attrs.get("id"), "authorization_number": authorization, "source": source,
                "coverage": link_attrs.get("coverage"), "country": link_attrs.get("country"),
                "attribution": link_attrs.get("attribution"), "pack_generated": link_attrs.get("pack_generated"),
                "source_file_updated": link_attrs.get("source_file_updated"),
                "pack_input_sha256": link_attrs.get("pack_input_sha256"),
                "expiration_date": link_attrs.get("expiration_date"), "flags": link_attrs.get("flags")},
    )
