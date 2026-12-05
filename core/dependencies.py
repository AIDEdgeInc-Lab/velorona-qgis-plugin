"""Third-party packages Velorona needs, and the message shown when one cannot be imported.

Since 2.0.0 every package in REQUIREMENTS / OPTIONAL_REQUIREMENTS ships inside the plugin (_vendor/, tools/vendor.lock), so these messages
should never appear on a clean install; numpy and pandas (QGIS_PROVIDED) come with QGIS itself. No message tells the user to run pip.

Pure stdlib -- runs without QGIS. Keep REQUIREMENTS in step with requirements.txt and tools/vendor.lock."""

from __future__ import annotations

from importlib import metadata as _metadata
from importlib.util import find_spec

# (import name, pip requirement)
REQUIREMENTS = [
    ("aei_link_clearance", "aei-link-clearance>=0.3.0,<0.5"),
    ("aei_mw_exposure", "aei-microwave-link-exposure>=0.2.0,<0.4"),
    ("aei_geo_features", "aei-geo-features"),
    ("skyfield", "skyfield"),
]
# Needed only for the local history window and the "What changed" block. Without it history is switched off with a plain instruction
# (core/history_store.HistoryUnavailable); everything else, including the weather analysis itself, works.
OPTIONAL_REQUIREMENTS = [
    ("aei_history_contract", "aei-history-contract>=0.2.0,<0.3"),
]
# Compiled packages the bundled libraries import, which a plugin ZIP may not carry: they come from QGIS's own Python.
QGIS_PROVIDED = [("numpy", "numpy"), ("pandas", "pandas")]
REINSTALL = ("reinstall Velorona from Plugins > Manage and Install Plugins (the packages it needs ship inside the plugin), then restart QGIS")


def _is_installed(import_name: str) -> bool:
    try:
        return find_spec(import_name) is not None
    except (ImportError, ValueError):
        return False


def missing_requirements() -> list[str]:
    """Requirements whose package cannot be found: the bundled ones, then numpy/pandas from QGIS."""
    return [pip for name, pip in REQUIREMENTS + QGIS_PROVIDED if not _is_installed(name)]


LC_DIST = "aei-link-clearance"
LC_MIN, LC_BELOW = (0, 3, 0), (0, 5)
LC_REQUIREMENT = "aei-link-clearance>=0.3.0,<0.5"
MW_DIST = "aei-microwave-link-exposure"
MW_REQUIREMENT = "aei-microwave-link-exposure>=0.2.0,<0.4"   # 0.2.0 evaluates ITU-R P.838-3; <= 0.1.5 used a table that was wrong in 21 of 24 rows
# (distribution, minimum, exclusive upper bound, pip requirement, why it matters)
RANGES = [
    (LC_DIST, LC_MIN, LC_BELOW, LC_REQUIREMENT, "Terrain clearance will be refused until it is upgraded (0.1.x gets the earth-curvature sign wrong; 0.2.x lacks the elevation cache and local-raster support this version uses)."),
    (MW_DIST, (0, 2, 0), (0, 4), MW_REQUIREMENT, "Older releases use a rain-coefficient table that differs from ITU-R P.838-3 and understate rain loss, most at 6-10 GHz."),
]


def _version_tuple(text: str) -> tuple:
    parts = []
    for chunk in text.split("."):
        digits = ""
        for ch in chunk:
            if not ch.isdigit():
                break
            digits += ch
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def library_range_warning() -> str:
    """A start-up WARNING (never a refusal) naming every library in use that is outside its supported range; "" when all are inside, not installed (the
    missing-package path reports that), or their version cannot be read: unknown is not a problem report. With the bundled copies first on
    sys.path this only fires when an older copy was already imported in this QGIS session (e.g. right after upgrading from 1.x)."""
    parts = []
    for dist, low, below, requirement, why in RANGES:
        try:
            version = _metadata.version(dist)
        except _metadata.PackageNotFoundError:
            continue
        v = _version_tuple(version)
        if not v or (low <= v[:3] and v[:2] < below):
            continue
        parts.append(f"{dist} {version} is installed but Velorona needs {requirement}. {why}")
    if not parts:
        return ""
    return ("Velorona: " + " ".join(parts) + " Velorona bundles a supported copy: restart QGIS so that copy is used. If the warning comes back, "
            + REINSTALL + ".")


def install_message(missing: list[str], detail: str = "") -> str:
    """Plain-text explanation for the QGIS message bar and log. Never a pip command."""
    tail = f" ({detail})" if detail else ""
    if not missing:
        # Every package is importable, so the failure is something else.
        return f"Velorona could not start: an import failed{tail}. To repair it, {REINSTALL}."
    from_qgis = [m for m in missing if m in dict(QGIS_PROVIDED).values()]
    bundled = [m for m in missing if m not in from_qgis]
    parts = [f"Velorona could not start{tail}."]
    if from_qgis:
        parts.append(f"QGIS's Python has no {' or '.join(from_qgis)}, which Velorona's libraries use. The QGIS installers for Windows and macOS include "
                     f"them. On Linux, install your distribution's {' and '.join('python3-' + m for m in from_qgis)} package; with an OSGeo4W network "
                     f"install, add the OSGeo4W package {' and '.join('python3-' + m for m in from_qgis)}. Then restart QGIS.")
    if bundled:
        parts.append(f"The plugin folder is missing {', '.join(bundled)}: {REINSTALL}.")
    return " ".join(parts)
