#!/usr/bin/env python3
"""Sampling parity: Velorona Map and the plugin each choose their OWN elevation points over the same synthetic ground, then must agree.

    python3 parity/sampling/run.py <MAP_REPO>          exit 0 = both match each other and the fixture's expectation

The shared fixtures (parity/fixtures) carry their sample points, so they cannot notice a product that samples too coarsely: the 2.0.4 plugin
asked for 50 points whatever the length and called a blocked 93 km path CLEAR. No network; nothing outside this process is written."""
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(HERE))
import runner_qgis  # noqa: E402,F401  (activates the bundled libraries and the empty qgis stand-in)
from aei_link_clearance.terrain import haversine_distance  # noqa: E402
from core.engines import terrestrial as tr  # noqa: E402
from core.presentation import terrain as pterrain  # noqa: E402


class Ground:
    source = "synthetic ground"

    def __init__(self, fx):
        self.a, self.profile = fx["link"]["site_a"], fx["ground_km_m"]

    def get_elevations(self, points):
        g = self.profile
        out = []
        for p in points:
            d = haversine_distance(self.a[0], self.a[1], p[0], p[1])
            for (x0, y0), (x1, y1) in zip(g, g[1:]):
                if d <= x1:
                    out.append(y0 + (d - x0) / (x1 - x0) * (y1 - y0))
                    break
            else:
                out.append(g[-1][1])
        return out


def plugin_side(fx):
    link = fx["link"]
    record = {"id": fx["id"], "country": "US", "source": "FCC ULS public access database: Microwave (l_micro), U.S. Federal Communications Commission",
              "frequencies_mhz": ", ".join(str(v) for v in link["frequencies_mhz"]), "site_a_height_m": link["site_a_height_m"],
              "site_b_height_m": link["site_b_height_m"], "height_source": "FCC ULS AN 'Height to Center RAAT'"}
    params, _ghz, _note = tr.build_link_params(record)
    if fx["typed_heights_m"]:
        params["site_a_height_m"], params["site_b_height_m"] = fx["typed_heights_m"]
    res = tr.analyze_link_record(record, tuple(link["site_a"]), tuple(link["site_b"]), params, elevation_provider=Ground(fx))
    r = res.result
    return {"id": fx["id"], "status": pterrain.terrain_status(r)[0], "note": pterrain.outcome_note(res), "samples": len(r.profile),
            "clearance_m": r.terrain_clearance_m, "obstruction_km": r.obstruction_distance_km}


def differences(name, got, want):
    out = []
    for key, value in want.items():
        other = got[key]
        same = abs(value - other) <= 0.05 if isinstance(value, float) and isinstance(other, float) else value == other
        if not same:
            out.append(f"{got['id']}: {key}: {name} {value!r}, plugin {other!r}")
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    files = sorted(glob.glob(os.path.join(HERE, "*.json")))
    proc = subprocess.run(["node", os.path.join(HERE, "run_map.js"), sys.argv[1], *files], capture_output=True, text=True)
    if proc.returncode:
        sys.exit(f"Map side failed: {proc.stderr}")
    problems = []
    for path, theirs in zip(files, json.loads(proc.stdout)):
        fx = json.load(open(path, encoding="utf-8"))
        ours = plugin_side(fx)
        problems += differences("Map", ours, theirs) + differences("expected", ours, fx["expected"])
        km = "-" if ours["obstruction_km"] is None else f"{ours['obstruction_km']:.2f} km"
        print(f"{fx['id']}: Map {theirs['status']} / {theirs['samples']} pts; plugin {ours['status']} / {ours['samples']} pts; at {km} {ours['note']}")
    for line in problems:
        print("DIVERGE", line)
    print(f"sampling parity: {len(files)} fixtures, {len(problems)} differences")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
