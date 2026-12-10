#!/usr/bin/env python3
"""Stage 1 parity: Velorona Map and the plugin apply the same reading-freshness rule and write the same result sentences.

    python3 parity/stage1/run.py <MAP_REPO>          exit 0 = no difference

The shared fixtures (parity/fixtures) set the clock to the reading's own time, so they cannot see the staleness rule, and they do not compare
sentences. Needs a Map checkout that has the rule (web/mwexposure.js endpointReading). No network; nothing is written."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(HERE))
import runner_qgis  # noqa: E402,F401  (activates the bundled libraries and the empty qgis stand-in)
from aei_mw_exposure import MicrowaveLink, MicrowaveSite, Provenance, calculate_exposure  # noqa: E402
from aei_mw_exposure.weather import WeatherObservation  # noqa: E402
from core import weather_freshness, wording  # noqa: E402

NOW = "2026-12-09T18:00:00Z"
READINGS = [
    [["2026-12-09T17:45", 0], ["2026-12-09T17:30", 0]], [["2026-12-09T12:45", -18000], ["2026-12-09T17:50", 0]],
    [["2026-12-09T16:00", 0], ["2026-12-09T16:00", 0]], [["2026-12-09T15:59", 0], ["2026-12-09T17:00", 0]],
    [["2026-12-09T11:00", 0], ["2026-12-09T17:00", 0]], [["2026-12-08T23:00", 0], ["2026-12-09T17:00", 0]],
    [["2026-12-09T19:00", 0], ["2026-12-09T17:00", 0]], [["2026-12-09T19:15", 0], ["2026-12-09T17:00", 0]],
    [[None, 0], ["2026-12-09T17:00", 0]], [["2026-12-09T17:00", None], ["2026-12-09T17:00", 0]],
]
NOTES = [{"ghz": g, "margin": m, "km": k, "rain": r} for g, m, k in ((18.0, 32.0, 8.0), (38.0, 30.0, 5.0), (7.0, 25.0, 40.0)) for r in (0.0, 2.5, 12.0, 30.0, 90.0)]
# No exact .x5 values: Python and JavaScript round those differently in the library text and its port alike.
TERRAIN = [{"los_status": s, "clearance_ratio": c, "obstruction_distance_km": d, "terrain_clearance_m": m}
           for s, c, d, m in (("marginal", 0.76, None, 6.2), ("marginal", 0.02, 3.0, 0.3), ("obstructed", -1.4, 4.21, -12.4), ("obstructed", -0.1, None, -0.6))]


def plugin_side():
    now = datetime.fromisoformat(NOW.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    out = {"freshness": [list(weather_freshness.endpoint_reading([(t, o) for t, o in case], now)) for case in READINGS], "notes": [], "terrain": []}
    for c in NOTES:
        a, b = (MicrowaveSite(id=i, name=i, latitude=49.0, longitude=-123.0 + n * c["km"] / 73.0, provenance=Provenance.REAL, source="s")
                for n, i in enumerate(("A", "B")))
        link = MicrowaveLink(id="L", site_a=a, site_b=b, frequency_ghz=c["ghz"], polarization="V", fade_margin_db=c["margin"],
                             provenance=Provenance.DERIVED, source="s")
        weather = {i: WeatherObservation(latitude=49.0, longitude=-123.0, timestamp=NOW, rain_rate_mm_h=c["rain"], source="s", site_id=i) for i in ("A", "B")}
        e = wording.observation_only(calculate_exposure(link=link, weather_by_site=weather))
        c["km"] = link.length_km          # the Map is given the library's own length, so both compute the same hop
        out["notes"].append([e.severity, e.operational_note])
    for c in TERRAIN:
        out["terrain"].append(wording.terrain_explanation(SimpleNamespace(near_threshold=False, **c)))
    return out


def main(map_repo):
    ours = plugin_side()
    cases = {"now": NOW, "freshness": [{"readings": r, "now": NOW} for r in READINGS], "notes": NOTES, "terrain": TERRAIN}
    done = subprocess.run(["node", os.path.join(HERE, "run_map.js"), map_repo], input=json.dumps(cases), capture_output=True, text=True, check=False)
    if done.returncode:
        print(done.stderr[-2000:])
        return 1
    theirs = json.loads(done.stdout)
    bad = 0
    for part in ("freshness", "notes", "terrain"):
        for i, (m, q) in enumerate(zip(theirs[part], ours[part])):
            if m != q:
                bad += 1
                print(f"DIVERGE {part}[{i}]: Map {m!r} / plugin {q!r}")
    bands = sorted({s for s, _ in ours["notes"]})
    print(f"stage 1 parity: {len(READINGS)} reading cases, {len(NOTES)} weather sentences (bands {', '.join(bands)}), {len(TERRAIN)} terrain sentences, "
          f"{bad} differences")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
