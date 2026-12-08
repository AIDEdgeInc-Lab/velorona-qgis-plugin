"""Release acceptance in the REAL QGIS application (not a bare QgsApplication): run with
    QGIS --profiles-path <fresh dir> --profile <name> --code tests/qgis_app_acceptance.py
and these environment variables:
    VELORONA_ACCEPT_MODE   install | seed (alias seed112) | upgrade | restart
    VELORONA_ACCEPT_ZIP    the plugin ZIP to install (install, seed, upgrade)
    VELORONA_ACCEPT_EXPECT the version that must end up installed (default: the version in VELORONA_ACCEPT_ZIP's metadata.txt; needed for restart)
    VELORONA_ACCEPT_OUT    folder for report-<mode>.json and the exported files
Run it through tools/acceptance_qgis.sh, which prepares the fresh profile and hides QGIS's Python user site (PYTHONNOUSERSITE=1) so that
"none of the aei libraries or skyfield installed" is true and is checked, not assumed.

install  (2.0.0 test b)  the libraries are NOT importable before; QGIS's own Plugin Manager code (pyplugin_installer installFromZipFile, the
                          "Install from ZIP" path) installs and starts the plugin; no dependency warning; no Python socket connection while the
                          plugin is imported and started; library sources logged as vendored; path clearance, weather exposure and satellite
                          geometry run on one sample link; CSV and XLSX exports are written and re-read.
seed     (test d step 1)  installs the given OLDER ZIP (1.x, 2.0.0, ...) the same way, runs one weather analysis through the plugin so local history has rows.
upgrade  (test d step 2)  same profile, QGIS restarted: installs the 2.0.0 ZIP over the running 1.x; plugin still enabled, history kept.
restart  (test d step 3)  same profile, QGIS restarted again: 2.0.0 loads at start-up with vendored libraries and reads the same history.
Network: the analyses call the live public services (Open-Meteo, ECCC, CelesTrak) exactly as a user's would; an outage is reported, not hidden.
"""
import importlib.util
import json
import os
import socket
import sys
import time
import traceback
import zipfile

from qgis.core import Qgis, QgsApplication, QgsProject, QgsSettings
from qgis.utils import iface
import qgis.utils

MODE = {"seed112": "seed"}.get(os.environ["VELORONA_ACCEPT_MODE"], os.environ["VELORONA_ACCEPT_MODE"])
OUT = os.environ["VELORONA_ACCEPT_OUT"]
ZIP = os.environ.get("VELORONA_ACCEPT_ZIP", "")
NO_PANDAS = hasattr(sys, "_velorona_pandas_attempts")     # 2.0.3: tests/fixtures/no_pandas/sitecustomize.py is active (pandas blocked)
LIBS = ["aei_link_clearance", "aei_mw_exposure", "aei_geo_features", "aei_history_contract", "skyfield", "sgp4", "jplephem"]
os.makedirs(OUT, exist_ok=True)


def _zip_version(path):
    try:
        with zipfile.ZipFile(path) as z:
            for line in z.read("velorona/metadata.txt").decode("utf-8").splitlines():
                if line.startswith("version="):
                    return line.split("=", 1)[1].strip()
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


EXPECT = os.environ.get("VELORONA_ACCEPT_EXPECT") or (_zip_version(ZIP) if ZIP else None)
import faulthandler  # noqa: E402
import time as _t  # noqa: E402,F401
_TRACE = open(os.path.join(OUT, f"trace-{MODE}.txt"), "w", buffering=1)
faulthandler.dump_traceback_later(int(os.environ.get("VELORONA_ACCEPT_DUMP_AFTER", "240")), repeat=False, file=_TRACE)


def trace(text):
    _TRACE.write(f"{time.strftime('%H:%M:%S')} {text}\n")
REPORT = {"mode": MODE, "zip": os.path.basename(ZIP), "checks": [], "log": [], "connections_during_load": [], "info": {}}


def check(name, ok, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})


def pump(seconds, until=None):
    end = time.time() + seconds
    while time.time() < end:
        QgsApplication.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.05)
    return until() if until is not None else True


def on_log(message, tag, level):
    if tag == "Velorona":
        REPORT["log"].append({"level": int(level.value) if hasattr(level, "value") else int(level), "text": message[:400]})


QgsApplication.messageLog().messageReceived[str, str, Qgis.MessageLevel].connect(on_log)

_real_connect = socket.socket.connect
_watching = {"on": False}


def _guarded_connect(self, address):
    if _watching["on"]:
        stack = [f"{f.f_code.co_filename.rsplit('/', 2)[-1]}:{f.f_lineno}" for f in _frames()]
        REPORT["connections_during_load"].append({"address": str(address), "stack": stack[:8]})
    return _real_connect(self, address)


def _frames():
    f = sys._getframe(2)
    while f is not None:
        yield f
        f = f.f_back


socket.socket.connect = _guarded_connect


def log_panel_text(tab="Velorona"):
    """The text of one tab of QGIS's Log Messages panel (View > Panels > Log Messages), i.e. what the user sees."""
    from qgis.PyQt.QtWidgets import QPlainTextEdit, QTabWidget, QWidget
    for w in [iface.mainWindow()]:                      # QgsMessageLogViewer is not exposed to Python (it appears as a QDialog): scan every tab widget
        if True:
            for tabs in w.findChildren(QTabWidget):
                for i in range(tabs.count()):
                    if tabs.tabText(i).replace("&", "") == tab:
                        page = tabs.widget(i)
                        edit = page if isinstance(page, QPlainTextEdit) else page.findChild(QPlainTextEdit)
                        if edit is not None:
                            return edit.toPlainText()
                        if hasattr(page, "toPlainText"):
                            return page.toPlainText()
                        for child in [page] + page.findChildren(QWidget):
                            if hasattr(child, "text") and callable(child.text) and type(child).__name__ in ("QgsCodeEditor", "QsciScintilla", "QgsCodeEditorPython"):
                                return child.text()
                REPORT["info"].setdefault("log_panel_tabs", []).append(
                    [(tabs.tabText(i), type(tabs.widget(i)).__name__, [type(c).__name__ for c in tabs.widget(i).findChildren(QWidget)][:6]) for i in range(tabs.count())])
    return ""


def message_bar_texts():
    texts = []
    for item in iface.messageBar().items():
        texts.append(f"{item.title()}: {item.text()}")
    return texts


def install(zip_path):
    import pyplugin_installer
    _watching["on"] = True
    try:
        ok = pyplugin_installer.instance().installFromZipFile(zip_path)
    finally:
        _watching["on"] = False
    return ok


def plugin_dir():
    return os.path.join(QgsApplication.qgisSettingsDirPath(), "python", "plugins", "velorona")


def installed_version():
    try:
        for line in open(os.path.join(plugin_dir(), "metadata.txt"), encoding="utf-8"):
            if line.startswith("version="):
                return line.split("=", 1)[1].strip()
    except OSError:
        return None


def history_snapshot():
    path = os.path.join(QgsApplication.qgisSettingsDirPath(), "velorona", "history.sqlite")
    info = {"path_exists": os.path.exists(path)}
    if info["path_exists"]:
        import sqlite3
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
        info["tables"] = {t: con.execute(f"select count(*) from \"{t}\"").fetchone()[0] for t in tables}   # nosec B608 - table names from sqlite_master
        info["size"] = os.path.getsize(path)
        con.close()
    return info


def sample_link(plugin):
    """Two Fixed Service sites from the bundled Canadian snapshot (Load Public Data), as a user would select them."""
    plugin.action_load_public.trigger()
    pump(5)
    sites = next((l for l in QgsProject.instance().mapLayers().values() if "Fixed Service sites" in l.name()), None)
    pool = list(sites.getFeatures())[:3000]
    a = pool[0].geometry().asPoint()
    b = min(pool[1:], key=lambda f: a.sqrDist(f.geometry().asPoint()) or float("inf"))   # its nearest neighbour: a plausible hop
    return sites, [pool[0], b]


def run_weather(plugin, sites, feats):
    from velorona.core.engines import microwave_exposure
    entries = [(sites, feats[0]), (sites, feats[1])]
    result = microwave_exposure.analyze(entries, microwave_exposure.build_params(entries))
    plugin._show_result(result)                      # the plugin's own display path: captures local history, renders the dock
    return result


def run_all_analyses(plugin):
    from velorona.core import export
    from velorona.core.engines import satellite_earth_space, terrestrial
    sites, feats = sample_link(plugin)
    check("sample link: two Fixed Service sites from the bundled snapshot", len(feats) == 2, [f.attribute(0) for f in feats])
    entries = [(sites, feats[0]), (sites, feats[1])]
    results = {}
    for name, fn in (("path clearance", lambda: terrestrial.analyze(entries, {**terrestrial.build_params(entries), "site_a_height_m": 30.0, "site_b_height_m": 30.0})),
                     ("weather exposure", lambda: run_weather(plugin, sites, feats))):
        try:
            res = fn()
            results[name] = res
            check(f"{name} runs", res is not None, type(res).__name__)
            if name == "path clearance":
                plugin._show_result(res)
        except Exception as exc:
            check(f"{name} runs", False, f"{type(exc).__name__}: {exc} | {traceback.format_exc()[-400:]}")
    # Satellite geometry: a ground station from the bundled SatNOGS snapshot + a satellite from the live CelesTrak load (Load Public Data starts it).
    sat_layer = lambda: next((l for l in QgsProject.instance().mapLayers().values() if l.name().lower().startswith("satellites") and l.featureCount() > 0), None)  # noqa: E731
    pump(int(os.environ.get("VELORONA_ACCEPT_SAT_WAIT", "90")), until=lambda: sat_layer() is not None)
    stations = next((l for l in QgsProject.instance().mapLayers().values() if "satnogs" in l.name().lower() and l.featureCount() > 0), None)
    sats = sat_layer()
    REPORT["info"]["satellite_layer_counts"] = {l.name(): l.featureCount() for l in QgsProject.instance().mapLayers().values()
                                                if "satellite" in l.name().lower() or "satnogs" in l.name().lower()}
    REPORT["info"]["layers"] = sorted(l.name() for l in QgsProject.instance().mapLayers().values())
    if sats is None and stations is not None:
        # Live CelesTrak gave nothing (outage or rate limit). Use the stored ISS element set tests/qgis_e2e.py uses, so the bundled skyfield/sgp4
        # still compute the geometry inside QGIS; the report says the live feed was not used.
        from qgis.core import QgsFeature, QgsField, QgsGeometry, QgsPointXY, QgsVectorLayer
        from qgis.PyQt.QtCore import QMetaType
        REPORT["info"]["satellite_source"] = "stored ISS TLE (live CelesTrak returned no satellites)"
        sats = QgsVectorLayer("Point?crs=EPSG:4326", "Satellites (stored TLE)", "memory")
        sats.dataProvider().addAttributes([QgsField(n, QMetaType.Type.QString) for n in ("id", "name", "tle_line1", "tle_line2", "omm_json", "tle_epoch")])
        sats.updateFields()
        f = QgsFeature(sats.fields())
        f.setAttributes(["sat-25544", "ISS (ZARYA)", "1 25544U 98067A   26261.50000000  .00016717  00000-0  10270-3 0  9000",
                         "2 25544  51.6400 208.9163 0006317  69.9862 290.1974 15.49181247 10000", None, "2026-09-18T12:00:00Z"])
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0, 0)))
        sats.dataProvider().addFeatures([f])
    elif sats is not None:
        REPORT["info"]["satellite_source"] = "live CelesTrak"
    if stations is None or sats is None:
        check("satellite geometry runs", False, f"ground stations layer: {stations is not None}; satellite layer: {sats is not None}")
    else:
        try:
            st = next(stations.getFeatures())
            sat = next(f for f in sats.getFeatures() if f["tle_line1"] or f["omm_json"])
            res = satellite_earth_space.analyze((stations, st), (sats, sat))
            results["satellite geometry"] = res
            check("satellite geometry runs", res is not None,
                  f"[{REPORT['info']['satellite_source']}] {res.station_name} -> {res.satellite_name}: el {res.elevation_deg:.2f} az {res.azimuth_deg:.2f} range {res.slant_range_km:.0f} km")
        except Exception as exc:
            check("satellite geometry runs", False, f"{type(exc).__name__}: {exc}")
    for name, res in results.items():
        slug = name.replace(" ", "_")
        if name == "satellite geometry":
            # By design (same as Velorona Map): a satellite result is a geometry snapshot at one instant and is not exported.
            try:
                export.result_to_csv(res)
                check("satellite geometry: export refused by design", False, "an export was produced")
            except Exception as exc:
                check("satellite geometry: export refused by design", type(exc).__name__ == "NotExportable", f"{type(exc).__name__}: {str(exc)[:120]}")
            continue
        try:
            csv_text = export.result_to_csv(res)
            path = os.path.join(OUT, f"{MODE}-{slug}.csv")
            open(path, "w", encoding="utf-8").write(csv_text)
            check(f"CSV export: {name}", len(open(path, encoding="utf-8").read().splitlines()) > 3, f"{len(csv_text.splitlines())} lines")
        except Exception as exc:
            check(f"CSV export: {name}", False, f"{type(exc).__name__}: {exc}")
        try:
            data = export.result_to_xlsx(res)
            path = os.path.join(OUT, f"{MODE}-{slug}.xlsx")
            open(path, "wb").write(data)
            with zipfile.ZipFile(path) as z:
                sheets = [n for n in z.namelist() if n.startswith("xl/worksheets/sheet")]
                ok = z.testzip() is None and "xl/workbook.xml" in z.namelist() and sheets
            check(f"XLSX export: {name}", ok, f"{len(data)} bytes, {len(sheets)} sheets")
        except Exception as exc:
            check(f"XLSX export: {name}", False, f"{type(exc).__name__}: {exc}")
    return results


def library_state():
    state = {}
    for m in LIBS:
        mod = sys.modules.get(m)
        spec = importlib.util.find_spec(m) if mod is None else mod.__spec__
        state[m] = (mod.__file__ if mod is not None else (spec.origin if spec else None))
    return state


def main():
    import site
    trace("main start")
    REPORT["info"]["python"] = sys.version.split()[0]
    REPORT["info"]["qgis"] = Qgis.version()
    REPORT["info"]["user_site_enabled"] = bool(site.ENABLE_USER_SITE)
    REPORT["info"]["profile"] = QgsApplication.qgisSettingsDirPath()
    REPORT["info"]["libraries_before"] = library_state()
    REPORT["info"]["installed_version_before"] = installed_version()
    REPORT["info"]["history_before"] = history_snapshot()
    REPORT["info"]["plugin_enabled_setting_before"] = QgsSettings().value("/PythonPlugins/velorona", None)
    REPORT["info"]["loaded_before"] = type(qgis.utils.plugins.get("velorona")).__name__ if "velorona" in qgis.utils.plugins else None

    if MODE == "install":
        check("precondition: QGIS's Python user site is hidden", not site.ENABLE_USER_SITE)
        missing = [m for m, origin in REPORT["info"]["libraries_before"].items() if origin is None]
        check("precondition: none of the aei libraries, skyfield, sgp4, jplephem importable before install", len(missing) == len(LIBS),
              REPORT["info"]["libraries_before"])
        check("precondition: no velorona plugin in the fresh profile", REPORT["info"]["installed_version_before"] is None)
        if NO_PANDAS:
            try:
                import pandas  # noqa: F401
                absent = False
            except ModuleNotFoundError:
                absent = True
            check("precondition: pandas is NOT importable in QGIS's Python (blocked, as on Linux)", absent)
    trace("before install")
    if MODE in ("install", "seed", "upgrade"):
        n_log = len(REPORT["log"])
        ok = install(ZIP)
        pump(3)
        check("Install from ZIP (pyplugin_installer.installFromZipFile) succeeds", ok)
        REPORT["info"]["log_during_install"] = REPORT["log"][n_log:]
    trace("after install")
    plugin = qgis.utils.plugins.get("velorona")
    REPORT["info"]["installed_version"] = installed_version()
    REPORT["info"]["plugin_class"] = type(plugin).__name__ if plugin is not None else None
    check("plugin is loaded and started", plugin is not None and "velorona" in qgis.utils.active_plugins, REPORT["info"]["plugin_class"])
    texts = message_bar_texts()
    REPORT["info"]["message_bar"] = texts
    dep_words = ("could not start", "missing", "Python Console", "pip", "needs aei", "is installed but Velorona needs")
    check("no dependency warning in the message bar", not any(w in t for t in texts for w in dep_words), texts)
    check("no dependency message in the Velorona log", not any(e["level"] >= 1 and any(w in e["text"] for w in dep_words) for e in REPORT["log"]),
          [e for e in REPORT["log"] if e["level"] >= 1])
    REPORT["info"]["libraries_after"] = library_state()
    from qgis.PyQt.QtWidgets import QWidget as _W
    REPORT["info"]["log_widgets"] = sorted({type(w).__name__ for w in iface.mainWindow().findChildren(_W) if "log" in type(w).__name__.lower() or "Message" in type(w).__name__})
    panel = log_panel_text()
    REPORT["info"]["velorona_log_panel"] = panel[-6000:]
    REPORT["info"]["library_log_lines"] = [ln[ln.index("Library "):] for ln in panel.splitlines() if "Library " in ln]

    if MODE in ("install", "upgrade", "restart"):
        check(f"installed version is {EXPECT}", EXPECT is not None and REPORT["info"]["installed_version"] == EXPECT, REPORT["info"]["installed_version"])
    if MODE == "install":
        check("real plugin class (not the missing-dependency stub)", REPORT["info"]["plugin_class"] == "VeloronaPlugin")
        check("no Python socket connection while the plugin was imported and started", not REPORT["connections_during_load"],
              REPORT["connections_during_load"][:3])
        vend = os.path.join(plugin_dir(), "_vendor")
        lines = REPORT["info"]["library_log_lines"]
        check("log names each bundled library as vendored", all(any(l.startswith(f"Library {d} ") and ": vendored (" in l for l in lines)
              for d in ("aei-link-clearance", "aei-microwave-link-exposure", "aei-geo-features", "aei-history-contract", "skyfield", "sgp4", "jplephem")), lines)
        check("every aei library and skyfield in use comes from the installed _vendor/",
              all(origin and os.path.realpath(origin).startswith(os.path.realpath(vend)) for m, origin in REPORT["info"]["libraries_after"].items()
                  if m in ("aei_link_clearance", "aei_mw_exposure", "aei_geo_features", "skyfield", "sgp4", "jplephem")), REPORT["info"]["libraries_after"])
        trace("before analyses")
        run_all_analyses(plugin)
        if NO_PANDAS:
            plugin_root = os.path.realpath(plugin_dir())
            attempts = list(getattr(sys, "_velorona_pandas_attempts", []))
            REPORT["info"]["pandas_import_attempts"] = attempts
            ours = [a for a in attempts if os.path.realpath(a.rsplit(":", 1)[0]).startswith(plugin_root)]
            check("no pandas import attempted by Velorona or its bundled libraries (load, analyses, exports)", not ours, ours[:5] or attempts[:5])
            check("pandas never loaded in this QGIS session", not any(m == "pandas" or m.startswith("pandas.") for m in sys.modules))
    elif MODE == "seed":
        sites, feats = sample_link(plugin)
        try:
            run_weather(plugin, sites, feats)
            check(f"{REPORT['info']['installed_version']} weather analysis ran (history seeded)", True)
        except Exception as exc:
            check(f"{REPORT['info']['installed_version']} weather analysis ran (history seeded)", False, f"{type(exc).__name__}: {exc}")
        pump(2)
    elif MODE in ("upgrade", "restart"):
        check("plugin still enabled in QGIS settings", QgsSettings().value("/PythonPlugins/velorona", False, bool))
        check("real plugin class (not the missing-dependency stub)", REPORT["info"]["plugin_class"] == "VeloronaPlugin")
        try:
            store = plugin._history_store()
            records = store.records()
            REPORT["info"]["history_records_seen_by_2_0"] = len(records)
            REPORT["info"]["history_labels_seen_by_2_0"] = len(store.labels())
            check("local history from the older version is readable by the new one", len(records) > 0, f"{len(records)} records, {len(store.labels())} labels")
        except Exception as exc:
            check("local history from the older version is readable by the new one", False, f"{type(exc).__name__}: {exc}")
    REPORT["info"]["history_after"] = history_snapshot()
    if MODE in ("upgrade", "restart"):
        before, after = REPORT["info"]["history_before"], REPORT["info"]["history_after"]
        check("history file kept through the upgrade (same tables, no rows lost)",
              before.get("path_exists") and after.get("path_exists") and all(after["tables"].get(t, -1) >= n for t, n in before["tables"].items()),
              f"before {before.get('tables')} after {after.get('tables')}")


try:
    main()
except Exception:
    check("acceptance script completed", False, traceback.format_exc()[-1500:])
REPORT["passed"] = sum(c["ok"] for c in REPORT["checks"])
REPORT["total"] = len(REPORT["checks"])
with open(os.path.join(OUT, f"report-{MODE}.json"), "w", encoding="utf-8") as f:
    json.dump(REPORT, f, indent=1, default=str)
sys.stdout.flush()
os._exit(0)
