"""Makes pandas absent from a QGIS Python for the 2.0.3 acceptance run (tools/acceptance_qgis.sh with EXTRA_PYTHONPATH=<this folder>).

Python imports sitecustomize at start-up. This one installs a sys.meta_path finder that raises ModuleNotFoundError for pandas, exactly what
an interpreter without pandas raises, and records every attempt with the file that asked, in sys._velorona_pandas_attempts. QGIS 4.2's own
qgis.core tries `import geopandas` (which imports pandas) inside `except ModuleNotFoundError`, so QGIS starts normally, as on a Linux QGIS."""
import sys
import traceback

sys._velorona_pandas_attempts = []


class _NoPandas:
    def find_spec(self, name, path=None, target=None):
        if name == "pandas" or name.startswith("pandas."):
            callers = [f"{f.filename}:{f.lineno}" for f in traceback.extract_stack()[:-1]
                       if "importlib" not in f.filename and "sitecustomize" not in f.filename
                       and not f.filename.replace("\\", "/").endswith("qgis/utils.py")]   # QGIS's __import__ hook wraps every import
            sys._velorona_pandas_attempts.append(callers[-1] if callers else "?")
            raise ModuleNotFoundError(f"No module named '{name}' (pandas blocked for this acceptance run)", name=name)
        return None


sys.meta_path.insert(0, _NoPandas())
