#!/usr/bin/env python3
"""Parity runner for Velorona for QGIS. Calls the plugin's own engine and presentation code; only the network edge is replaced.

    python3 parity/runner_qgis.py <fixture.json> [...]   -> JSON array on stdout

Coupling (documented, not hidden):
* The plugin imports `qgis.core` at module level in core/features.py, which core/engines/microwave_exposure.py imports. A system
  Python has no QGIS, so this runner registers an EMPTY stand-in `qgis.core` (three placeholder names). Nothing in the decision path
  uses them; they exist only so the real `analyze_sites()` can be imported.
* aei-link-clearance is the released PyPI package (>=0.3.0,<0.4), as a shipped QGIS loads it; the other aei_* libraries are
  taken from the installed packages, falling back to sibling checkouts only when absent.
* Terrain: `requests.get` is replaced (elevation.py imports requests lazily), so the library's own get_elevations() (count check, float()) runs.
  The 0.3 online provider asks only for DISTINCT points (rounded to 5 decimals) and caches them, so the stub answers per requested coordinate
  (the fixture's samples carry lat/lon) and the shared provider is reset for every fixture; a fixture that deliberately returns a wrong count or a
  null still reaches the library's own checks.
* Weather: TypedPrecipitationProvider(get=...) takes an injected HTTP getter; ECCC station/radar lookups are replaced by "none" and the
  hourly-history fetcher raises (history is context only, not a decision input -- microwave_exposure.py).
"""
import csv, io, json, os, sys, types
from datetime import datetime, timezone
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = os.path.dirname(ROOT)
sys.path.insert(0, ROOT)
import importlib.util
# 2.0.0: the bundled copies (_vendor/, what the ZIP ships) win, exactly as at plugin load; VELORONA_TEST_SYSTEM_LIBS=1 tests installed ones.
if not os.environ.get("VELORONA_TEST_SYSTEM_LIBS"):
    import vendor_bootstrap  # noqa: E402
    vendor_bootstrap.activate()
# Otherwise installed (PyPI) packages win; a sibling checkout is used only for a library that is not installed. aei-link-clearance has no
# sibling fallback: the plugin requires the released package (>=0.3.0,<0.4).
for mod, r in (("aei_mw_exposure", "aei-microwave-link-exposure"), ("aei_geo_features", "aei-geo-features")):
    if importlib.util.find_spec(mod) is None:
        sys.path.insert(0, os.path.join(REPOS, r, "src"))
if "qgis" not in sys.modules:
    q = types.ModuleType("qgis"); qc = types.ModuleType("qgis.core")
    class _Placeholder:
        def __init__(self, *args, **kwargs): pass
    for n in ("QgsCoordinateReferenceSystem", "QgsCoordinateTransform", "QgsProject"):
        setattr(qc, n, _Placeholder)
    q.core = qc; sys.modules["qgis"] = q; sys.modules["qgis.core"] = qc

import aei_link_clearance.terrain as terrain_mod
from core import provider_retry  # noqa: E402
provider_retry._sleep = lambda seconds: None     # the synthetic 503 fixtures would otherwise wait out the backoff; the outcome (NO DATA) is the same
from aei_link_clearance import analyze_link  # noqa: F401
from core import export
from core.engines import microwave_exposure as mw
from core.engines import terrestrial as tr
from core.validation import NoDataError
from core.presentation import terrain as pterrain, weather as pweather
from core.presentation.model import NO_DATA


def rows_from_csv(text):
    reader = csv.reader(io.StringIO(text)); out = []; seen = False
    for row in reader:
        if not seen:
            seen = row[:2] == ["Evidence", "Type"]; continue
        if row: out.append([row[0], row[1]])
    return out


def link_record(fx):
    """The selected link RECORD as the plugin's layers carry it, built from the fixture's REAL fields only: id, the published frequencies and
    (US) a record antenna height when the fixture says the height IS the record's own (height_origin Observed). Source text follows the pack, as
    the plugin's providers set it. Nothing about the expected outcome is read."""
    pack = fx["selection"].get("pack", "ca-ised-fixed")
    us = pack == "us-fcc-uls-micro"
    rec = {"id": fx["id"], "authorization_number": fx["id"],
           "source": ("FCC ULS public access database: Microwave (l_micro), U.S. Federal Communications Commission" if us else "ISED Fixed Service record"),
           "frequencies_mhz": ", ".join(str(v) for v in fx["selection"].get("published_frequencies_mhz", []))}
    if us:
        rec["country"] = "US"
    for key, site in (("site_a_height_m", fx["link"]["site_a"]), ("site_b_height_m", fx["link"]["site_b"])):
        if site.get("height_origin") == "Observed":      # the fixture says this height IS the record's own (ISED column 29 for ca-h-*/rs-ca-*; the frozen us-* mechanism fixtures)
            rec[key] = site["height_m"]
            rec["height_source"] = site.get("height_source", "")
    return rec


def terrain_stage(fx):
    t, L = fx["terrain"], fx["link"]
    a, b = L["site_a"], L["site_b"]
    import requests as rq   # elevation.py imports requests lazily inside get_elevations(), so the module attribute is the seam
    class Resp:
        def __init__(self, body, err=None): self.body, self.err = body, err
        def raise_for_status(self):
            if self.err: raise rq.exceptions.HTTPError(self.err)
        def json(self): return self.body
    by_point = {(round(s[0], 5), round(s[1], 5)): s[2] for s in t.get("samples", [])}
    def fake_get(url, params=None, timeout=None):
        if t["mode"] == "error": return Resp(None, t["error"])
        asked = [(round(float(la), 5), round(float(lo), 5)) for la, lo in zip(params["latitude"].split(","), params["longitude"].split(","))]
        if asked and all(k in by_point for k in asked):
            return Resp({"elevation": [by_point[k] for k in asked]})   # the value of each requested point (nulls included, as a provider could return them)
        return Resp({"elevation": [s[2] for s in t["samples"]]})       # a fixture whose samples do not match the request (wrong count): as given
    from core import elevation_source
    elevation_source.reset_online_provider()      # the provider caches heights by point; one fixture must not see another's
    orig = rq.get
    rq.get = fake_get          # the library's own get_elevations() runs; only the HTTP edge is replaced
    try:
        try:
            params = {"site_a_height_m": a["height_m"], "site_b_height_m": b["height_m"], "frequency_ghz": L["frequency_ghz"], "n_samples": 50}
            # The Fixed Service link flow: terrain started from the selected LINK RECORD (plugin.py run_terrestrial), which is what the Map's
            # terrestrialAnalyze does for one selected link. The record's published frequencies reach the engine, so the frequency's origin
            # (record vs user override) is decided by the engine, not asserted here.
            link_attrs = link_record(fx)
            res = tr.analyze_link_record(link_attrs, (a["lat"], a["lon"]), (b["lat"], b["lon"]), params)
            r = res.result
        except NoDataError as exc:
            return {"noData": exc.reasons, "native_status": "NO DATA", "via": "core.engines.terrestrial.analyze_link_record()"}
        except Exception as exc:                      # not NO DATA: reported as UNEXPECTED so it can never pass as a decision
            return {"error": "%s: %s" % (type(exc).__name__, exc), "unexpected": True, "via": "core.engines.terrestrial.analyze_link_record()"}
    finally:
        rq.get = orig
    brief = pterrain.terrain_brief(res)
    crit = pterrain.critical_point(r)
    return {
        "geometry": {"distance_km": r.distance_km, "bearing_deg": r.bearing_deg},
        "clearance": {"critical_index": next(i for i, p in enumerate(r.profile) if p is crit), "critical_distance_from_a_km": crit.distance_from_a_km,
                      "available_m": r.terrain_clearance_m, "required_m": r.required_clearance_m,
                      "margin_m": r.terrain_clearance_m - r.required_clearance_m, "ratio": r.clearance_ratio,
                      "percent_fresnel_clear": r.percent_fresnel_clear, "fresnel_radius_m": r.first_fresnel_radius_m},
        "los_status": r.los_status, "near_threshold": r.near_threshold, "native_status": brief.status,
        "explanation": pterrain.terrain_explanation(r), "status_reason": brief.reason,
        "provenance": rows_from_csv(export.result_to_csv(res)),
    }


def weather_stage(fx):
    w, L = fx["weather"], fx["link"]
    a, b = L["site_a"], L["site_b"]

    import requests.exceptions as rq_exc
    class Resp:
        def __init__(self, body): self.body = body
        def raise_for_status(self):
            if self.body is None: raise rq_exc.HTTPError(w["error"])
        def json(self): return {"utc_offset_seconds": 0, "current": self.body}

    def get(url, params=None, timeout=None):
        if "api.open-meteo.com/v1/forecast" not in url: raise RuntimeError("unexpected URL in parity run: " + url)
        if w["mode"] == "error": return Resp(None)
        site = "A" if abs(params["latitude"] - a["lat"]) < 1e-9 else "B"
        return Resp(w["sites"][site]["open_meteo_current"])

    src = link_record(fx)["source"]
    params = {"frequency_ghz": L["frequency_ghz"], "polarization": L["polarization"], "fade_margin_db": L["fade_margin_db"]}
    origins = {"frequency_ghz": (L["frequency_origin"], "fixture"), "polarization": ("Assumed", "fixture"), "fade_margin_db": ("Assumed", "fixture")}

    def no_history(*args, **kw): raise RuntimeError("history is not part of the parity fixture")
    # The fixture's readings are fixed in time: the clock is set to the newer one, so the staleness rule does not apply here (parity/stage1 tests it).
    now = 0.0 if w["mode"] == "error" else max(datetime.fromisoformat(x["open_meteo_current"]["time"]).replace(tzinfo=timezone.utc).timestamp()
                                                 for x in w["sites"].values())
    saved = (mw.eccc.find_nearest_station, mw.eccc.get_radar_precipitation)
    mw.eccc.find_nearest_station = lambda *x, **k: None
    mw.eccc.get_radar_precipitation = lambda *x, **k: None
    try:
        try:
            res = mw.analyze_link_record((a["lat"], a["lon"]), (b["lat"], b["lon"]), {"authorization_number": fx["id"], "source": src}, params,
                                         provider=mw.TypedPrecipitationProvider(get=get), history_fetcher=no_history, now=now)
        except NoDataError as exc:
            return {"noData": exc.reasons, "native_status": "NO DATA", "via": "core.engines.microwave_exposure.analyze_link_record()"}
        except Exception as exc:
            return {"error": "%s: %s" % (type(exc).__name__, exc), "unexpected": True, "via": "core.engines.microwave_exposure.analyze_link_record()"}
    finally:
        mw.eccc.find_nearest_station, mw.eccc.get_radar_precipitation = saved
    brief = pweather.exposure_brief(res, origins)
    e = res.exposure; att = e.attenuation
    p = res.precipitation.get(e.source_site_id)
    return {
        "precip": {"rate_mm_h": e.rain_rate_mm_h, "basis": p.basis if p else None, "class": p.precip_class if p else None, "flags": list(p.flags) if p else [],
                   "driver_site": e.source_site_id, "total_mm": p.total_mm if p else None, "rain_mm": p.rain_mm if p else None,
                   "showers_mm": p.showers_mm if p else None, "snowfall_cm": p.snowfall_cm if p else None, "frozen_mm": p.frozen_mm if p else None,
                   "has_frozen": p.has_frozen if p else None},
        "exposure": {"path_km": att.path_length_km, "specific_attenuation_db_km": att.specific_attenuation_db_km,
                     "effective_path_km": att.effective_path_length_km, "attenuation_db": att.predicted_attenuation_db,
                     "ratio": e.exposure_ratio, "severity": e.severity, "fade_margin_db": e.link.fade_margin_db,
                     "fade_remaining_db": e.link.fade_margin_db - att.predicted_attenuation_db},
        "native_status": brief.status, "status_reason": brief.reason, "caveats": brief.caveats,
        # The Fixed Service link flow (plugin.py: run_link_investigation) exports a LinkInvestigation, whose rows follow the parameter ORIGINS.
        "provenance": rows_from_csv(export.result_to_csv(SimpleNamespace(
            kind="link-investigation", exposure=res, param_origins=origins, weather_error=None,
            entry=SimpleNamespace(data={"authorization_number": fx["id"], "source": src, "frequencies_mhz": fx["selection"]["published_frequencies_mhz"]},
                                  site_a_point=(a["lat"], a["lon"]), site_b_point=(b["lat"], b["lon"]))))),
    }


if __name__ == "__main__":
    out = []
    for path in sys.argv[1:]:
        fx = json.load(open(path))
        t, w = terrain_stage(fx), weather_stage(fx)
        from core.presentation.model import worst    # the plugin's own worst-of (owner-approved P6)
        st = lambda d: d.get("native_status")
        out.append({"product": "qgis", "fixture": fx["id"], "terrain": t, "weather": w, "overall": worst(st(t), st(w)) if st(t) and st(w) else None})
    json.dump(out, sys.stdout, indent=1)
