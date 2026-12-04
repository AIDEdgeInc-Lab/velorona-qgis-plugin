#!/usr/bin/env python3
"""2.0.0 satellite parity: the bundled pure-Python sgp4 vs the compiled sgp4 that a pip install gave 1.x users.

Both runs use the plugin's own code path (core/sources/satellite_feed.earth_satellite + ensure_propagates, then the look-angle formula of
core/engines/satellite_earth_space.analyze) on: the ISS TLE used by tests/qgis_e2e.py, the 71-record synthetic LEO group
(tests/fixtures/orbitdata), and three deep-space element sets (GEO, GPS, Molniya: SGP4's SDP4 branch). Each satellite is evaluated from three
ground stations at 49 times (every 30 min over 24 h from its epoch). No network.

    # 1) compiled: a Python with sgp4 installed (accelerated) and the libraries installed
    VELORONA_TEST_SYSTEM_LIBS=1 python parity/sgp4_pure_vs_compiled.py run > compiled.json
    # 2) pure: the bundled _vendor/ (what the ZIP ships)
    python parity/sgp4_pure_vs_compiled.py run > pure.json
    python parity/sgp4_pure_vs_compiled.py compare compiled.json pure.json
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ISS = ("1 25544U 98067A   26261.50000000  .00016717  00000-0  10270-3 0  9000",
       "2 25544  51.6400 208.9163 0006317  69.9862 290.1974 15.49181247 10000")
DEEP = [  # (name, mean motion rev/day, eccentricity, inclination, arg of pericenter)
    ("SYNTH-GEO", 1.00273, 0.0002, 0.05, 0.0),
    ("SYNTH-GPS", 2.00563, 0.0100, 55.0, 30.0),
    ("SYNTH-MOLNIYA", 2.00600, 0.7400, 63.4, 270.0),
]
STATIONS = [("Toronto", 43.65, -79.38, 76.0), ("Vancouver", 49.28, -123.12, 70.0), ("Phoenix", 33.45, -112.07, 331.0)]
TOLERANCE = {"elevation_deg": 1e-6, "azimuth_deg": 1e-6, "slant_range_km": 1e-5}   # ~ mm in range; the C++ and Python ports agree far below this


def _omm(name, norad, mm, ecc, inc, argp):
    return {"OBJECT_NAME": name, "OBJECT_ID": "2026-900A", "EPOCH": "2026-10-01T00:00:00.000000", "MEAN_MOTION": mm, "ECCENTRICITY": ecc,
            "INCLINATION": inc, "RA_OF_ASC_NODE": 40.0, "ARG_OF_PERICENTER": argp, "MEAN_ANOMALY": 10.0, "EPHEMERIS_TYPE": 0,
            "CLASSIFICATION_TYPE": "U", "NORAD_CAT_ID": norad, "ELEMENT_SET_NO": 999, "REV_AT_EPOCH": 1, "BSTAR": 0.0,
            "MEAN_MOTION_DOT": 0, "MEAN_MOTION_DDOT": 0}


def run():
    if not os.environ.get("VELORONA_TEST_SYSTEM_LIBS"):
        import vendor_bootstrap
        vendor_bootstrap.activate()
    import types
    if "qgis" not in sys.modules:                       # satellite_feed only needs the stdlib + skyfield; stub qgis for its package imports
        q = types.ModuleType("qgis"); qc = types.ModuleType("qgis.core"); q.core = qc
        sys.modules["qgis"], sys.modules["qgis.core"] = q, qc
    import sgp4
    import sgp4.api
    import skyfield
    from skyfield.api import load, wgs84
    from core.sources import satellite_feed

    ts = load.timescale()
    with open(os.path.join(ROOT, "tests", "fixtures", "orbitdata", "synthetic_leo_group.json"), encoding="utf-8") as f:
        sats = [(r["OBJECT_NAME"], None, None, json.dumps(r)) for r in json.load(f)]
    sats.insert(0, ("ISS (ZARYA)", ISS[0], ISS[1], None))
    sats += [(n, None, None, json.dumps(_omm(n, 200001 + i, *rest))) for i, (n, *rest) in enumerate(DEEP)]
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    rows = []
    for name, l1, l2, omm_json in sats:
        try:
            sat = satellite_feed.earth_satellite(l1, l2, omm_json, name, ts)
        except (ValueError, KeyError, TypeError) as exc:              # the fixture carries deliberately malformed records
            rows.append(dict(sat=name, station="-", k=-1, error=f"{type(exc).__name__}: {exc}"))
            continue
        for sname, lat, lon, alt in STATIONS:
            observer = wgs84.latlon(lat, lon, elevation_m=alt)
            for k in range(49):
                when = (datetime(2026, 9, 18, 12, tzinfo=timezone.utc) if l1 else start) + timedelta(minutes=30 * k)
                try:
                    satellite_feed.ensure_propagates(sat, when)
                except ValueError as exc:
                    rows.append(dict(sat=name, station=sname, k=k, error=str(exc)))
                    continue
                el, az, dist = (sat - observer).at(ts.from_datetime(when)).altaz()
                rows.append(dict(sat=name, station=sname, k=k, elevation_deg=float(el.degrees), azimuth_deg=float(az.degrees), slant_range_km=float(dist.km),
                                 visible=bool(el.degrees >= 10.0)))
    meta = dict(sgp4=getattr(sgp4, "__version__", "?"), accelerated=bool(getattr(sgp4.api, "accelerated", False)), sgp4_file=sgp4.__file__,
                skyfield=skyfield.__version__, satellites=len(sats), rows=len(rows))
    json.dump(dict(meta=meta, rows=rows), sys.stdout)


def _outcomes(rows):
    """{(sat, station, k): row-or-"refused"}. A record that cannot be turned into a satellite (k == -1) is refused at every station/time: that is
    what the plugin does with it either way (build_rows skips it and counts propagation_failed; analyze raises ValueError)."""
    out, refused_sats, keys = {}, set(), set()
    for r in rows:
        if r["k"] == -1:
            refused_sats.add(r["sat"])
        else:
            keys.add((r["station"], r["k"]))
            out[(r["sat"], r["station"], r["k"])] = "refused" if "error" in r else r
    for sat in refused_sats:
        for station, k in keys:
            out[(sat, station, k)] = "refused"
    return out


def compare(a_path, b_path):
    a, b = json.load(open(a_path)), json.load(open(b_path))
    print("A:", a["meta"]); print("B:", b["meta"])
    oa, ob = _outcomes(a["rows"]), _outcomes(b["rows"])
    problems, notes, worst, values = [], [], {k: 0.0 for k in TOLERANCE}, 0
    if set(oa) != set(ob):
        problems.append(f"different (satellite, station, time) keys: {len(set(oa) ^ set(ob))}")
    for key in sorted(set(oa) & set(ob)):
        ra, rb = oa[key], ob[key]
        if (ra == "refused") != (rb == "refused"):
            problems.append(f"{key}: one implementation gives a value, the other refuses")
            continue
        if ra == "refused":
            continue
        values += 1
        if ra["visible"] != rb["visible"]:
            problems.append(f"{key}: visibility differs")
        for field, tol in TOLERANCE.items():
            d = abs(ra[field] - rb[field])
            if field == "azimuth_deg":
                d = min(d, 360.0 - d)
            worst[field] = max(worst[field], d)
            if d > tol:
                problems.append(f"{key}: {field} differs by {d}")
    ea = {r["sat"]: r["error"] for r in a["rows"] if "error" in r}
    eb = {r["sat"]: r["error"] for r in b["rows"] if "error" in r}
    for sat in sorted(set(ea) | set(eb)):
        if ea.get(sat) != eb.get(sat):
            notes.append(f"{sat}: refused in both, different message: A {ea.get(sat)!r} / B {eb.get(sat)!r}")
    if a["meta"]["accelerated"] == b["meta"]["accelerated"]:
        problems.append("both runs used the same sgp4 implementation: nothing was compared")
    refused = sum(1 for v in oa.values() if v == "refused")
    print(f"{len(oa)} (satellite, station, time) outcomes: {values} values compared, {refused} refused in both; worst |diff|: "
          + ", ".join(f"{k}={v:.3e}" for k, v in worst.items()))
    for n in notes:
        print("  NOTE", n)
    for p in problems[:20]:
        print("  PROBLEM", p)
    print("PASS" if not problems else f"FAIL ({len(problems)} problems)")
    return 1 if problems else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["run"]:
        run()
    elif sys.argv[1:2] == ["compare"]:
        sys.exit(compare(sys.argv[2], sys.argv[3]))
    else:
        sys.exit(__doc__)
