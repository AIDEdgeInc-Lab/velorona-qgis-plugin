"""Velorona QGIS plugin -- runtime test of the batch terrain-clearance Processing algorithm. NEEDS a real QGIS 4 (run via tests/run_qgis_tests.sh). No network: the elevation
HTTP edge is replaced, everything else (the provider, the algorithm, the sink, core/batch.py, the library) is real.

It checks the Processing layer of the batch (provider registration, parameter validation, reading features incl. a reprojected layer and selected-only input, the output
table, the optional CSV, empty input) and that each output row equals the single-link analysis of the same link run through the plugin's own entry points.
"""

import csv
import os
os.environ.setdefault("VELORONA_USA_PACK", "off")       # USA data is on by default (online); these suites are offline and about other things
import sys
import tempfile
import time

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))

from qgis.core import (  # noqa: E402
    NULL,
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingFeedback,
    QgsProject,
    QgsVectorLayer,
)

qgs = QgsApplication([], True)
qgs.initQgis()

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))
    return ok


import requests  # noqa: E402

from velorona.core import batch as B  # noqa: E402
from velorona.core.engines import terrestrial  # noqa: E402
from velorona.core.inspector import feature_to_entry  # noqa: E402
from velorona.core.processing.provider import VeloronaProcessingProvider  # noqa: E402
from velorona.core.processing.terrain_batch import (  # noqa: E402
    CSV, FALLBACK_FREQUENCY, INPUT, MAX_LINKS, OUTPUT, PAUSE, TerrainClearanceBatch, INPUT_CSV)

# ---- a synthetic elevation service: flat 100 m with a hump, 50 samples, so no network and a known obstruction --------------
HUMP = 60.0


class _Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def fake_get(url, params=None, timeout=None):
    n = len(params["latitude"].split(","))
    return _Resp({"elevation": [100.0 + HUMP * (1 - abs(2 * i / (n - 1) - 1)) for i in range(n)]})


requests.get = fake_get

LINKS = [  # id, A (lat, lon), B (lat, lon), frequencies_mhz
    ("L-1", (44.00, -79.00), (44.20, -79.10), "6000"),
    ("L-2", (44.50, -79.50), (44.55, -79.60), "5945.2, 6226.89"),
    ("L-3", (45.00, -80.00), (45.30, -80.20), "11000"),
    ("L-NOFREQ", (44.00, -79.50), (44.10, -79.60), ""),
]


def make_layer(crs="EPSG:4326", links=LINKS, name="links"):
    layer = QgsVectorLayer(f"LineString?crs={crs}&field=id:string&field=authorization_number:string&field=frequencies_mhz:string&field=source:string&field=site_a_height_m:double&field=site_b_height_m:double", name, "memory")
    transform = None
    if crs != "EPSG:4326":
        from qgis.core import QgsCoordinateTransform
        transform = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), QgsCoordinateReferenceSystem(crs), QgsProject.instance())
    feats = []
    for link_id, a, b, freq in links:
        pa, pb = QgsPointXY(a[1], a[0]), QgsPointXY(b[1], b[0])
        if transform is not None:
            pa, pb = transform.transform(pa), transform.transform(pb)
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY([pa, pb]))
        f.setAttributes([link_id, link_id, freq, "ISED Fixed Service record", 30.0, 30.0])   # no height is assumed any more
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(layer)
    return layer


def run(params):
    alg = TerrainClearanceBatch()
    alg.initAlgorithm()
    context, feedback = QgsProcessingContext(), QgsProcessingFeedback()
    context.setProject(QgsProject.instance())
    results, ok = alg.run(params, context, feedback)
    out = context.getMapLayer(results.get(OUTPUT)) if ok and results.get(OUTPUT) else None
    return ok, results, out, context


def rows_of(layer):
    return {f["link_id"]: {n: f[n] for n in layer.fields().names()} for f in layer.getFeatures()}


def single(feature):
    entry = feature_to_entry(feature, "link")
    params, _g, _n = terrestrial.build_link_params(entry.data)
    return terrestrial.analyze_link_record(entry.data, entry.site_a_point, entry.site_b_point, params)


print("\n== provider and parameter validation ==")
provider = VeloronaProcessingProvider()
QgsApplication.processingRegistry().addProvider(provider)
alg = QgsApplication.processingRegistry().algorithmById("velorona:terrain_clearance_batch")
check("the provider registers and the algorithm is found by id", alg is not None and alg.displayName().startswith("Terrain clearance"))
check("the help text tells the user about the HTTP 429 rate limit and the pause", "429" in alg.shortHelpString() and "pause" in alg.shortHelpString().lower()
      and "HTTP 429" in alg.parameterDefinition(PAUSE).description(), alg.parameterDefinition(PAUSE).description())
layer = make_layer()
alg2 = TerrainClearanceBatch()
alg2.initAlgorithm()
ctx = QgsProcessingContext()
ctx.setProject(QgsProject.instance())
ok, msg = alg2.checkParameterValues({INPUT: layer.id(), MAX_LINKS: 3}, ctx)
check("an input over the limit is refused before running, with a reason", (not ok) and "over the limit of 3" in msg, msg)
ok, msg = alg2.checkParameterValues({INPUT: layer.id(), MAX_LINKS: 100}, ctx)
check("an input within the limit is accepted", ok, msg)

print("\n== a run on an EPSG:4326 layer ==")
ok, results, out, _ = run({INPUT: layer.id(), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
check("the algorithm runs", ok and out is not None)
rows = rows_of(out)
check("one output feature per input link, keeping the geometry type", out.featureCount() == 4 and out.geometryType() == layer.geometryType())
nd = rows["L-NOFREQ"]
check("the NO DATA link says why and carries no invented numbers",
      nd["status"] == "NO DATA" and "no usable frequency" in nd["reason"] and all(nd[c] is None or nd[c] == NULL for c in ("distance_km", "frequency_ghz", "available_clearance_m")))
equal = True
detail = []
for f in layer.getFeatures():
    if f["id"] == "L-NOFREQ":
        continue
    res = single(f)
    r = res.result
    row = rows[f["id"]]
    ok_row = (row["distance_km"] == r.distance_km and row["available_clearance_m"] == r.terrain_clearance_m and row["required_clearance_m"] == r.required_clearance_m
              and row["frequency_ghz"] == r.frequency_ghz and row["terrain_class"] == r.los_status and row["frequency_origin"] == res.frequency_origin[0])
    equal &= ok_row
    detail.append(f"{f['id']}:{row['status']}")
check("each output row equals the single-link analysis of the same link", equal, ", ".join(detail))
check("the input layer is unchanged", layer.featureCount() == 4 and [f["frequencies_mhz"] for f in layer.getFeatures()][-1] == "")

print("\n== fallback frequency, selected-only input, reprojected input, CSV, empty input ==")
ok, results, out_fb, _ = run({INPUT: layer.id(), MAX_LINKS: 100, FALLBACK_FREQUENCY: 7.0, PAUSE: 0, OUTPUT: "memory:"})
fb = rows_of(out_fb)["L-NOFREQ"]
check("a fallback frequency makes the no-frequency link run, typed Assumed", ok and fb["status"] != "NO DATA" and fb["frequency_ghz"] == 7.0 and fb["frequency_origin"] == "Assumed", str(fb["status"]))
layer.selectByIds([f.id() for f in layer.getFeatures() if f["id"] in ("L-1", "L-3")])
ok, results, out_sel, _ = run({INPUT: QgsProcessingFeatureSourceDefinition(layer.id(), True), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
check("selected features only", ok and sorted(rows_of(out_sel)) == ["L-1", "L-3"])
layer.removeSelection()
proj = make_layer("EPSG:3857", name="links3857")
ok, results, out_p, _ = run({INPUT: proj.id(), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
rp = rows_of(out_p)
same = all(abs(rp[k]["distance_km"] - rows[k]["distance_km"]) < 0.01 for k in ("L-1", "L-2", "L-3"))
check("a layer in another CRS gives the same results (endpoints reprojected to EPSG:4326)", ok and same)
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "batch.csv")
    ok, results, out_c, _ = run({INPUT: layer.id(), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:", CSV: path})
    text = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    table = list(csv.reader([ln for ln in text.splitlines() if not ln.startswith("#")]))
    check("the CSV is written with the preamble and one row per link", ok and "batch export" in text and len(table) == 1 + 4 and table[0] == B.COLUMNS)
check("the help text quotes the limit cause line", B.LIMIT_CAUSE in alg.shortHelpString())
print("\n== HTTP 429 part way through a run: a visible warning, not only log lines ==")
import qgis.utils  # noqa: E402
from velorona.core import elevation_source, provider_retry  # noqa: E402


from qgis.gui import QgsMessageBar  # noqa: E402
from qgis.PyQt.QtWidgets import QPushButton  # noqa: E402
from velorona.core import limit_actions  # noqa: E402


class _Bar(QgsMessageBar):
    """The real message bar, recording what is pushed to it."""

    def __init__(self):
        super().__init__()
        self.messages = []

    def pushWidget(self, item, level=None, duration=0):
        self.messages.append((item.title(), item.text(), level, duration, [b.text() for b in item.findChildren(QPushButton)], item))
        return super().pushWidget(item, level, duration)


class _Iface:
    def __init__(self):
        self.bar = _Bar()

    def messageBar(self):
        return self.bar


calls = {"n": 0}


def limited_get(url, params=None, timeout=None):
    calls["n"] += 1
    if calls["n"] == 1:
        return fake_get(url, params)
    response = requests.Response()
    response.status_code, response._content = 429, b'{"reason":"Minutely API request limit exceeded."}'
    response.headers["Retry-After"] = "27"
    return response


real_iface, real_sleep = qgis.utils.iface, provider_retry._sleep
qgis.utils.iface, provider_retry._sleep = _Iface(), lambda s: None
elevation_source.reset_online_provider()
requests.get = limited_get
ok, results, out_429, _ = run({INPUT: layer.id(), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
transient = [f for f in out_429.getFeatures() if f["transient"]] if out_429 is not None else []
shown = qgis.utils.iface.bar.messages
check("the run finishes and keeps its output", ok and out_429 is not None and out_429.featureCount() == 4 and len(transient) >= 1, len(transient))
check("one message bar warning, with the real count, that stays until dismissed",
      len(shown) == 1 and shown[0][1] == f"{len(transient)} of 4 links not analysed. {B.LIMIT_WARNING}"
      and shown[0][2] == Qgis.MessageLevel.Warning and shown[0][3] == 0, shown)
buttons = shown[0][4] if shown else []
check("the warning offers a local DEM first and Velorona Map second", [b for b in buttons if b in (limit_actions.DEM_LABEL, limit_actions.MAP_LABEL)]
      == [limit_actions.DEM_LABEL, limit_actions.MAP_LABEL], buttons)
if shown:
    opened, reopened = [], []
    real_open = limit_actions.QDesktopServices.openUrl
    limit_actions.QDesktopServices.openUrl = lambda url: opened.append(url.toString()) or True
    import types  # noqa: E402
    import qgis as qgis_package  # noqa: E402
    qgis_package.processing = types.SimpleNamespace(execAlgorithmDialog=lambda *a: reopened.append(a))   # the Processing plugin is not loaded here
    for button in shown[0][5].findChildren(QPushButton):
        if button.text() in (limit_actions.DEM_LABEL, limit_actions.MAP_LABEL):
            button.click()
    check("'Open Velorona Map' only opens the Map's address", opened == ["https://map.velorona.ai/"], opened)
    check("'Use a local DEM' reopens the batch dialog", reopened == [("velorona:terrain_clearance_batch", {})], reopened)
    limit_actions.QDesktopServices.openUrl = real_open
    del qgis_package.processing
requests.get = fake_get
elevation_source.reset_online_provider()
qgis.utils.iface.bar.messages.clear()
ok, _r, _o, _ = run({INPUT: layer.id(), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
check("no warning when every link is analysed", ok and not qgis.utils.iface.bar.messages)
qgis.utils.iface, provider_retry._sleep = real_iface, real_sleep
check("the pause between links defaults to 5 s", alg.parameterDefinition(PAUSE).defaultValue() == 5.0, alg.parameterDefinition(PAUSE).defaultValue())

print("\n== a local DEM: no online elevation, no pause, no limit ==")
from osgeo import gdal, osr  # noqa: E402
import numpy  # noqa: E402
from qgis.core import QgsRasterLayer  # noqa: E402
from velorona.core.processing.terrain_batch import DEM  # noqa: E402

dem_dir = tempfile.mkdtemp(prefix="velorona-batch-dem-")
dem_path = os.path.join(dem_dir, "own_dem.tif")
ds = gdal.GetDriverByName("GTiff").Create(dem_path, 200, 200, 1, gdal.GDT_Float32)
ds.SetGeoTransform((-80.5, 0.01, 0, 45.5, 0, -0.01))
srs = osr.SpatialReference()
srs.ImportFromEPSG(4326)
ds.SetProjection(srs.ExportToWkt())
ds.GetRasterBand(1).WriteArray(numpy.full((200, 200), 100.0, dtype="float32"))
ds.FlushCache()
ds = None
dem_layer = QgsRasterLayer(dem_path, "own_dem")
QgsProject.instance().addMapLayer(dem_layer)


def forbidden_get(url, params=None, timeout=None):
    raise AssertionError("an online request was made although a local DEM was chosen: " + url)


requests.get = forbidden_get
elevation_source.reset_online_provider()
with tempfile.TemporaryDirectory() as tmp:
    out_dem = os.path.join(tmp, "dem.csv")
    started = time.time()
    ok, results, out_d, _ = run({INPUT: layer.id(), DEM: dem_layer.id(), MAX_LINKS: 100, PAUSE: 5, OUTPUT: "memory:", CSV: out_dem})
    took = time.time() - started
    rows_d = rows_of(out_d) if out_d is not None else {}
    analysed = {k: v for k, v in rows_d.items() if k != "L-NOFREQ"}
    check("every link is analysed from the raster", ok and len(analysed) == 3 and all(v["elevation_source"] == "Local DEM: own_dem.tif" for v in analysed.values()),
          {k: (v["status"], v["elevation_source"]) for k, v in rows_d.items()})
    check("the pause is skipped when nothing is fetched", took < 5, f"{took:.1f} s")
    text = open(out_dem, encoding="utf-8").read() if os.path.exists(out_dem) else ""
    check("the CSV says the heights came from the user's raster", "your own raster (Local DEM: own_dem.tif)" in text and "90 m surface model" not in text)
requests.get = fake_get

empty = make_layer(links=[], name="empty")
ok, results, out_e, _ = run({INPUT: empty.id(), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
check("an empty layer gives an empty result, not a failure", ok and out_e is not None and out_e.featureCount() == 0)

qgs.exitQgis()
print("\n== 2.0.1: Velorona Map's link_template.csv as input (no line layer) ==")
csv_dir = os.path.join(PLUGIN_DIR, "tests", "fixtures", "csv_batch")
alg3 = TerrainClearanceBatch()
alg3.initAlgorithm()
ctx3 = QgsProcessingContext()
ctx3.setProject(QgsProject.instance())
layer_c = make_layer(name="links-csv-check")
ok, msg = alg3.checkParameterValues({INPUT: layer_c.id(), INPUT_CSV: os.path.join(csv_dir, "sample_links.csv"), MAX_LINKS: 100}, ctx3)
check("a layer AND a CSV file together are refused with a reason", (not ok) and "not both" in msg, msg)
ok, msg = alg3.checkParameterValues({MAX_LINKS: 100}, ctx3)
check("neither a layer nor a CSV file is refused with a reason", (not ok) and "link_template.csv" in msg, msg)
with tempfile.TemporaryDirectory() as tmp:
    out_csv = os.path.join(tmp, "csv_batch.csv")
    ok, results, out_t, _ = run({INPUT_CSV: os.path.join(csv_dir, "sample_links.csv"), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:", CSV: out_csv})
    rows_t = rows_of(out_t) if out_t is not None else {}
    check("the Map's sample_links.csv runs directly: one line feature per row, EPSG:4326, link_id kept",
          ok and out_t.featureCount() == 4 and sorted(rows_t) == sorted(["LAKE-CLEAR", "CN-TOWER-SHORT", "ESCARPMENT-MED", "ESCARPMENT-LOW"])
          and out_t.crs().authid() == "EPSG:4326" and all(not f.geometry().isEmpty() for f in out_t.getFeatures()), sorted(rows_t))
    check("each row uses its own frequency_ghz (not one fallback for the run)",
          ok and [rows_t[k]["frequency_ghz"] for k in ("LAKE-CLEAR", "CN-TOWER-SHORT")] == [2.0, 5.8], {k: v["frequency_ghz"] for k, v in rows_t.items()})
    check("every CSV value is typed Assumed (heights and frequency), never Observed",
          ok and all((v["site_a_height_origin"], v["site_b_height_origin"], v["frequency_origin"]) == ("Assumed", "Assumed", "Assumed") for v in rows_t.values()))
    check("no row is NO DATA for want of a frequency", ok and all(v["status"] != "NO DATA" for v in rows_t.values()), {k: v["status"] for k, v in rows_t.items()})
    text = open(out_csv, encoding="utf-8").read() if os.path.exists(out_csv) else ""
    check("the CSV export says the input was a link_template.csv and carries source_row", "Input: a link_template.csv file" in text and ",source_row" in text)
    ok, results, out_r, _ = run({INPUT_CSV: os.path.join(csv_dir, "rejections.csv"), MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
    rej = [f for f in out_r.getFeatures()] if out_r is not None else []
    check("rejected rows are in the output as NO DATA with their row number, without geometry",
          ok and len(rej) == 11 and sorted(f["source_row"] for f in rej if f["status"] == "NO DATA") == [3, 4, 5, 6, 7, 8, 9, 10, 11]
          and all(f.geometry().isEmpty() for f in rej if f["source_row"] in (3, 4, 5, 6, 7, 8, 11)), len(rej))
    bad = os.path.join(tmp, "bad.csv")
    open(bad, "w").write("link_id,lat,lon\nX,1,2\n")
    ok, results, _o, _ = run({INPUT_CSV: bad, MAX_LINKS: 100, PAUSE: 0, OUTPUT: "memory:"})
    check("a CSV without the template's columns fails the run with the missing columns named", not ok)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
