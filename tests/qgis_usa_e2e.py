"""Velorona QGIS plugin -- USA support, end to end in real QGIS (offscreen). NO network: the pack is a SYNTHETIC temp pack (tests/usa_pack_builder.py), the
elevation edge is faked, and the basemap is stubbed. Everything else is the real plugin: the project entry, layers, the Records table, selection,
the link-record terrain flow, ParamDialog, exports.

Run with the QGIS Python (see tests/run_qgis_tests.sh for the environment) from a checkout whose directory is named ``velorona``:

    $QGISPY tests/qgis_usa_e2e.py
"""
import json
import os
import sys
import tempfile

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
sys.path.insert(0, os.path.join(PLUGIN_DIR, "tests"))

from qgis.core import QgsApplication, QgsMapLayer, QgsProject, QgsRectangle, QgsCoordinateReferenceSystem  # noqa: E402
from qgis.gui import QgsMapCanvas, QgsMessageBar  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication, QMainWindow  # noqa: E402

qgs = QgsApplication([], True)
qgs.initQgis()

RESULTS = []


def wait_for_terrain_task(timeout_s=60):
    """Waits for the plugin's terrain QgsTask and delivers its finished-callback in this (GUI) thread."""
    import time
    from qgis.core import QgsApplication as _A
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        _A.processEvents()
        if getattr(plugin, "_analysis_task", None) is None:
            return
        time.sleep(0.02)
    raise AssertionError("terrain task did not finish")


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail and not ok else ""))
    return ok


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
    def addDockWidget(self, area, dock): self.window.addDockWidget(area, dock)
    def removeDockWidget(self, dock): self.window.removeDockWidget(dock)


from usa_pack_builder import ATTRIBUTION, write_pack  # noqa: E402
from velorona.plugin import USA_PACK_ENV, USA_PACK_KEY, USA_PACK_SCOPE, VeloronaPlugin  # noqa: E402
from velorona.core import export, layers as layer_helpers  # noqa: E402
from velorona.core.engines import terrestrial  # noqa: E402
from velorona.core.inspector import feature_to_entry  # noqa: E402
from velorona.ui.param_dialog import ParamDialog  # noqa: E402

iface = FakeIface()
QgsProject.instance().clear()
plugin = VeloronaPlugin(iface)
plugin._ensure_basemap = lambda: None                      # the basemap is a network vector-tile layer; not under test here
SHOWN = []                                                 # modal QMessageBox warnings/errors are recorded instead of blocking the test
plugin._warn = lambda m: SHOWN.append(m)
plugin._error = lambda m: SHOWN.append(m)
os.environ.pop(USA_PACK_ENV, None)


def set_source(value):
    QgsProject.instance().writeEntry(USA_PACK_SCOPE, USA_PACK_KEY, value)


def messages():
    return list(SHOWN) + [m.text() for m in iface.bar.items()]


def _reset_messages():
    iface.bar.clearWidgets()
    SHOWN.clear()


def find(key):
    return layer_helpers.find_owned_layer(QgsProject.instance(), key)


def set_view(west, south, east, north):
    iface.canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    iface.canvas.setExtent(QgsRectangle(west, south, east, north))


try:
    _root = tempfile.mkdtemp(prefix="velorona-us-pack-")
    pack_dir = write_pack(os.path.join(_root, "us"))
    with open(os.path.join(_root, "us-overview.json"), "w") as _fh:           # SYNTHETIC overview, the sibling of the pack folder (as on the Map's server)
        json.dump({"schema": "velorona.us-overview/1", "cell_degrees": 2, "cells": [[40.5, -105.4, 3, 2], [41.2, -105.1, 400, 700], [10.5, 10.5, 2, 1]]}, _fh)
    # USA data is ON by default (Velorona's online pack): the suite is offline, so the online address is answered by the synthetic pack and its sibling overview.
    from velorona.core.countries import usa as _usa_mod, usa_overview as _ov_mod
    from velorona.core.countries.usa_setup import VELORONA_ONLINE_PACK as _ONLINE
    _real_make, _real_overview = _usa_mod.make_provider, _ov_mod.load_overview

    def _make(source, *a, **k):
        provider = _real_make(pack_dir if source == _ONLINE else source, *a, **k)
        provider.source = source
        return provider
    _usa_mod.make_provider = _make
    _ov_mod.load_overview = lambda source, get=None: _real_overview(pack_dir if source == _ONLINE else source, get)
    plugin.initGui()

    print("\n== USA actions exist, Canada layers untouched ==")
    check("Load USA action registered", plugin.action_load_usa is not None and "USA" in plugin.action_load_usa.text())
    check("Set pack source action registered", plugin.action_set_usa_source is not None)

    print("\n== a bad pack source is a pack error, never a layer or a NO DATA ==")
    set_source(os.path.join(pack_dir, "does-not-exist"))
    plugin._usa_provider = None
    set_view(-106.0, 40.0, -105.0, 42.0)
    plugin.load_usa_view()
    check("no US layer was created from a missing pack", find(layer_helpers.SOURCE_US_LINKS) is None)
    check("the user is told the folder does not exist", any("does not exist" in m for m in messages()), str(messages()))

    print("\n== loading a view ==")
    _reset_messages()
    set_source(pack_dir)
    plugin._usa_provider = None
    plugin.load_usa_view()
    links, sites = find(layer_helpers.SOURCE_US_LINKS), find(layer_helpers.SOURCE_US_SITES)
    check("US link and site layers exist as Velorona-owned layers", links is not None and sites is not None)
    check("tile-edge duplicate removed: 2 links, 3 sites", links.featureCount() == 2 and sites.featureCount() == 3,
          f"{links.featureCount()} links / {sites.featureCount()} sites")
    check("Canada layers were not created or touched", find(layer_helpers.SOURCE_FIXED_LINKS) is None)
    names = [f.name() for f in links.fields()]
    check("link layer carries authorization, frequency, call sign, attribution",
          {"authorization_number", "frequencies_mhz", "call_sign", "attribution"} <= set(names))
    check("layer abstract states the attribution, dates and the nature of the data",
          ATTRIBUTION in links.metadata().abstract() and "2026-09-27" in links.metadata().abstract()
          and "not a field measurement" in links.metadata().abstract(), links.metadata().abstract())
    check("a load message states the source", any("Federal Communications Commission" in m for m in messages()), str(messages()))
    feat = next(f for f in links.getFeatures() if f["authorization_number"] == "WAAA001-1")
    check("link record is in the plugin's record shape", feat["frequencies_mhz"] == "11245, 6078.625" and feat["country"] == "US"
          and feat["attribution"] == ATTRIBUTION)
    check("the Records table can list the US layers", plugin.dock.records is not None
          and layer_helpers.SOURCE_US_LINKS in plugin.dock.records._layers)
    check("after an explicit USA load the Records table shows the USA links (not a Canadian dataset)",
          plugin.dock.records.current_source_key() == layer_helpers.SOURCE_US_LINKS and plugin.dock.records.model.rowCount() == links.featureCount(),
          plugin.dock.records.current_source_key())

    print("\n== reload of another view refreshes in place (no second layer) and clears the endpoint-index cache ==")
    plugin._endpoint_index[links.id()] = {"stale": True}
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin.load_usa_view()
    check("same layer object reused", find(layer_helpers.SOURCE_US_LINKS) is links)
    check("stale shared-endpoint index dropped", links.id() not in plugin._endpoint_index)
    check("one tile -> its 2 links", links.featureCount() == 2)

    print("\n== a view that is too large is refused before any tile is read ==")
    from velorona.core.countries import usa as usa_pack
    plugin._usa_provider = usa_pack.UsaPackProvider(pack_dir, max_links=1)
    before = links.featureCount()
    _reset_messages()
    plugin.load_usa_view()
    check("budget message says to zoom in", any("Zoom in" in m for m in messages()), str(messages()))
    check("existing layer content left as it was", links.featureCount() == before)
    plugin._usa_provider = None

    print("\n== terrain from ONE selected link record: frequency-origin channel ==")
    import requests

    class Resp:
        def __init__(self, body): self.body = body
        def raise_for_status(self): pass
        def json(self): return self.body
    feat = next(f for f in links.getFeatures() if f["authorization_number"] == "WAAA001-1")   # re-read: the reload above replaced all feature ids
    orig_get = requests.get
    requests.get = lambda url, params=None, **k: Resp({"elevation": [100.0] * len(params["latitude"].split(","))})
    try:
        entry = feature_to_entry(feat, "link")
        record_ghz = 11.245
        res = terrestrial.analyze_link_record(entry.data, entry.site_a_point, entry.site_b_point,
                                              {"site_a_height_m": 30.0, "site_b_height_m": 30.0, "frequency_ghz": record_ghz})
        csv_text = export.result_to_csv(res)
        check("QGIS-built link record: frequency Observed with the FCC prefix",
              res.frequency_origin[0] == "Observed" and res.frequency_origin[1].startswith("FCC ULS record -- "), str(res.frequency_origin))
        check("export preamble carries the FCC attribution and the pack dates", ATTRIBUTION in csv_text and "pack built 2026-10-03" in csv_text)
        res2 = terrestrial.analyze_link_record(entry.data, entry.site_a_point, entry.site_b_point,
                                               {"site_a_height_m": 30.0, "site_b_height_m": 30.0, "frequency_ghz": 7.0})
        check("overridden frequency is Assumed", res2.frequency_origin[0] == "Assumed")
        # The plugin flow with a stubbed dialog: one link selected, nothing else.
        import velorona.plugin as plugin_module

        class StubDialog:
            DialogCode = ParamDialog.DialogCode
            captured = None

            def __init__(self, parent, title, spec, defaults, elevation_layers=None, elevation_note=""):
                StubDialog.captured = (title, dict(defaults))
                self._d = defaults

            def exec(self): return ParamDialog.DialogCode.Accepted
            def values(self): return {k: (30.0 if v is None else v) for k, v in self._d.items()}   # the user types missing heights
            def elevation_layer(self): return None
        plugin_module.ParamDialog = StubDialog
        links.selectByIds([feat.id()])
        plugin.run_terrestrial()
        wait_for_terrain_task()          # the analysis runs in a QgsTask worker; its result is shown when the task finishes (GUI thread)
        check("run_terrestrial accepts exactly one selected link", StubDialog.captured is not None, str(messages()))
        check("dialog is pre-filled with the record's highest frequency", abs(StubDialog.captured[1]["frequency_ghz"] - record_ghz) < 1e-12)
        shown = plugin.dock._result
        check("the displayed result is the link-record result, frequency Observed",
              getattr(shown, "frequency_origin", None) and shown.frequency_origin[0] == "Observed")
        links.removeSelection()
        _reset_messages()
        plugin.run_terrestrial()
        wait_for_terrain_task()
        check("nothing selected -> a clear instruction, no analysis", any("Nothing is selected." in m and "I-SELECT-NONE" in m for m in messages()), str(messages()))
    finally:
        requests.get = orig_get

    print("\n== ParamDialog returns an untouched record value exactly ==")
    from velorona.ui import param_dialog as pd_module
    ParamDialogReal = pd_module.ParamDialog
    dlg = ParamDialogReal(iface.mainWindow(), "probe", terrestrial.PARAM_SPEC,
                          {"site_a_height_m": 30.0, "site_b_height_m": 30.0, "frequency_ghz": 6.22689})
    check("untouched frequency comes back as 6.22689 exactly (not a rounded copy)", dlg.values()["frequency_ghz"] == 6.22689, str(dlg.values()))
    dlg._widgets["frequency_ghz"].setValue(7.0)
    check("an edited frequency comes back as the edit", dlg.values()["frequency_ghz"] == 7.0)
    check("the dialog shows 5 decimals of GHz", dlg._widgets["frequency_ghz"].decimals() == 5)
    dlg2 = ParamDialogReal(iface.mainWindow(), "probe", terrestrial.PARAM_SPEC,
                           {"site_a_height_m": 30.0, "site_b_height_m": 30.0, "frequency_ghz": 500.0})
    check("an untouched out-of-range default is still refused, not clamped", [b[0] for b in dlg2.out_of_range()] == ["Frequency"])
    dlg3 = ParamDialogReal(iface.mainWindow(), "probe", terrestrial.PARAM_SPEC, terrestrial.build_link_params({"frequencies_mhz": "11000"})[0])
    check("a link without record heights asks for both: 'height needed', no number pre-filled",
          dlg3._widgets["site_a_height_m"].text() == "height needed" and dlg3.values()["site_a_height_m"] is None and dlg3.values()["site_b_height_m"] is None
          and [b[0] for b in dlg3.out_of_range()] == ["Site A antenna height", "Site B antenna height"], str(dlg3.out_of_range()))
    dlg3._widgets["site_a_height_m"].setValue(25.0)
    check("a typed height is returned; the other is still needed", dlg3.values()["site_a_height_m"] == 25.0 and len(dlg3.out_of_range()) == 1)

    print("\n== the pack source lives in the project, not in the QGIS settings; the environment is the fallback ==")
    check("source is stored as a project entry", QgsProject.instance().readEntry(USA_PACK_SCOPE, USA_PACK_KEY, "")[0] == pack_dir)
    plugin_source = open(os.path.join(PLUGIN_DIR, "plugin.py")).read()
    check("plugin.py never touches QgsSettings", "QgsSettings" not in plugin_source)
    set_source("")
    os.environ[USA_PACK_ENV] = pack_dir
    check("with no project entry the environment variable is used", plugin._configured_usa_source() == pack_dir)
    os.environ.pop(USA_PACK_ENV, None)

    print("\n== guided USA setup: never at startup, Cancel is harmless, every state is honest ==")
    import velorona.plugin as plugin_mod
    from velorona.core.countries.canada import CanadaProvider
    from velorona.core.countries import usa_setup
    from velorona.ui.usa_setup_dialog import UsaSetupDialog as RealDialog
    opened = []

    class SpyDialog(RealDialog):
        script = None                                  # what "the user does": "accept" / "cancel" / "remove"

        def __init__(self, parent, current="", intro=False, **kw):
            opened.append({"current": current, "intro": intro})
            super().__init__(parent, current, intro=intro, **kw)

        def exec(self):
            if SpyDialog.script == "accept":
                self.chosen_source = pack_dir
                return self.DialogCode.Accepted
            if SpyDialog.script == "remove":
                self.remove_requested = True
                return self.DialogCode.Accepted
            if SpyDialog.script == "off":
                self.off_requested = True
                return self.DialogCode.Accepted
            return self.DialogCode.Rejected
    plugin_mod.UsaSetupDialog = SpyDialog
    plugin2 = VeloronaPlugin(iface)
    plugin2._warn = lambda m: SHOWN.append(m)
    plugin2._error = lambda m: SHOWN.append(m)
    set_source("off")                                      # "off" = USA data turned off: an explicit load then asks via the guided setup
    os.environ.pop(USA_PACK_ENV, None)
    plugin2.initGui()
    check("normal plugin start opens NO USA dialog and asks for no path", opened == [])
    check("a Canada engine runs with no USA data configured",
          len(CanadaProvider().load_all().links) == 16956 and plugin2._effective_usa_source() == "")
    _reset_messages()
    before_links = links.featureCount()
    SpyDialog.script = "cancel"
    plugin2.load_usa_view()
    check("Load USA Links with USA data turned off opens the GUIDED dialog (with the explanation), once", len(opened) == 1 and opened[0]["intro"] is True, str(opened))
    check("Cancel: no layers, nothing saved, no error box, a calm note that Canada is unaffected",
          links.featureCount() == before_links and plugin2._configured_usa_source() == "off" and not SHOWN
          and any("Canada works as usual" in m for m in messages()), str(messages()))
    plugin2.set_usa_pack_source()
    check("USA Data Setup (menu) opens without the first-use intro", len(opened) == 2 and opened[1]["intro"] is False)
    SpyDialog.script = "accept"
    check("accepting a checked source saves it in the project", plugin2.set_usa_pack_source() is True and plugin2._configured_usa_source() == pack_dir)
    check("an existing setting is offered back to the dialog (nothing lost)", (plugin2.set_usa_pack_source(), opened[-1]["current"])[1] == pack_dir)
    SpyDialog.script = "remove"
    plugin2.set_usa_pack_source()
    check("'Forget the saved setting' clears it and leaves Canada alone", plugin2._configured_usa_source() == "")
    check("... and the default is Velorona's online USA data (no setup needed)", plugin2._effective_usa_source() == _ONLINE)
    SpyDialog.script = "off"
    plugin2.set_usa_pack_source()
    check("'Turn USA data off' saves the off setting: nothing is loaded automatically any more", plugin2._configured_usa_source() == "off" and plugin2._effective_usa_source() == "")
    SpyDialog.script = "cancel"
    SpyDialog.script = "cancel"
    set_source(pack_dir)
    plugin2.set_usa_pack_source()
    check("Cancel never changes an existing setting", plugin2._configured_usa_source() == pack_dir)

    # the real dialog's own behaviour (no stubs except the native folder picker)
    picks = {"next": pack_dir}
    d = RealDialog(iface.mainWindow(), "", intro=True, pick_folder=lambda start: picks["next"])
    check("fresh dialog: 'Not set up yet', 'Use this data' disabled, Forget hidden, help hidden",
          "Not set up yet" in d.status.text() and not d.btn_use.isEnabled() and not d.btn_remove.isVisibleTo(d) and not d.help.isVisibleTo(d))
    check("the dialog says the data is separate and that Canada works without it", "not included in the plugin" in d.lead.text() and "Canada works without it" in d.lead.text())
    d.btn_folder.click()
    check("choosing a valid pack folder: Ready, the pack's own count, 'Use this data' enabled",
          "Ready" in d.status.text() and "3 US links" in d.status.text() and d.btn_use.isEnabled(), d.status.text())
    picks["next"] = os.path.join(os.path.dirname(pack_dir), "does-not-exist")
    d.btn_folder.click()
    check("choosing a bad folder: a Problem with a next step, and 'Use this data' is disabled again",
          "Problem" in d.status.text() and "Check the folder" in d.status.text() and not d.btn_use.isEnabled(), d.status.text())
    picks["next"] = pack_dir
    d.btn_folder.click()
    picks["next"] = ""
    d.btn_folder.click()
    check("cancelling the native picker leaves the last good state alone", "Ready" in d.status.text() and d.btn_use.isEnabled())
    d.btn_use.click()
    check("'Use this data' hands back exactly the checked source", d.chosen_source == pack_dir)
    d.btn_help.click()
    check("'How do I get the data?' shows the guide", d.help.isVisibleTo(d) and "online USA data" in d.help.toPlainText())
    seen = []
    d2 = RealDialog(iface.mainWindow(), "", check=lambda t: (seen.append(t), usa_setup.SetupCheck(usa_setup.ERROR, message="x", next_step="y"))[1])
    d2.btn_online.click()
    check("'Use Velorona's online USA data' checks Velorona's published address (opt-in, nothing downloaded before)", seen == [usa_setup.VELORONA_ONLINE_PACK])
    d2.address.setText("http://insecure.example/")
    d2.btn_check.click()
    check("typing a web address and pressing Check runs the check on it", seen[-1] == "http://insecure.example/")
    d3 = RealDialog(iface.mainWindow(), pack_dir)
    check("opening with an existing setting re-checks it and shows Ready; 'Forget' is available",
          "Ready" in d3.status.text() and d3.btn_use.isEnabled() and d3.btn_remove.isVisibleTo(d3))
    plugin_mod.UsaSetupDialog = RealDialog
    set_source(pack_dir)

    print("\n== Canada: record antenna heights from the bundled snapshot /1.1 (ISED column 29) ==")
    from velorona.core.countries.canada import CanadaProvider
    loaded_ca = CanadaProvider().load_all()
    check("Canada loads whole: 16,956 links, nearly all with record heights", len(loaded_ca.links) == 16956 and loaded_ca.heights_attached > 16900, str(loaded_ca.heights_attached))
    one = next(x for x in loaded_ca.links if x["site_a_height_m"] is not None and x["site_b_height_m"] is not None)
    check("a Canadian link carries heights and the ISED column-29 source text",
          one["site_a_height_m"] > 0 and "column 29" in one["height_source"] and "licensee-submitted" in one["height_source"] and one["height_source"].startswith("ISED Fixed Service record -- "),
          one["height_source"])
    from velorona.core.engines import terrestrial
    import requests as _rq

    class _R:
        def raise_for_status(self): pass
        def __init__(self, url, params=None, **k): self.n = len(params["latitude"].split(","))
        def json(self): return {"elevation": [100.0] * self.n}
    _orig = _rq.get
    _rq.get = _R
    try:
        params, ghz, note = terrestrial.build_link_params(one)
        res = terrestrial.analyze_link_record(one, (one["site_a"]["latitude"], one["site_a"]["longitude"]),
                                              (one["site_b"]["latitude"], one["site_b"]["longitude"]), params)
    finally:
        _rq.get = _orig
    check("analysis from that record types both heights Observed",
          res.height_origins["a"][0] == "Observed" and res.height_origins["b"][0] == "Observed", str(res.height_origins))
    check("a user-changed height becomes Assumed",
          terrestrial.analyze_link_record(one, (one["site_a"]["latitude"], one["site_a"]["longitude"]), (one["site_b"]["latitude"], one["site_b"]["longitude"]),
                                          {**params, "site_a_height_m": params["site_a_height_m"] + 5}).height_origins["a"][0] == "Assumed")

    print("\n== USA layers follow the map, like Velorona Map (view-driven refresh) ==")
    from velorona.core.colors import layer_color
    from velorona.core.countries import usa as _usa
    from velorona.core.countries.usa_fields import US_SITE_FIELDS
    from velorona.core.sources.terrestrial_public import FIXED_SITE_FIELDS
    from qgis.core import QgsMapRendererParallelJob, QgsMapSettings, QgsPointClusterRenderer
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtGui import QColor
    set_source(pack_dir)
    plugin._usa_provider = None
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin.load_usa_view()
    links, sites = find(layer_helpers.SOURCE_US_LINKS), find(layer_helpers.SOURCE_US_SITES)
    calls = []
    _real_load = _usa.UsaPackProvider.load_bbox
    _usa.UsaPackProvider.load_bbox = lambda self, bbox: (calls.append(bbox), _real_load(self, bbox))[1]
    set_view(-105.9, 40.1, -105.1, 40.8)
    plugin._refresh_usa_view()
    check("a view inside the loaded tiles reads nothing again", not calls, str(calls))
    set_view(10.0, 10.0, 11.0, 11.0)
    plugin._refresh_usa_view()
    check("panning to another tile loads it into the SAME layers", len(calls) == 1 and find(layer_helpers.SOURCE_US_SITES) is sites
          and find(layer_helpers.SOURCE_US_LINKS) is links)
    check("... which now hold that tile's records and no longer the old view's",
          sorted(f["call_signs"] for f in sites.getFeatures()) == ["WCCC003", "WCCC003"] and [f["authorization_number"] for f in links.getFeatures()] != [],
          str([f["call_signs"] for f in sites.getFeatures()]))
    set_view(10.2, 10.2, 10.8, 10.8)
    plugin._refresh_usa_view()
    check("zooming within the loaded tile does not reload", len(calls) == 1)

    print("\n== USA clusters are drawn, and look exactly like Canada's ==")
    check("the USA sites layer uses the clustered renderer", isinstance(sites.renderer(), QgsPointClusterRenderer))
    dark = plugin.map_is_dark()
    recs = [{"id": f"p{i}", "latitude": 10.5 + i * 0.01, "longitude": 10.5 + i * 0.01, "name": "x", "source": "t"} for i in range(6)]
    ca = layer_helpers.build_point_layer("ca-like", recs, FIXED_SITE_FIELDS, layer_color("fixed-sites", dark))
    us = layer_helpers.build_point_layer("us-like", recs, US_SITE_FIELDS, layer_color("fixed-sites", dark))
    for lyr in (ca, us):
        lyr.renderer().setClusterSymbol(layer_helpers.cluster_symbol(layer_color("fixed-sites", dark), dark))

    def draw(layer, box=(8.0, 8.0, 13.0, 13.0)):
        ms = QgsMapSettings()
        ms.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
        ms.setOutputSize(QSize(500, 500))
        ms.setBackgroundColor(QColor("#ffffff"))
        ms.setLayers([layer])
        ms.setExtent(QgsRectangle(*box))
        job = QgsMapRendererParallelJob(ms)
        job.start()
        job.waitForFinished()
        return job.renderedImage()

    img_ca, img_us = draw(ca), draw(us)
    white = QColor("#ffffff").rgb()
    painted = sum(1 for x in range(500) for y in range(500) if img_us.pixel(x, y) != white)
    check("a USA cluster paints pixels at a wide view", painted > 50, str(painted))
    check("the USA cluster image is pixel-identical to Canada's for the same points and appearance", img_us == img_ca)
    real_sites = draw(sites, (8.0, 8.0, 13.0, 13.0))
    check("the real, loaded USA sites layer is drawn as a cluster too", sum(1 for x in range(500) for y in range(500) if real_sites.pixel(x, y) != white) > 50)
    ink_us = layer_helpers.cluster_ink(layer_color("fixed-sites", dark), dark)
    alpha_wide = int(ink_us["fill"].split(",")[3]) if ink_us["fill"].count(",") == 3 else None
    check("the cluster ink is the subtle one (fill alpha well below opaque)", alpha_wide is not None and alpha_wide <= 160, str(ink_us))

    print("\n== a USA record selected on the map opens its details and its Records row ==")
    set_view(10.0, 10.0, 11.0, 11.0)
    first = next(sites.getFeatures())
    iface.setActiveLayer(sites)
    sites.selectByIds([first.id()])
    for _ in range(8):
        QApplication.processEvents()
    check("details open for that US site", plugin.dock._result is not None)
    sel_rows = plugin.dock.records.view.selectionModel().selectedRows()
    check("Records switches to the USA sites dataset and highlights that record",
          plugin.dock.records.current_source_key() == layer_helpers.SOURCE_US_SITES and len(sel_rows) == 1)
    sites.removeSelection()

    print("\n== when the view is too large the USA layers keep what is loaded and say so ==")
    plugin._usa_provider = _usa.UsaPackProvider(pack_dir, max_links=1)
    before = (sites.featureCount(), links.featureCount())
    plugin._usa_loaded_window = None
    set_view(-110.0, 38.0, -100.0, 44.0)
    plugin._refresh_usa_view()
    check("existing records stay", (sites.featureCount(), links.featureCount()) == before)
    check("the Records note says to zoom in", "too large" in plugin._dataset_notes.get(layer_helpers.SOURCE_US_SITES, ""),
          str(plugin._dataset_notes.get(layer_helpers.SOURCE_US_SITES)))
    plugin._usa_provider = None

    print("\n== the refresh never asks, never fetches for a user who did not set USA up ==")
    _usa.UsaPackProvider.load_bbox = _real_load
    calls.clear()
    set_source("off")
    plugin._usa_loaded_window = None
    plugin._usa_provider = None
    _usa.UsaPackProvider.load_bbox = lambda self, bbox: (calls.append(bbox), _real_load(self, bbox))[1]
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin._refresh_usa_view()
    check("USA data turned off: nothing is read and no dialog opens", not calls)
    set_source(pack_dir)
    plugin._usa_loaded_window = None
    root_node = QgsProject.instance().layerTreeRoot()
    for lyr in (sites, links):
        root_node.findLayer(lyr.id()).setItemVisibilityChecked(False)
    plugin._refresh_usa_view()
    check("both USA layers switched off: nothing is read", not calls)
    for lyr in (sites, links):
        root_node.findLayer(lyr.id()).setItemVisibilityChecked(True)
    plugin._refresh_usa_view()
    check("switched back on: the view is loaded", len(calls) == 1)
    _usa.UsaPackProvider.load_bbox = _real_load

    print("\n== unload leaves nothing behind ==")
    plugin.unload()
    check("unload completes", True)

    print("\n== opt-in by the USA setting: the first US view creates the USA layers, with no button ==")
    QgsProject.instance().clear()
    plugin3 = VeloronaPlugin(iface)
    plugin3._ensure_basemap = lambda: None
    plugin3._warn = lambda m: SHOWN.append(m)
    plugin3._error = lambda m: SHOWN.append(m)
    plugin3.initGui()
    reads = []
    _orig = _usa.UsaPackProvider.load_bbox
    _usa.UsaPackProvider.load_bbox = lambda self, bbox: (reads.append(bbox), _orig(self, bbox))[1]
    _reset_messages()
    set_source("")
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    check("an unrelated QGIS project (no Velorona layers yet): nothing is read, even with the default source", not reads and find(layer_helpers.SOURCE_US_SITES) is None)
    plugin3.action_load_public.trigger()                       # the project becomes a Velorona project the normal way
    for _ in range(20):
        QApplication.processEvents()
    plugin3._usa_loaded_window = None
    reads.clear()
    _reset_messages()
    set_source("off")
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    check("USA data turned off: nothing read, nothing created", not reads and find(layer_helpers.SOURCE_US_SITES) is None)
    set_source("")                                           # no setting at all = the default: Velorona's online USA data, no setup needed
    plugin3._usa_provider = None
    set_view(-80.0, 43.0, -79.0, 44.0)
    plugin3._refresh_usa_view()
    check("DEFAULT (no setting): a Canadian view consults the pack, creates nothing and shows no message", len(reads) == 1
          and find(layer_helpers.SOURCE_US_SITES) is None and not messages(), str(messages()))
    plugin3._usa_loaded_window = None
    reads.clear()
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    check("DEFAULT (no setting): the first US view creates the USA layers by itself, no setup, no button",
          find(layer_helpers.SOURCE_US_SITES) is not None and find(layer_helpers.SOURCE_US_LINKS).featureCount() == 2)
    check("... with ONE calm notice that Velorona's online USA data is used and how to change or turn it off",
          sum("online USA data" in m for m in messages()) == 1 and any("Explore: USA Data Setup" in m for m in messages()), str(messages()))
    plugin3._usa_loaded_window = None
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    check("... and the notice is not repeated on the next load", sum("online USA data" in m for m in messages()) == 1)
    if plugin3._viewport_timer is not None:
        plugin3._viewport_timer.stop()                         # a pending (debounced) map-movement refresh must not recreate the layers mid-test
    for _k in (layer_helpers.SOURCE_US_SITES, layer_helpers.SOURCE_US_LINKS, layer_helpers.SOURCE_US_OVERVIEW):
        _lyr = find(_k)
        if _lyr is not None:
            QgsProject.instance().removeMapLayer(_lyr.id())
    plugin3._usa_loaded_window = None
    plugin3._usa_provider = None
    plugin3._usa_overview_source = None
    _reset_messages()
    reads.clear()
    set_source(pack_dir)
    plugin3._usa_provider = None
    set_view(-80.0, 43.0, -79.0, 44.0)
    plugin3._refresh_usa_view()
    check("a Canadian view with USA set up: the pack is consulted, nothing is created, no message", len(reads) == 1
          and find(layer_helpers.SOURCE_US_SITES) is None and not messages(), f"{len(reads)} {find(layer_helpers.SOURCE_US_SITES)} {messages()}")
    plugin3._refresh_usa_view()
    check("... and the empty answer is remembered (no second read for the same view)", len(reads) == 1)
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    sites3, links3 = find(layer_helpers.SOURCE_US_SITES), find(layer_helpers.SOURCE_US_LINKS)
    check("panning to a US view creates the USA layers by itself", sites3 is not None and links3 is not None and links3.featureCount() == 2)
    check("... as clustered sites like Canada's", isinstance(sites3.renderer(), QgsPointClusterRenderer))
    check("... and the Records picker lists the USA datasets without switching away from the user's dataset",
          plugin3.dock.records.dataset_combo.findData(layer_helpers.SOURCE_US_LINKS) >= 0)
    set_view(10.0, 10.0, 11.0, 11.0)
    plugin3._refresh_usa_view()
    check("panning on to another tile follows the map", sorted(f["call_signs"] for f in sites3.getFeatures()) == ["WCCC003", "WCCC003"])
    plugin3._usa_loaded_window = None
    set_source(os.path.join(pack_dir, "does-not-exist"))
    plugin3._usa_provider = None
    n = len(reads)
    _reset_messages()
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    plugin3._refresh_usa_view()
    check("a broken pack is a quiet note, not a pop-up, and is not retried on every pan", not [m for m in messages() if "does not exist" in m]
          and "United States microwave data unavailable" in plugin3._dataset_notes.get(layer_helpers.SOURCE_US_SITES, "") and plugin3._usa_retry_after > 0)

    print("\n== a view too large for detailed records shows the US OVERVIEW (counts, not records), like Velorona Map ==")
    set_source(pack_dir)
    plugin3._usa_provider = _usa.UsaPackProvider(pack_dir, max_links=1)
    plugin3._usa_loaded_window = None
    plugin3._usa_retry_after = 0.0
    plugin3._usa_overview_source = None
    set_view(-110.0, 38.0, -100.0, 44.0)
    plugin3._refresh_usa_view()
    overview = find(layer_helpers.SOURCE_US_OVERVIEW)
    check("an overview layer exists and holds a few count bubbles", overview is not None and overview.featureCount() >= 1, str(overview and overview.featureCount()))
    labels = sorted(f["label"] for f in overview.getFeatures())
    check("the bubbles carry the pack's own counts (compact: 400 sites in one 2-degree cell -> '403' with its neighbour or '400')",
          any(l in ("400", "403") for l in labels), str(labels))
    check("the overview is NOT identifiable and NOT a record dataset (presence, not records)",
          not (overview.flags() & QgsMapLayer.LayerFlag.Identifiable) and overview.id() not in plugin3._wired_layers
          and plugin3.dock.records.dataset_combo.findData(layer_helpers.SOURCE_US_OVERVIEW) < 0)
    check("it is drawn as the same subtle bubble (cluster ink, quiet alpha)", overview.renderer().symbol().symbolLayerCount() == 2)
    check("the Records note says the circles are counts, not records", "counts, not records" in plugin3._dataset_notes.get(layer_helpers.SOURCE_US_SITES, ""),
          str(plugin3._dataset_notes.get(layer_helpers.SOURCE_US_SITES)))
    plugin3._usa_provider = None
    plugin3._usa_loaded_window = None
    set_view(-106.0, 40.0, -105.0, 40.9)
    plugin3._refresh_usa_view()
    check("zooming in to a drawable view replaces the overview with the detailed records", overview.featureCount() == 0
          and find(layer_helpers.SOURCE_US_LINKS).featureCount() == 2)
    _usa.UsaPackProvider.load_bbox = _orig

    print("\n== a server that wants a sign-in is loud and honest (map.velorona.ai answers 401 not_signed_in) ==")
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Refuse(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":"not_signed_in"}')

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 8830), _Refuse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    set_source("http://127.0.0.1:8830/data/us/")
    plugin3._usa_provider, plugin3._usa_loaded_window, plugin3._usa_retry_after = None, None, 0.0
    _reset_messages()
    set_view(-100.0, 35.0, -99.0, 35.9)
    plugin3._refresh_usa_view()
    told = [m for m in messages() if "requires a sign-in" in m]
    check("moving the map shows one warning that says why and what to do", len(told) == 1 and "local US pack" in told[0] and "401" in told[0], str(messages()))
    _reset_messages()
    plugin3._usa_retry_after = 0.0
    plugin3._refresh_usa_view()
    check("it is not repeated on every pan", not [m for m in messages() if "requires a sign-in" in m], str(messages()))
    shown = []
    plugin3._error = shown.append
    plugin3.load_usa_view()
    check("an explicit load always says it", len(shown) == 1 and "requires a sign-in" in shown[0], str(shown))
    server.shutdown()
    server.server_close()
    plugin3.unload()
finally:
    pass

failed = [r for r in RESULTS if not r[1]]
print(f"\n===== {len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed =====")
for name, _, detail in failed:
    print("FAILED:", name, detail)
sys.exit(1 if failed else 0)
