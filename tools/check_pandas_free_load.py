#!/usr/bin/env python3
"""2.0.3: fails if loading Velorona from the release ZIP imports pandas. Run with a QGIS Python (it needs qgis and numpy, as QGIS has them):

    <QGIS python> tools/check_pandas_free_load.py dist/velorona-<version>.zip

pandas is blocked for the whole run, and every attempt to import it is recorded with the importing module. The ZIP is unpacked into a fresh
folder, which is the only copy of Velorona on sys.path. The check then does what QGIS does at start-up, classFactory(iface), and imports
every module of the plugin and of its bundled libraries.

It fails when:
  * anything tried to import pandas;
  * classFactory returned the missing-dependency stub instead of the real plugin;
  * any module of the plugin or of its bundled libraries failed to import, except the few library modules in SKIPPED_LIBRARY_MODULES, which
    are not imported and must still be absent from sys.modules at the end (no load path reaches them);
  * classFactory or the bundled libraries came from anywhere but the unpacked ZIP.
Exit 0 = pandas-free load. Used by tools/gate.sh (QGIS lane) and by CI inside the official qgis/qgis images, which ship no pandas.
"""
from __future__ import annotations

import importlib
import os
import pkgutil
import shutil
import sys
import tempfile
import traceback
import zipfile

ATTEMPTS: list[str] = []
RECORDING = [False]          # attempts are counted from the moment Velorona starts loading (QGIS's own start-up is not Velorona's doing)
# Bundled-library modules that are NOT imported by the walk, because they need something Velorona never uses. After every other module of the
# plugin and of the libraries has been imported, none of these may be in sys.modules: that proves no load path reaches them.
SKIPPED_LIBRARY_MODULES = {
    "skyfield.data.mpc": "Minor Planet Center orbit tables (skyfield): imports pandas at module level",
    "sgp4.wrapper": "wrapper of sgp4's compiled C++ accelerator, which the pure-Python wheel does not contain",
}


class _BlockPandas:
    """A sys.meta_path finder that makes pandas absent (ModuleNotFoundError, exactly as when it is not installed) and records who asked.
    QGIS 4.2's qgis.core itself tries `import geopandas` (which imports pandas) inside `except ModuleNotFoundError`; that is QGIS's, not counted."""

    def find_spec(self, name, path=None, target=None):
        if name == "pandas" or name.startswith("pandas."):
            if RECORDING[0]:
                callers = [f"{f.filename}:{f.lineno}" for f in traceback.extract_stack()[:-1]
                           if "importlib" not in f.filename and "check_pandas_free_load" not in f.filename]
                ATTEMPTS.append(f"{name} (from {callers[-1] if callers else '?'})")
            raise ModuleNotFoundError(f"No module named '{name}' (blocked by tools/check_pandas_free_load.py)", name=name)
        return None


def _walk(package_name: str, failures: dict, skip) -> int:
    count = 0
    try:
        package = importlib.import_module(package_name)
    except Exception as exc:  # noqa: BLE001 - the package itself cannot be imported: a failure, reported like any other
        failures[package_name] = f"{type(exc).__name__}: {exc}"
        return 0
    for info in pkgutil.walk_packages(package.__path__, package_name + "."):
        if ".tests" in info.name or info.name.endswith(".__main__") or any(info.name == a or info.name.startswith(a + ".") for a in skip):
            continue
        try:
            importlib.import_module(info.name)
            count += 1
        except Exception as exc:  # noqa: BLE001 - every failure fails the check
            failures[info.name] = f"{type(exc).__name__}: {exc}"
    return count


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    sys.meta_path.insert(0, _BlockPandas())
    for name in [m for m in sys.modules if m == "pandas" or m.startswith("pandas.")]:
        del sys.modules[name]
    work = tempfile.mkdtemp(prefix="velorona-nopandas-")
    try:
        with zipfile.ZipFile(argv[0]) as z:
            z.extractall(work)
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path[:] = [work] + [p for p in sys.path if p and not os.path.abspath(p).startswith(repo)]
        os.environ.setdefault("VELORONA_USA_PACK", "off")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from qgis.core import QgsApplication
        app = QgsApplication([], False)
        app.initQgis()

        RECORDING[0] = True
        import velorona
        plugin = velorona.classFactory(object())          # QGIS's own first call; the constructor only stores iface
        problems = []
        if type(plugin).__name__ != "VeloronaPlugin":
            problems.append(f"classFactory returned {type(plugin).__name__}: {getattr(plugin, 'message', '')[:300]}")
        if not os.path.realpath(velorona.__file__).startswith(os.path.realpath(work)):
            problems.append(f"velorona was imported from {velorona.__file__}, not from the unpacked ZIP")

        failures: dict = {}
        n_plugin = _walk("velorona", failures, {"velorona._vendor"})     # Velorona's own modules (its libraries are walked below by name)
        libs = ["aei_link_clearance", "aei_mw_exposure", "aei_geo_features", "aei_history_contract", "skyfield", "jplephem", "sgp4"]
        n_libs = sum(_walk(lib, failures, SKIPPED_LIBRARY_MODULES) for lib in libs)
        for name, why in SKIPPED_LIBRARY_MODULES.items():
            if name in sys.modules:
                problems.append(f"{name} was imported by another module although Velorona must never need it ({why})")
        for lib in libs:
            if lib in sys.modules and not os.path.realpath(sys.modules[lib].__file__).startswith(os.path.realpath(work)):
                problems.append(f"{lib} came from {sys.modules[lib].__file__}, not from the ZIP's _vendor/")
        loaded = sorted(m for m in sys.modules if m == "pandas" or m.startswith("pandas."))

        print(f"pandas-free load check on {os.path.basename(argv[0])}: classFactory -> {type(plugin).__name__}; "
              f"{n_plugin} plugin modules and {n_libs} bundled-library modules imported with pandas blocked")
        for name, why in sorted(failures.items()):
            problems.append(f"import failed: {name}: {why}")
        for attempt in ATTEMPTS:
            problems.append(f"pandas import attempted: {attempt}")
        if loaded:
            problems.append(f"pandas modules loaded: {loaded[:5]}")
        for p in problems:
            print("  FAIL " + p)
        if problems:
            print("PANDAS-FREE LOAD CHECK FAILED", file=sys.stderr)
            return 1
        print("pandas-free load: OK (0 pandas import attempts)")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)          # skip QGIS teardown (exitQgis can abort at interpreter exit in headless runs); the result is already printed
