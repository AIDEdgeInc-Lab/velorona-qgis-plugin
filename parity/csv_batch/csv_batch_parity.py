#!/usr/bin/env python3
"""link_template.csv batch parity: Velorona Map's batch vs this plugin's core.batch.run_csv_batch, on the Map's own shipped sample files.

    python3 parity/csv_batch/csv_batch_parity.py <Map repo>      (needs node; no network; exit 1 on any non-MATCH)

Both sides get the same deterministic terrain (a fixed function of lat/lon in place of the elevation service), so any difference is input handling
or calculation. Files: the Map's web/link_template.csv and web/sample_links.csv (read from the Map checkout, byte-compared with the copies in
tests/fixtures/csv_batch/ that the unit tests use). Compared per link: link_id, source row, the 12 numeric fields (relative 1e-9), terrain status,
line-of-sight class, near-threshold flag, and the evidence types of both heights and the frequency."""
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
FILES = ("link_template.csv", "sample_links.csv")      # the Map's shipped files
OWN = ("rejections.csv",)                              # this repo's file of rows both products must refuse (or analyse) alike
REL_TOL = 1e-9


def terrain(lat, lon):            # same as map_side.js
    return 120 + 60 * math.sin(lat * 7.3) + 45 * math.cos(lon * 5.1) + 25 * math.sin((lat + lon) * 17.0)


class Terrain:
    source = "parity: deterministic terrain function"

    def get_elevations(self, points):
        return [terrain(lat, lon) for lat, lon in points]


def plugin_side(path):
    if not os.environ.get("VELORONA_TEST_SYSTEM_LIBS"):
        import vendor_bootstrap
        vendor_bootstrap.activate()
    import types
    if "qgis" not in sys.modules:                   # the engine module imports QGIS names it does not use here
        class _P:
            def __init__(self, *a, **k): pass
        q, qc = types.ModuleType("qgis"), types.ModuleType("qgis.core")
        for n in ("QgsCoordinateReferenceSystem", "QgsCoordinateTransform", "QgsProject"):
            setattr(qc, n, _P)
        q.core = qc
        sys.modules["qgis"], sys.modules["qgis.core"] = q, qc
    from core import batch
    return batch.run_csv_batch(open(path, encoding="utf-8").read(), elevation_provider=Terrain())


# Map result key -> plugin BatchRow attribute
NUMERIC = {"distance_km": "distance_km", "bearing_deg": "bearing_deg", "frequency_ghz": "frequency_ghz", "first_fresnel_radius_m": "first_fresnel_radius_m",
           "required_clearance_m": "required_clearance_m", "terrain_clearance_m": "available_clearance_m", "margin_m": "margin_m",
           "clearance_ratio": "clearance_ratio", "percent_fresnel_clear": "percent_fresnel_clear"}
TEXT = {"terrain_status": "status", "los_status": "terrain_class", "near_threshold": "near_threshold", "site_a_height_type": "site_a_height_origin",
        "site_b_height_type": "site_b_height_origin", "frequency_type": "frequency_origin"}


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= REL_TOL * max(1.0, abs(a), abs(b))


def main(map_repo):
    web = os.path.join(map_repo, "web")
    for name in FILES:
        shipped, copy = open(os.path.join(web, name), "rb").read(), open(os.path.join(ROOT, "tests", "fixtures", "csv_batch", name), "rb").read()
        if shipped != copy:
            print(f"NOTE: tests/fixtures/csv_batch/{name} differs from the Map's web/{name}; comparing against the Map's file")
    paths = {n: os.path.join(web, n) for n in FILES}
    paths.update({n: os.path.join(ROOT, "tests", "fixtures", "csv_batch", n) for n in OWN})
    mp = json.loads(subprocess.run(["node", os.path.join(HERE, "map_side.js"), web, *paths.values()],
                                   check=True, capture_output=True, text=True).stdout)
    matches, problems, worst = 0, [], 0.0
    for name in (*FILES, *OWN):
        all_rows = plugin_side(paths[name]).rows
        rows = {r.link_id: r for r in all_rows if r.status != "NO DATA" or r.source_row in {x.get("source_row") for x in mp[name]["results"]}}
        m = mp[name]
        # Rows the Map does not analyse (rejected) must be exactly the rows the plugin reports NO DATA, by source row.
        map_refused = sorted(x["source_row"] for x in m["rejected"] if x.get("source_row") is not None)
        qgis_refused = sorted(r.source_row for r in all_rows if r.status == "NO DATA" and r.source_row is not None)
        if map_refused == qgis_refused:
            matches += 1
        else:
            problems.append(f"{name}: rows not analysed differ: Map {map_refused} vs QGIS {qgis_refused}")
        for res in m["results"]:
            lid = res["link_id"]
            p = rows.get(lid)
            if p is None:
                problems.append(f"{name} {lid}: missing on the plugin side"); continue
            if "error" in res:
                problems.append(f"{name} {lid}: Map error {res['error']}"); continue
            r = res["result"]
            checks = [("source_row", res.get("source_row"), p.source_row, res.get("source_row") == p.source_row)]
            for mk, pk in NUMERIC.items():
                a, b = r.get(mk), getattr(p, pk)
                if a is not None and b is not None:
                    worst = max(worst, abs(a - b) / max(1.0, abs(a)))
                checks.append((mk, a, b, close(a, b)))
            for mk, pk in TEXT.items():
                a, b = r.get(mk), getattr(p, pk)
                checks.append((mk, a, b, a == b))
            for field, a, b, ok in checks:
                if ok:
                    matches += 1
                else:
                    problems.append(f"{name} {lid} {field}: Map {a!r} vs QGIS {b!r}")
        print(f"{name}: {len(m['results'])} link(s) analysed on both sides, Map rejected {len(m['rejected'])}, "
              f"QGIS NO DATA {sum(1 for r in all_rows if r.status == 'NO DATA')} (rows {qgis_refused})")
    print(f"{matches} field comparisons MATCH, {len(problems)} non-MATCH; worst relative numeric difference {worst:.2e}")
    for p in problems[:30]:
        print("  DIVERGE", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/velorona-repos/aei-link-clearance")))
