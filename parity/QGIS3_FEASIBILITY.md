# Could Velorona for QGIS support QGIS 3.40 / 3.44 LTR?

Status: **investigation only (2026-12-04, release 2.0.0). `qgisMinimumVersion` stays 4.0.**

The rule for 2.0.0 was: lower the minimum only if the plugin passes the full test suite **and** loads and runs on QGIS 3.44 locally. No QGIS 3.x is installed on the release machine (only `/Applications/QGIS-final-4_2_2.app`), so the second condition could not be met. Nothing in this document has been run on QGIS 3.

## Verdict

**Feasible with small code changes, but not validated.** The plugin has no direct PyQt6 import, and every Qt enum it uses is scoped in a form PyQt5 5.15 also accepts. The QGIS API it calls exists from about **QGIS 3.38**, so both LTRs (3.40 and 3.44) are above that floor. The blockers found are:

1. **One import that exists only on Qt6** (below). It is a one-line fix.
2. **Python ≥ 3.10.** The bundled `aei-link-clearance` 0.4.0 and `aei-microwave-link-exposure` 0.3.1 declare `Requires-Python >=3.10`. A QGIS 3.x build on Python 3.9 cannot run them. Which Python each official 3.40/3.44 installer ships (Windows, macOS, distro packages) is **unverified here**.
3. **Runtime validation.** The real-QGIS suites (`tests/qgis_*_e2e.py`, `tests/qgis_app_acceptance.py`) have never run on QGIS 3. PyQt5 and PyQt6 differ in ways a static scan cannot settle, for example NULL attributes (`QVariant` NULL instead of `None`).

**Effort estimate:** about half a day for the code changes. Validation takes 1–2 days: install QGIS 3.44 (and 3.40) on macOS and Windows, run the unit suite, the eight offline QGIS suites and the app acceptance (install from ZIP, analyses, exports, 1.x upgrade) on each, then fix whatever surfaces. If the 3.x Python is 3.9 on any target platform, add a library-compatibility step: back-port or pin libraries that allow 3.9. That is not a plugin change.

## File:line findings

### Qt6-only (breaks on QGIS 3 / PyQt5)

| file:line | code | why | fix |
|---|---|---|---|
| `ui/records_table.py:24` | `from qgis.PyQt.QtGui import QAction` | `QAction` moved to QtGui in Qt6. Under PyQt5 it lives only in QtWidgets, so this import fails on QGIS 3 and the plugin loads the missing-dependency stub. | Import from `qgis.PyQt.QtWidgets`, as `plugin.py:25` already does (QGIS 4's `qgis.PyQt.QtWidgets` still re-exports it). |

No other Qt6-only API was found. The scan covered direct `PyQt6`/`PyQt5` imports (none), `QShortcut`/`QActionGroup` from QtGui (none), and Qt 6.5+ APIs such as `colorScheme`, `QPermission` and `ColorRole.Accent` (none). `.exec()` is used 7 times and `.exec_()` never; PyQt5 accepts `.exec()`.

### QGIS API: minimum version used (from the QGIS API docs, not run)

| API | used at | available since |
|---|---|---|
| `QgsField(name, QMetaType.Type.X)` | `core/layers.py:26, 570, 676-677` (and the other `QMetaType` uses) | 3.38 (earlier releases need `QVariant.Type`) |
| `Qgis.ProcessingSourceType`, `Qgis.ProcessingNumberParameterType` | `core/processing/terrain_batch.py:85-92` | 3.36 |
| `QgsSymbolLayer.Property.FillColor` / `.Size` / `.StrokeColor` / `.StrokeWidth` / `.Character` (scoped) | `core/layers.py` | 3.36 |
| `Qgis.SelectionRenderingMode` | 5 uses | 3.34 |
| `Qgis.RenderUnit`, `Qgis.GeometryType` | 11 + 2 uses | 3.30 |
| `Qgis.LabelPlacement` | 3 uses | 3.26 |
| `Qgis.MessageLevel`, `QgsTask.fromFunction`, vector tiles, `QgsMapBoxGlStyleConverter` | many | ≤ 3.16 |

Floor: **3.38**, which is below both LTRs (3.40, 3.44).

### Enums

Everything is scoped (`tools/check_qt6_enums.py` enforces it). The Qt enums used are `Qt.AlignmentFlag`, `BrushStyle`, `CaseSensitivity`, `ContextMenuPolicy`, `CursorShape`, `DockWidgetArea`, `ItemDataRole`, `MatchFlag`, `Orientation`, `PenStyle` and `TextFormat`. PyQt5 5.15 accepts the scoped form for all of them.

### Risks a static scan cannot settle

- **NULL attributes.** QGIS 3 returns `qgis.core.NULL` (a null `QVariant`); QGIS 4 returns `None`. `core/features.py:36` (`feature[key] not in (None, "")`) relies on `NULL == None`, which QGIS 3 documents as true. Other direct `is None` checks on attribute values would need a runtime pass.
- **Bundled libraries.** All are pure Python and do not depend on the Qt version. pandas: QGIS 3.x installers vary in which pandas they ship. `aei-geo-features` declares `pandas<3` but ran on QGIS 4.2.2's pandas 3.0.5 in all tests, so a pandas 2.x in QGIS 3 is the declared range.
- **`metadata.txt`** would need `qgisMinimumVersion=3.40`. `qgisMaximumVersion=4.99` can stay.

## Recommendation

Keep 4.0 for 2.0.0, as shipped. If 3.40/3.44 support is wanted, plan it as 2.1.0: fix `ui/records_table.py:24`, confirm the Python version of each target 3.x installer, and run the full real-QGIS suites and app acceptance on 3.44 and 3.40 on macOS and Windows. Lower the minimum only after that passes.
