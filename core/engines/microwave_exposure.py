"""Microwave Weather Exposure engine -- calls aei_mw_exposure's
calculate_exposure() and assess_representativeness() unmodified. Carried
over from M1, generalized to work on any 2 selected 'site' features
(public or imported), not just a specific CSV fixture.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, Optional

from aei_mw_exposure import LinkExposure, MicrowaveLink, MicrowaveSite, Provenance, calculate_exposure
from aei_mw_exposure.providers import eccc
from aei_mw_exposure.representativeness import WeatherRepresentativeness, assess_representativeness

from .. import eccc_coverage, messages, weather_freshness, wording
from ..features import feature_id_name, feature_to_latlon
from ..presentation import history as weather_history
from ..presentation import precip
from ..sources.open_meteo_rain import TypedPrecipitationProvider
from ..record_source import frequency_ghz_from_record, record_labels  # noqa: F401  (re-exported: the one definition lives in record_source)
from ..validation import NoDataError, weather_input_reasons

# See terrestrial.py's PARAM_SPEC note. The frequency bound here is stronger
# than the terrestrial one: it is the rain model's own tabulated validity
# range, enforced in the library, not an engineering judgment.
PARAM_SPEC = [
    {"key": "frequency_ghz", "label": "Frequency", "type": "float",
     "default": 18.0, "suffix": " GHz", "min": 1.0, "max": 100.0,
     "basis": "Derived and library-enforced: ITU-R P.838-3's tabulated range "
              "(aei_mw_exposure.physics.MIN_FREQ_GHZ/MAX_FREQ_GHZ). "
              "rain_coefficients() raises outside it rather than extrapolate, "
              "because extrapolating that regression is not defensible. Note some "
              "real ISED records sit below 1 GHz (down to 915.1 MHz); those cannot "
              "have rain attenuation computed by this method at all."},
    {"key": "polarization", "label": "Polarization", "type": "choice", "default": "V", "choices": ["V", "H"]},
    {"key": "fade_margin_db", "label": "Fade margin", "type": "float",
     "default": 32.0, "suffix": " dB", "min": 0.1, "max": 100.0,
     "basis": "Lower bound derived: aei_mw_exposure.microwave.MicrowaveLink raises "
              "ValueError for fade_margin_db <= 0. The 100 dB ceiling is a "
              "conservative engineering limit, not a derived bound -- real microwave "
              "link fade margins run roughly 20-50 dB."},
]


@dataclass
class MicrowaveAnalysisResult:
    kind: str
    exposure: LinkExposure
    representativeness: Dict[str, WeatherRepresentativeness]
    weather_errors: Dict[str, str] = field(default_factory=dict)
    # Hourly model history per site id, for "what changed" comparisons. It is
    # context only: nothing in calculate_exposure() reads it.
    history: Dict[str, weather_history.WeatherHistory] = field(default_factory=dict)
    # How each site's precipitation was split into liquid rain and the rest.
    precipitation: Dict[str, precip.Precipitation] = field(default_factory=dict)
    # Seconds east of UTC for each site's model observation time (Open-Meteo reports site-local time); used only to store values with a UTC time.
    utc_offsets: Dict[str, int] = field(default_factory=dict)
    # The older endpoint reading in UTC, and the sentence that withholds the verdict when it is not current (core/weather_freshness.py).
    reading_utc: Optional[str] = None
    withheld: Optional[str] = None


def build_params(entries) -> dict:
    (layer_a, feat_a), (layer_b, feat_b) = entries
    defaults = {p["key"]: p["default"] for p in PARAM_SPEC}
    for feat in (feat_a, feat_b):
        fields = feat.fields().names()
        for key in ("frequency_ghz", "polarization", "fade_margin_db"):
            if key in fields and feat[key] not in (None, ""):
                defaults[key] = feat[key]
    return defaults


def _build_site(layer, feature, fallback_label: str) -> MicrowaveSite:
    lat, lon = feature_to_latlon(layer, feature)
    site_id, name = feature_id_name(feature, fallback_label)
    return MicrowaveSite(
        id=site_id, name=name, latitude=lat, longitude=lon,
        provenance=Provenance.USER_PROVIDED, source="Selected QGIS feature",
    )


def endpoint_site(latitude, longitude, site_id, name, source) -> MicrowaveSite:
    """A MicrowaveSite at a Fixed Service link endpoint. The coordinates come
    from the ISED record the link itself carries, so the site is REAL, not
    user-entered and not inferred from proximity."""
    return MicrowaveSite(
        id=site_id, name=name, latitude=latitude, longitude=longitude,
        provenance=Provenance.REAL, source=source,
    )


def analyze_sites(site_a: MicrowaveSite, site_b: MicrowaveSite, params: dict,
                  link_provenance: Provenance = Provenance.USER_PROVIDED,
                  link_source: str = "Velorona QGIS plugin -- link parameters entered by user",
                  link_id: str = None, history_fetcher=weather_history.fetch_weather_history,
                  provider=None, now: Optional[float] = None) -> MicrowaveAnalysisResult:
    """The shared exposure + representativeness pass. Both the two-selected-
    sites path and the Fixed Service link path end up here, so there is one
    calculation, not two."""
    reasons = weather_input_reasons(site_a.latitude, site_a.longitude, site_b.latitude, site_b.longitude, params)
    if reasons:
        raise NoDataError("weather", reasons)
    if site_a.id == site_b.id:
        site_a = MicrowaveSite(**{**site_a.__dict__, "id": f"{site_a.id}-a"})
        site_b = MicrowaveSite(**{**site_b.__dict__, "id": f"{site_b.id}-b"})

    link = MicrowaveLink(
        id=link_id or f"{site_a.id}__{site_b.id}", site_a=site_a, site_b=site_b,
        frequency_ghz=params["frequency_ghz"], polarization=params["polarization"],
        fade_margin_db=params["fade_margin_db"], provenance=link_provenance,
        source=link_source,
    )

    provider = TypedPrecipitationProvider() if provider is None else provider
    weather_errors: Dict[str, str] = {}
    weather_by_site = {}
    for site in (site_a, site_b):
        try:
            weather_by_site[site.id] = provider.get_current(site)
        except Exception as exc:  # live public API -- degrade, don't crash
            weather_errors[site.id] = str(exc)

    missing = [s.id for s in (site_a, site_b) if s.id not in weather_by_site]
    if missing:
        raise NoDataError("weather", [
            messages.text("E-WEATHER-FETCH-FAILED", site=", ".join(f"{site_id} ({weather_errors.get(site_id, 'unknown error')})" for site_id in missing))],
            transient=True)

    exposure = wording.observation_only(calculate_exposure(link=link, weather_by_site=weather_by_site))
    offsets = getattr(provider, "utc_offsets", {})
    reading_utc, withheld = weather_freshness.endpoint_reading(
        [(weather_by_site[s.id].timestamp, offsets.get(s.id)) for s in (site_a, site_b)], time.time() if now is None else now)

    representativeness: Dict[str, WeatherRepresentativeness] = {}
    for site in (site_a, site_b):
        station_obs = distance_km = has_precip = None
        try:
            station_result = eccc.find_nearest_station(site.latitude, site.longitude)
            if station_result is not None:
                station_obs, distance_km, has_precip = station_result
        except Exception as exc:
            weather_errors[f"{site.id} (ECCC station)"] = str(exc)

        radar_obs = None
        if eccc_coverage.covers(site.latitude, site.longitude):      # outside Canada the service answers 0 mm/h: not asked, never shown or stored
            try:
                radar_obs = eccc.get_radar_precipitation(site.latitude, site.longitude)
            except Exception as exc:
                weather_errors[f"{site.id} (ECCC radar)"] = str(exc)

        if station_obs is not None:
            rep = assess_representativeness(
                site=site, nearest_station=station_obs, station_distance_km=distance_km,
                station_reports_precipitation=has_precip,
                model_observation=weather_by_site.get(site.id), radar_observation=radar_obs,
            )
        else:
            rep = assess_representativeness(
                site=site, model_observation=weather_by_site.get(site.id), radar_observation=radar_obs,
            )
        representativeness[site.id] = rep

    histories = {}
    for site in (site_a, site_b):
        try:
            histories[site.id] = history_fetcher(site.id, site.latitude, site.longitude)
        except Exception as exc:  # optional context -- say so, never fabricate a trend
            weather_errors[f"{site.id} (weather history)"] = f"No history available: {exc}"

    return MicrowaveAnalysisResult(
        kind="microwave-exposure", exposure=exposure,
        representativeness=representativeness, weather_errors=weather_errors, history=histories,
        precipitation=dict(getattr(provider, "precipitation", {})),
        utc_offsets=dict(getattr(provider, "utc_offsets", {})),
        reading_utc=reading_utc, withheld=withheld,
    )


def prepare(entries, params: dict):
    """(site_a, site_b) built from the two selected features, validated; reads QGIS objects, so call it in the GUI thread. The returned sites are plain."""
    (layer_a, feat_a), (layer_b, feat_b) = entries
    _validate_endpoints(feature_to_latlon(layer_a, feat_a), feature_to_latlon(layer_b, feat_b), params)
    return _build_site(layer_a, feat_a, "Selected site A"), _build_site(layer_b, feat_b, "Selected site B")


def analyze(entries, params: dict) -> MicrowaveAnalysisResult:
    """Two selected point features as the link's endpoints -- unchanged
    behaviour for the 'Analyze: Microwave Weather Exposure' action."""
    (layer_a, feat_a), (layer_b, feat_b) = entries
    _validate_endpoints(feature_to_latlon(layer_a, feat_a), feature_to_latlon(layer_b, feat_b), params)
    return analyze_sites(
        _build_site(layer_a, feat_a, "Selected site A"),
        _build_site(layer_b, feat_b, "Selected site B"),
        params,
    )


def build_link_params(link_attrs: dict) -> tuple:
    """(params, origins) for a Fixed Service link record (Canada: ISED; USA: FCC ULS).

    Only the frequency exists in the public record. Polarization and fade
    margin are not published in either register, so they stay at
    the engine defaults and are reported as assumptions -- never presented as
    observations from the record."""
    labels = record_labels(link_attrs)
    frequency_ghz, frequency_note = frequency_ghz_from_record(link_attrs.get("frequencies_mhz"))
    defaults = {p["key"]: p["default"] for p in PARAM_SPEC}
    params = dict(defaults)
    origins = {
        "polarization": ("Assumed", f"Engine default ({defaults['polarization']}); not published in the "
                                    f"{labels.extract}."),
        "fade_margin_db": ("Assumed", f"Engine default ({defaults['fade_margin_db']:.0f} dB); not published in "
                                      f"the {labels.extract}."),
    }
    if frequency_ghz is not None:
        params["frequency_ghz"] = frequency_ghz
        origins["frequency_ghz"] = ("Observed", frequency_note)
    else:
        origins["frequency_ghz"] = ("Assumed", f"{frequency_note} Engine default "
                                               f"({defaults['frequency_ghz']:.1f} GHz) used instead.")
    return params, origins


def _validate_endpoints(latlon_a, latlon_b, params: dict) -> None:
    """Explicit NO DATA validation BEFORE a MicrowaveSite is built (the library's own constructor raises on bad coordinates)."""
    reasons = weather_input_reasons(latlon_a[0], latlon_a[1], latlon_b[0], latlon_b[1], params)
    if reasons:
        raise NoDataError("weather", reasons)


def analyze_link_record(site_a_latlon, site_b_latlon, link_attrs: dict, params: dict,
                        provider=None, history_fetcher=weather_history.fetch_weather_history, now: Optional[float] = None) -> MicrowaveAnalysisResult:
    """Weather exposure for a Fixed Service link, using the endpoints the link
    record itself carries. The pairing comes from the shared authorization in
    ISED's extract -- it is never inferred from proximity."""
    _validate_endpoints(site_a_latlon, site_b_latlon, params)
    lat_a, lon_a = site_a_latlon
    lat_b, lon_b = site_b_latlon
    authorization = link_attrs.get("authorization_number") or link_attrs.get("id") or "link"
    labels = record_labels(link_attrs)
    source = link_attrs.get("source") or labels.extract
    return analyze_sites(
        endpoint_site(lat_a, lon_a, f"{authorization}-A", "Site A", source),
        endpoint_site(lat_b, lon_b, f"{authorization}-B", "Site B", source),
        params,
        link_provenance=Provenance.DERIVED,
        link_source=(f"{labels.authorization} {authorization} -- endpoints and frequency from the "
                     "public record; polarization and fade margin are engine assumptions."),
        link_id=str(authorization), provider=provider, history_fetcher=history_fetcher, now=now,
    )
