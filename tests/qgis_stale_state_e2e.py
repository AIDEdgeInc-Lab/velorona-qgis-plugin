"""2.1.2 regressions in a real QGIS runtime (offscreen), with a SYNTHETIC US pack and no network: deleted layers, project switching and reopening,
results that must belong to the selected link, the US attribute schema, records sharing one path, and licence expiry / review flags.
Run like qgis_usa_e2e.py (see tests/run_qgis_tests.sh)."""
import os
import sys
import tempfile
import time

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
sys.path.insert(0, os.path.join(PLUGIN_DIR, "tests"))

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsProject, QgsRectangle)  # noqa: E402
from qgis.gui import QgsMapCanvas, QgsMessageBar  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication, QMainWindow  # noqa: E402

qgs = QgsApplication([], True)
qgs.initQgis()
RESULTS, ERRORS, LOG = [], [], []
sys.excepthook = lambda t, v, tb: ERRORS.append(f"{t.__name__}: {v}")     # an exception in a Qt slot lands here, as in the QGIS error bar
QgsApplication.messageLog().messageReceived.connect(lambda message, *a: LOG.append(message))


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail and not ok else ""))


def scenario(title, fn):
    print(f"\n== {title} ==")
    try:
        fn()
    except Exception as exc:
        check(f"{title}: ran without an exception", False, f"{type(exc).__name__}: {exc}")


class FakeIface:
    def __init__(self):
        self.window = QMainWindow()
        self.canvas = QgsMapCanvas()
        self.window.setCentralWidget(self.canvas)
        self.canvas.resize(800, 600)
        self.bar = QgsMessageBar(self.window)

    def mapCanvas(self): return self.canvas
    def mainWindow(self): return self.window
    def messageBar(self): return self.bar
    def addToolBarIcon(self, a): pass
    def addPluginToMenu(self, m, a): pass
    def removePluginMenu(self, m, a): pass
    def removeToolBarIcon(self, a): pass
    def setActiveLayer(self, layer): self.active = layer
    def activeLayer(self): return getattr(self, "active", None)
    def addDockWidget(self, area, dock): self.window.addDockWidget(area, dock)
    def removeDockWidget(self, dock): self.window.removeDockWidget(dock)


import usa_pack_builder as B  # noqa: E402
from velorona.plugin import USA_PACK_ENV, USA_PACK_KEY, USA_PACK_SCOPE, VeloronaPlugin  # noqa: E402
from velorona.core import export, layers as L  # noqa: E402
from velorona.core.engines import terrestrial  # noqa: E402
from velorona.core.inspector import feature_to_entry  # noqa: E402

# SYNTHETIC: X-1 and Y-1 have the same two ends (reversed), Z-1 shares one end with them. X-1 has a passed expiry date and review flags.
TILE = {"40_-106": {"sites": [B.S_LOW, B.S_HIGH, B.S_FAR], "links": [
    B.link("fcc-link-1-1", "WAAA001", 1, 0, 1, [11245.0], x="2020-01-01", q=["expiration_before_source_date", "unusual_frequency"]),
    B.link("fcc-link-4-1", "WDDD004", 1, 1, 0, [6078.625]),
    B.link("fcc-link-2-1", "WBBB002", 1, 0, 2, [18700.0])]}}
pack = B.write_pack(os.path.join(tempfile.mkdtemp(prefix="velorona-stale-"), "us"), TILE)
os.environ.pop(USA_PACK_ENV, None)
iface = FakeIface()
project = QgsProject.instance()
project.clear()
plugin = VeloronaPlugin(iface)
plugin._ensure_basemap = lambda: None
SHOWN = []
plugin._warn = lambda m: SHOWN.append(m)
plugin._error = lambda m: SHOWN.append(m)
plugin._request_link_weather = lambda *a: None      # no live weather
plugin.initGui()


def spin(seconds=0.4):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qgs.processEvents()
        time.sleep(0.02)


def set_view(*box):
    iface.canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    iface.canvas.setExtent(QgsRectangle(*box))


def load():
    project.writeEntry(USA_PACK_SCOPE, USA_PACK_KEY, pack)
    set_view(-106.0, 40.0, -105.0, 42.0)
    plugin.load_usa_view()
    spin()


def links():
    return L.find_owned_layer(project, L.SOURCE_US_LINKS)


def fid(ref):
    return next(f.id() for f in links().getFeatures() if f["authorization_number"] == ref)


def select(ref):
    ERRORS.clear()
    links().selectByIds([fid(ref)])
    spin()


def shown_ref():
    r = plugin.dock._result if plugin.dock is not None else None
    if r is None:
        return None
    entry = getattr(r, "entry", None)
    return (entry.data if entry is not None else getattr(r, "record", None) or {}).get("authorization_number")


def exports_enabled():
    return not plugin.dock.export_button.isHidden()


def context_layers():
    return [l for l in project.mapLayers().values() if l.name() == "Shared endpoints"]


def schema():
    LOG.clear()
    load()
    from velorona.core.countries.usa_fields import US_LINK_FIELDS
    spec = [n for n, _ in US_LINK_FIELDS]
    check("the US link schema names every field once", len(spec) == len(set(spec)), str(sorted(n for n in set(spec) if spec.count(n) > 1)))
    check("the layer has exactly the schema's fields", [f.name() for f in links().fields()] == spec)
    check("loading reports no 'too many attributes'", not any("too many attributes" in m for m in LOG), str(LOG[:2]))
    f = next(f for f in links().getFeatures() if f["authorization_number"] == "WAAA001-1")
    check("values are aligned with their fields", f["expiration_date"] == "2020-01-01" and f["call_sign"] == "WAAA001"
          and f["frequencies_mhz"] == "11245" and f["pack_generated"] == "2026-10-03")


def deleted_layer():
    load()
    select("WAAA001-1")
    check("first selection shows its own link", shown_ref() == "WAAA001-1" and context_layers())
    project.removeMapLayer(context_layers()[0].id())
    select("WBBB002-1")
    check("after deleting Shared endpoints the next link is shown", shown_ref() == "WBBB002-1", f"{shown_ref()} {ERRORS}")
    select("WDDD004-1")
    check("and the one after that", shown_ref() == "WDDD004-1" and not ERRORS, f"{shown_ref()} {ERRORS}")
    check("the export names the selected link", "WDDD004-1" in export.result_to_csv(plugin.dock._result).splitlines()[1])


def failed_analysis():
    select("WAAA001-1")
    original = plugin._investigate_link

    def broken(entry):
        raise ValueError("synthetic failure")
    plugin._investigate_link = broken
    try:
        select("WBBB002-1")
    finally:
        plugin._investigate_link = original
    check("a failed analysis leaves no other link's result", shown_ref() in (None, "WBBB002-1"), str(shown_ref()))
    check("and no export of it", shown_ref() is not None or not exports_enabled())


def late_result():
    import requests
    original = requests.get

    class Resp:
        def raise_for_status(self): pass

        def __init__(self, n): self.n = n

        def json(self): return {"elevation": [100.0] * self.n}

    def slow(url, params=None, **k):
        time.sleep(0.6)
        return Resp(len(params["latitude"].split(",")))
    requests.get = slow
    try:
        select("WAAA001-1")
        entry = feature_to_entry(next(links().getFeatures()), "link")
        params = {"site_a_height_m": 30.0, "site_b_height_m": 30.0, "frequency_ghz": 11.245}
        plugin._run_in_background("terrain clearance", lambda: terrestrial.analyze_link_record(
            entry.data, entry.site_a_point, entry.site_b_point, params), plugin._on_terrain_done)
        select("WBBB002-1")
        for _ in range(100):
            spin(0.1)
            if plugin._analysis_task is None:
                break
        check("a terrain result that arrives after the selection moved is not shown", shown_ref() == "WBBB002-1", str(shown_ref()))
    finally:
        requests.get = original


def deselected():
    import requests
    original = requests.get

    class Resp:
        def raise_for_status(self): pass

        def __init__(self, n): self.n = n

        def json(self): return {"elevation": [100.0] * self.n}

    def slow(url, params=None, **k):
        time.sleep(0.6)
        return Resp(len(params["latitude"].split(",")))
    requests.get = slow
    try:
        select("WAAA001-1")
        entry = feature_to_entry(next(links().getFeatures()), "link")
        params = {"site_a_height_m": 30.0, "site_b_height_m": 30.0, "frequency_ghz": 11.246}
        layers_before = len(project.mapLayers())
        plugin._run_in_background("terrain clearance", lambda: terrestrial.analyze_link_record(
            entry.data, entry.site_a_point, entry.site_b_point, params), plugin._on_terrain_done)
        links().removeSelection()
        spin()
        for _ in range(100):
            spin(0.1)
            if plugin._analysis_task is None:
                break
        check("a terrain result that arrives after deselection is not shown", plugin.dock._result is None and not exports_enabled(), str(shown_ref()))
        check("and draws no terrain layer", plugin.terrain_layer is None and len(project.mapLayers()) <= layers_before)
    finally:
        requests.get = original
    select("WAAA001-1")
    result = plugin.dock._result
    links().removeSelection()
    spin()
    plugin._finish_link_weather(result, ("k2",), (0, 0, 0, 0), "nodata", "late weather answer")
    check("weather that arrives after deselection does not refill the panel", plugin.dock._result is None and not exports_enabled())


def weather_edges():
    """The panel's own HTML (every view) and the exports at the band edges, from the bundled library's own objects."""
    from presentation_fixtures import weather_at
    from velorona.core.wording import observation_only
    for db, status, text in ((31.996, "AT RISK", "31.99"), (32.0, "CRITICAL", "32.0"), (22.39, "WATCH", "22.39")):
        plugin._show_result(weather_at(db, observation_only=observation_only))
        view = plugin.dock.view_combo
        for index, label in enumerate(("Summary", "Details", "Evidence")):
            view.setCurrentIndex(index)
            body = plugin.dock.browser.toPlainText()
            if db == 31.996:
                check(f"{db} dB, {label}: never shown as the whole margin", "32.00 dB" not in body and "fade (32.0 dB)" not in body
                      and "100.0% of" not in body)
            if db == 22.39:
                check(f"{db} dB, {label}: never shown as 70 %", "22.4 dB" not in body and "70.0% of" not in body)
        if db == 31.996:
            check("31.996 dB is shown as itself, not cut to 31.99", "31.996 dB" in body)
        csv = export.result_to_csv(plugin.dock._result)
        check(f"{db} dB: CSV states {status} and {text} dB", f"{status} --" in csv and f"{text}" in csv)


def cancelled_weather():
    select("WAAA001-1")
    result = plugin.dock._result
    plugin._link_weather_task = None
    captured = {}
    from qgis.core import QgsTask
    make, add = QgsTask.fromFunction, QgsApplication.taskManager().addTask
    QgsTask.fromFunction = staticmethod(lambda name, work, on_finished: captured.update(done=on_finished))
    manager = QgsApplication.taskManager()
    manager.addTask = lambda task: None
    try:
        plugin._link_weather_wanted = (result, {}, ("k",), (0, 0, 0, 0))
        plugin._start_link_weather()
        captured["done"](None, None)                       # what QgsTask delivers for a cancelled task
    finally:
        QgsTask.fromFunction, manager.addTask = make, add
    check("a cancelled weather request is not left 'still loading'", not result.weather_pending)


def new_project():
    select("WAAA001-1")
    project.clear()
    spin()
    ERRORS.clear()
    check("after New Project no earlier result or export remains", plugin.dock._result is None and not exports_enabled())
    load()
    select("WBBB002-1")
    spin(1.0)                                              # the viewport refresh timer
    check("selection works in the new project", shown_ref() == "WBBB002-1" and not ERRORS, f"{shown_ref()} {ERRORS}")


def reopen():
    load()
    select("WAAA001-1")
    path = os.path.join(tempfile.mkdtemp(), "p.qgz")
    project.write(path)
    project.clear()
    spin()
    ERRORS.clear()
    set_view(-106.0, 40.0, -105.0, 42.0)
    project.read(path)
    spin()
    set_view(-106.0, 40.0, -105.0, 42.0)
    iface.canvas.extentsChanged.emit()
    spin(1.2)
    check("reopened in the same session: the saved pack path is kept", project.readEntry(USA_PACK_SCOPE, USA_PACK_KEY, "")[0] == pack)
    check("reopened in the same session: US links are back", links() is not None and links().featureCount() == 3,
          str(None if links() is None else links().featureCount()))
    select("WBBB002-1")
    check("and can be selected", shown_ref() == "WBBB002-1" and not ERRORS, f"{shown_ref()} {ERRORS}")


def missing_pack():
    project.clear()
    project.writeEntry(USA_PACK_SCOPE, USA_PACK_KEY, pack + "-moved")
    SHOWN.clear()
    set_view(-106.0, 40.0, -105.0, 42.0)
    plugin.load_usa_view()
    spin()
    check("a saved pack that is gone is an error; no other source is used", links() is None and any("does not exist" in m for m in SHOWN), str(SHOWN))


def shared_path():
    project.clear()
    load()
    select("WAAA001-1")
    combo = plugin.dock.path_combo
    items = [combo.itemText(i) for i in range(combo.count())]
    check("both records on the path are listed, not the link that only shares an end",
          not combo.isHidden() and len(items) == 2 and any("WDDD004-1" in t for t in items) and not any("WBBB002" in t for t in items), str(items))
    combo.setCurrentIndex(next(i for i, t in enumerate(items) if "WDDD004-1" in t))
    spin()
    check("choosing one selects exactly that record", shown_ref() == "WDDD004-1"
          and [f["authorization_number"] for f in links().selectedFeatures()] == ["WDDD004-1"])
    check("the export is that record's", "WDDD004-1" in export.result_to_csv(plugin.dock._result))
    select("WBBB002-1")
    check("no list for a link alone on its path", plugin.dock.path_combo.isHidden())


def limitations():
    select("WAAA001-1")
    text = plugin.dock.browser.toPlainText()
    csv = export.result_to_csv(plugin.dock._result)
    for label, body in (("panel", text), ("CSV", csv)):
        check(f"{label}: passed expiry date is shown", "2020-01-01" in body and "has passed" in body, body[:200])
        check(f"{label}: review flags are shown", "outside the usual 0.9 to 100 GHz range" in body)
        check(f"{label}: says it is not operating status", "not a sign of whether the link is operating" in body)
    from xlsx_reader import read_workbook
    book = str(read_workbook(export.result_to_xlsx(plugin.dock._result)))
    check("Excel: expiry and flags are in the workbook", "has passed" in book and "outside the usual" in book)
    view = plugin.dock.view_combo
    for index, label in enumerate(("Summary", "Details", "Evidence")):
        view.setCurrentIndex(index)
        check(f"{label} view shows the review", "has passed" in plugin.dock.browser.toPlainText())
    select("WBBB002-1")
    check("a current, unflagged record shows its expiry date without a warning",
          "Licence expiry date on record: 2031-02-01" in export.result_to_csv(plugin.dock._result))


for title, fn in (("US schema", schema), ("deleted Shared endpoints layer", deleted_layer), ("failed analysis", failed_analysis), ("late terrain result", late_result), ("deselection", deselected), ("weather band edges", weather_edges), ("cancelled weather", cancelled_weather), ("new project", new_project), ("reopened project", reopen), ("saved pack gone", missing_pack), ("records sharing a path", shared_path), ("licence limitations", limitations),):
    scenario(title, fn)

plugin.unload()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
