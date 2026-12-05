"""Makes the Python packages bundled in <plugin>/_vendor/ importable, and reports where each library actually came from.

Pure stdlib, no network, no QGIS import at module level. Called once from classFactory() before the plugin imports aei_* or skyfield:

  * _vendor/            is PREPENDED to sys.path, so the locked versions (tools/vendor.lock) win over any copy installed in QGIS's Python;
  * _vendor/_fallback/  is APPENDED, so it is used only when QGIS's Python has no copy of its own (certifi: QGIS's CA bundle is never
                        replaced for other plugins).

numpy is not bundled (it contains compiled code); it comes from QGIS. pandas is not needed (2.0.3) and is not looked up. A library that was already imported before Velorona
loaded (for example by an older Velorona in the same QGIS session) stays the one in use until QGIS restarts; source_report() says so.
"""
from __future__ import annotations

import json
import os
import sys
from importlib import metadata as _metadata
from importlib.util import find_spec

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "_vendor")
FALLBACK = os.path.join(VENDOR, "_fallback")
QGIS_PROVIDED = ("numpy",)                   # import names; reported for diagnosis, never bundled. pandas is not needed and never looked up (2.0.3)


def activate(vendor: str = VENDOR) -> bool:
    """Puts the bundled folders on sys.path exactly once. Returns False when the plugin has no _vendor folder (a development checkout)."""
    if not os.path.isdir(vendor):
        return False
    fallback = os.path.join(vendor, "_fallback")
    if vendor not in sys.path:
        sys.path.insert(0, vendor)
    if os.path.isdir(fallback) and fallback not in sys.path:
        sys.path.append(fallback)
    return True


def manifest(vendor: str = VENDOR) -> dict:
    try:
        with open(os.path.join(vendor, "VENDOR_MANIFEST.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _origin_dir(import_name: str):
    try:
        spec = find_spec(import_name)            # sys.modules first: reports the copy really in use if it is already imported
    except (ImportError, ValueError):
        return None
    if spec is None:
        return None
    if spec.submodule_search_locations:
        return os.path.realpath(list(spec.submodule_search_locations)[0])
    return os.path.realpath(spec.origin) if spec.origin else None


def _system_version(dist: str, import_name: str, location: str) -> str:
    parent = os.path.dirname(location)
    try:
        for d in _metadata.distributions(path=[parent]):
            name = (d.metadata["Name"] or "").lower().replace("_", "-")
            if name == dist.lower().replace("_", "-"):
                return d.version
    except Exception as exc:  # noqa: BLE001 - a broken foreign install must never stop the plugin; "unknown" is reported instead
        log_info(f"Library {dist}: version not readable from its install folder ({type(exc).__name__}: {exc}); using the module's own __version__")
    module = sys.modules.get(import_name)
    return str(getattr(module, "__version__", "unknown"))


def source_report(vendor: str = VENDOR) -> list[dict]:
    """One row per bundled library and per QGIS-provided package: {dist, import_name, source, version, path}.
    source is "vendored", "qgis" (QGIS's own copy: numpy, and a fallback package such as certifi), "system" (another copy of a
    front package wins: should not happen on a clean install; restart QGIS), or "missing"."""
    root = os.path.realpath(vendor) + os.sep
    rows = []
    for dist, info in sorted(manifest(vendor).items()):
        for import_name in info.get("import_names", []):
            location = _origin_dir(import_name)
            if location is None:
                rows.append(dict(dist=dist, import_name=import_name, source="missing", version="", path=""))
            elif (location + os.sep).startswith(root):
                rows.append(dict(dist=dist, import_name=import_name, source="vendored", version=info.get("version", ""), path=location))
            else:                                # a fallback package found in QGIS's Python is the intended outcome, not a shadowing problem
                rows.append(dict(dist=dist, import_name=import_name, source="qgis" if info.get("placement") == "fallback" else "system",
                                 version=_system_version(dist, import_name, location), path=location))
    for import_name in QGIS_PROVIDED:
        location = _origin_dir(import_name)
        rows.append(dict(dist=import_name, import_name=import_name, source="qgis" if location else "missing",
                         version=_system_version(import_name, import_name, location) if location else "", path=location or ""))
    return rows


def report_lines(rows=None) -> list[str]:
    lines = []
    for r in rows if rows is not None else source_report():
        if r["source"] == "missing":
            lines.append(f"{r['dist']}: MISSING")
        else:
            lines.append(f"{r['dist']} {r['version']}: {r['source']} ({r['path']})")
    try:
        import sgp4.api
        lines.append("sgp4 implementation: " + ("compiled (accelerated)" if getattr(sgp4.api, "accelerated", False) else "pure Python"))
    except Exception as exc:  # noqa: BLE001 - diagnosis only; never stops the plugin
        log_info(f"sgp4 implementation not determined ({type(exc).__name__}: {exc})")
    return lines


def log_info(message: str) -> None:
    """A fallback worth knowing about, logged at Info level (QGIS log panel, tag "Velorona"). Outside QGIS (unit tests), or if the log itself
    fails, it goes to stderr. Never raises: it is called on plugin-load paths that must not stop the plugin from loading."""
    try:
        from qgis.core import Qgis, QgsMessageLog

        QgsMessageLog.logMessage(message, "Velorona", Qgis.MessageLevel.Info)
    except Exception:  # noqa: BLE001 - no QGIS (unit tests) or a broken log panel: stderr instead
        print("Velorona: " + message, file=sys.stderr)


def log_sources(rows=None) -> None:
    """Writes the report to the QGIS log panel (tag "Velorona"). Only called inside QGIS."""
    from qgis.core import Qgis, QgsMessageLog

    for line in report_lines(rows):
        QgsMessageLog.logMessage("Library " + line, "Velorona", Qgis.MessageLevel.Info)
