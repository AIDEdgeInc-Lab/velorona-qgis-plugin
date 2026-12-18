# Changelog — Velorona for QGIS

Canonical human-readable version history. (The plugin manager shows the shorter `changelog=` text in `metadata.txt`; this file is the detailed record.)
Compare any two releases: https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/compare/v2.1.1...v2.1.2

## 2.1.2 — 2026-12-16 (compared with 2.1.1)

Why it matters: after a Velorona layer was deleted, or the project was changed, selecting a link could raise an error and leave **another
link's** result on screen and in the export until QGIS was restarted.

### Fixed
- Layer references are dropped when layers are removed or the project is cleared. A new selection empties the panel before anything is
  computed, so a failed analysis cannot leave an earlier result. No export button is shown until the result belongs to the selection.
- A terrain or two-site analysis that finishes after the selection changed is not shown. A cancelled weather request is no longer left "loading".
- Shown numbers no longer contradict a status. Where the usual decimals would put a value on the other side of a boundary, or make it read as
  exactly the boundary, more decimals are shown (an ordinary rounding, never cut off); where six are not enough it is written as "<32" or ">32".
  Weather (30 %, 70 %, the whole fade margin): 31.996 dB of 32 reads 31.996 dB, not 32.0; 22.39 dB reads 22.39, not 22.4. At or above the margin
  the text says "meets or exceeds". Terrain (line of sight, 0.5, 1.0 and 1.3 times the requirement, 30 % and 60 % Fresnel): a ratio of 0.999
  reads 0.999×, not 1.00×. Applies to the panel, CSV, Excel (the cell keeps the full value), batch text columns and History. Status and
  calculation are unchanged.
- History now stores the unrounded rain attenuation and exposure ratio. Rows stored by 2.1.1 keep their rounded values and cannot be recovered.
- Deselecting a link now drops a terrain or weather analysis still on its way, so it cannot refill the panel.
- US pack loading no longer logs "Feature has too many attributes"; fields are filled by name.
- US layers refill after a project is reopened in the same session, from the project's own saved pack setting. A missing pack is an error;
  no other source is substituted.

### Changed
- Records with the same two ends are listed in the panel; each is selected on its own. The A to B direction is the record's end order, not a
  transmit direction.
- US records with a licence expiry date or review flags show an "FCC record review" block (panel, CSV, Excel), worded as in Velorona Map.
  The batch terrain output (layer and CSV) carries it in two columns appended after `source_row`: `licence_expiry_date`, `licence_review`.
  Existing columns keep their names and positions; a script that requires an exact column list needs updating.
- Weather method stated in the panel, exports, plugin description and guide text: status uses the model rain rate at the two endpoints only.
  No rain is integrated along the path. Velorona Map also screens mid-path rain, so the two can differ in headline for the same link.
- Selecting another record removes the terrain and weather drawings of the earlier analysis.

Bundled libraries are unchanged from 2.1.1.

### Data: Canada (ISED, same 2026-09-01 source file) — independently checked against the raw ISED file, 2026-12-16
- Records whose ISED authorization status is not granted (`NG`) or cancelled (`-4`, `-2`) are no longer bundled: 40 links and 53 sites
  removed (16,916 links, 24,806 sites). No link was added or changed. This is licensing status, not operating status.

## 2.1.1 — release candidate 2026-12-14 (compared with 2.1.0)

Why it matters: a link at 69.97% of its fade margin was shown as AT RISK, because the exposure ratio was rounded to 3 decimals (0.700) before the
30% / 70% bands were applied. Velorona Map had the same defect and is fixed the same way, so the two products agree again (parity: 0 blocking rows).

### Fixed
- Weather status, the evidence CSV, the Excel workbook and the display follow the full-precision exposure ratio and attenuation; numbers are
  rounded for display only and a displayed value never crosses a band. Values exactly on an edge keep their band.
- Bundled `aei-microwave-link-exposure` 0.3.2 (0.3.1 plus this fix only). Every other bundled library is unchanged from 2.1.0.

## 2.1.0 — 2026-12-10, published on plugins.qgis.org (compared with 2.0.4; source cbfb169)

Why it matters: the plugin now follows the same terrain decision rules as Velorona Map. 2.0.4 could show CLEAR on a long link where the Map
shows CRITICAL, because it assumed 30 m antennas and read only 50 terrain points. **Some links will show a different verdict or a different
obstruction location than in 2.0.4.**

### Changed
- **Record antenna heights are used** when the licence record has them. Canadian (ISED) record heights were already used in 2.0.4. US (FCC)
  record heights are new and need a US pack built with USA pack builder 1.1.0 or later.
- **No terrain verdict without antenna heights.** The assumed 30 m default is gone. The dialog asks for both heights when the record has
  none; a batch row without them is NO DATA. Heights you type still give a verdict, labelled Assumed, "(your antenna heights)".
- **Terrain is sampled about every 200 m** (50 to 500 points). 50 points could miss an obstruction on a long link, so some long links may
  now show a different verdict or obstruction location.
- Ground within 200 m of an antenna alone gives WATCH with "check near-site obstruction", not AT RISK or CRITICAL.
- **US data needs a sign-in or a local pack.** map.velorona.ai now serves US data only to signed-in browsers and the plugin cannot sign in.
  The plugin says so in a warning; load a local US pack ([docs/USA.md](docs/USA.md)). The help text no longer claims that nothing is
  downloaded until you press Load.
- The status line says "(near threshold: verify)", "(check near-site obstruction)" and "(your antenna heights)" as Velorona Map does. The
  near-antenna note also appears on an AT RISK verdict.
- A licence that files more than one antenna height says so. An FCC height of exactly 6.1 m is noted as a possible form default.

- **Batch: local DEM.** The batch can read an elevation raster from your project, as single-link analysis already could: no online elevation
  requests and no pause.
- **The elevation service limit** (Open-Meteo free tier, counted per point) is now explained: the batch ends with a message-bar warning that
  says how many links were not analysed, and a refused single analysis says why. Both offer **Use a local DEM** and **Open Velorona Map**.
  The batch pause now defaults to 5 s.
- **A weather verdict needs a current rain reading**, as in Velorona Map. If either endpoint reading is older than 2 hours, has no time, or
  is more than 1 hour ahead of your clock, the status is NO DATA. The numbers are still shown, with the reading time.
- **Result sentences state the numbers only** and no longer predict consequences ("link is unlikely to perform reliably" and similar are
  gone). The evidence type "Inferred" is shown as "Rule-based" on screen and in Excel; the CSV keeps "Inferred".

### Fixed
- The critical point, its coordinates and the "Inspect" line name the point that decided the verdict, not a lower point next to an antenna.
- The terrain frequency source is stated as it is. A licence record's frequency is Observed, with the ISED or FCC source; a typed or default
  value is Assumed. Details, the evidence CSV and the Excel workbook say the same.
- A tower's height is shown as "Structure height" and is never used as an antenna height.
- Basemap green areas are tinted again after CARTO renamed its style layers.

### Not included
- The Velorona Map Pro features (saved history, compare, notes, PDF) are not in the plugin.

## 2.0.4 — 2026-12-05 (compared with 2.0.3)

Why it matters: plugins.qgis.org also runs flake8 on every `.py` file in the ZIP and lists what it finds on the version page. 2.0.3 had 21
findings there (16 in the bundled libraries, 5 in Velorona's own code). 2.0.4 has zero flake8 findings and zero Bandit findings.

### Changed
- Code style only, no behaviour change: the single-letter variable `l` (flake8 E741, ambiguous name) is renamed in Velorona's own shipped code,
  `core/local_dem.py` (`layer`) and `core/processing/terrain_batch.py` (`link`).
- **Bundled libraries**, through `tools/vendor_deps.py` patches (recorded in `PATCHES.md`; the wheels and their pinned hashes are unchanged):
  - E722 bare `except:` → `except Exception:` in `jplephem/daf.py`, `skyfield/functions.py`, `skyfield/iokit.py` (2). All four are Python 2
    import fallbacks; the same `ImportError` is caught.
  - E731 `d = lambda b: ...` → the equivalent `def` in `jplephem/pck.py` and `jplephem/spk.py`.
  - E101 tabs → spaces in `sgp4/functions.py` (2 continuation lines inside parentheses) and `sgp4/propagation.py` (7 comment lines). The
    patched modules parse to exactly the same syntax tree as the originals (`tests/test_vendor.py`).
  - E741 `l` → `longitude` in `skyfield/elementslib.py`.

### Gate
- `tools/scan_zip.py` now also runs flake8 exactly as plugins.qgis.org does (`--max-line-length=120 --select` the site's 26 enabled codes)
  on the extracted ZIP, and fails on any finding. Bandit stays at 0.

### Not changed
- Calculations, thresholds, statuses, the bundled library versions, and the Canada and USA data.

## 2.0.3 — 2026-12-05 (compared with 2.0.2)

Why it matters: QGIS on Linux and OSGeo4W network installs ship numpy but not pandas, and until 2.0.2 Velorona would not start there without
`python3-pandas`. 2.0.3 needs no pandas anywhere: install from the Plugin Manager and start working, on every platform.

### Changed
- **pandas is no longer needed.** The bundled `aei-geo-features` is now 0.1.6 (PyPI sha256 `d065d7a8…692a`, pinned in `tools/vendor.lock`). It
  imports pandas only inside its four DataFrame helpers, which Velorona never calls. The three functions Velorona uses (`EARTH_RADIUS_KM`,
  `haversine_distance`, `validate_coordinate`) are unchanged. All 2.0.2 patches to the vendored code are still applied (`PATCHES.md`).
- **Wording.** README, `about` and the missing-dependency message now say "No extra Python setup.", with no Linux/`python3-pandas` instruction.
- **numpy only.** The dependency guard checks numpy, the one compiled package Velorona takes from QGIS. Every QGIS includes numpy; if it is
  missing, the message says to repair or reinstall QGIS. The start-up log no longer looks up pandas.

### Added
- `tools/check_pandas_free_load.py`: makes pandas absent, unpacks the release ZIP and runs QGIS's `classFactory`, then imports every module of
  the plugin and of its bundled libraries. It fails on any pandas import attempt or import failure. Two library modules Velorona never uses
  (`skyfield.data.mpc`, which needs pandas, and `sgp4.wrapper`, which needs sgp4's compiled extension) are not imported, and must still be
  absent at the end, which proves no load path reaches them. On the 2.0.2 ZIP the check fails, naming `aei_geo_features/geo.py:21`.
  It runs in `tools/gate.sh` (QGIS 4.2.2) and in CI inside the official `qgis/qgis` images, which have no pandas. The release
  validation's Linux clean install no longer installs pandas, and fails if the image has it.

### Not changed
- Calculations, thresholds, statuses, the other bundled library versions, and the Canada and USA data.

## 2.0.2 — 2026-12-04 (compared with 2.0.0; includes 2.0.1)

Why it matters: plugins.qgis.org blocked 2.0.1 because its security scan (Bandit, on every `.py` file in the ZIP, bundled libraries included) found 28 issues. 2.0.2 passes that scan with 0 findings. 2.0.1 was released on GitHub only and never published on plugins.qgis.org, so its changes are listed here too.

### Security scan (2.0.2)
- **Bundled libraries.** After the sha256-verified wheels are unpacked, `tools/vendor_deps.py` removes the vendored files Velorona never imports and rewrites the few findings left in files it does use. Nothing is edited by hand, the wheels and their pinned hashes are unchanged, and every licence notice is kept. Each patch is listed in `PATCHES.md` and `THIRD_PARTY_LICENSES` and recorded in `_vendor/VENDOR_MANIFEST.json`:
  - removed: `sgp4/tests.py`, `jplephem/test.py`, `jplephem/ascii.py`, `jplephem/excerpter.py`, `jplephem/commandline.py`, `jplephem/__main__.py` (test suites, the `python -m jplephem` tool and its ASCII reader; no runtime path imports them, checked statically and by import in `tests/test_vendor.py`);
  - `jplephem/daf.py` and `skyfield/planetarylib.py`: one `assert` each became `if not (...): raise ValueError(...)` with the same condition;
  - `sgp4/omm.py`: the XML reader (`parse_xml`, `xml.etree`) is removed; it raises `NotImplementedError`. Velorona reads OMM records as JSON through `omm.initialize`, which is unchanged.
- **Velorona's own code.** The three `try/except/pass` blocks in start-up (`__init__.py`, `vendor_bootstrap.py`) now write the error to the QGIS log at Info level (`vendor_bootstrap.log_info`). Behaviour is unchanged: the plugin always loads.
- **Local gate matches the site.** `tools/scan_zip.py` runs Bandit (1.9, the site's version) on the extracted release ZIP with the full test set, every severity and `--ignore-nosec`, and fails on any finding. flake8 with the site's options is printed for information. It runs in `tools/gate.sh` and in the CI security lane. `verify_package.py` checks that every dropped file is absent from the ZIP.

### 2.0.1 changes (first released on GitHub as 2.0.1)

Why they matter: an antenna height you typed into your own layer was shown as Observed, which is evidence it never was. The batch can now take the same link_template.csv as Velorona Map and give the same answers.

#### Fixed
- **Evidence label of antenna heights.** A height is Observed only when it comes from an ISED Fixed Service or FCC ULS licence record that carries it (the record states its `height_source`) and the value used is the record's own. Heights from a layer of your own (for example link_template.csv made into lines) are still used, but now typed **Assumed**: "User-provided (layer attribute 'site_a_height_m') -- not a sourced observation". Velorona Map uses the same rule. Before, the batch (Processing Toolbox) and single-link analysis labelled them Observed. `tests/test_height_provenance.py` locks the label for each source.

#### Added
- **Batch from link_template.csv.** The Processing algorithm has a new input, "Or: a link_template.csv file". The file is Velorona Map's batch file, with the same columns, units and spec: `link_id, site_a_lat, site_a_lon, site_a_height_m, site_b_lat, site_b_lon, site_b_height_m, frequency_ghz`. Each row's own heights and frequency are used, typed Assumed ("User-provided (batch input file) -- not a sourced observation"), and its `link_id` is kept. The file is parsed by the shared library's parser (`aei_link_clearance.batch.parse_links_csv`) with the Map's row checks (finite numbers, coordinate range, Site A ≠ Site B, unique `link_id`). A rejected row is NO DATA with its source row and reason. The output has a new `source_row` column, and CSV rows become EPSG:4326 lines.
- On a link layer of your own, a `link_id` column names the link when there is no `id`, and a `frequency_ghz` column gives each link its own frequency (Assumed) before the run-wide fallback.
- `parity/csv_batch/csv_batch_parity.py` runs the Map's shipped parser and batch analyzer next to this batch on the Map's `link_template.csv` and `sample_links.csv`, plus `tests/fixtures/csv_batch/rejections.csv`, with the same deterministic terrain on both sides.

#### Changed
- **Licence statement.** Velorona's own code stays GPL-2.0-or-later (`LICENSE`). The plugin ZIP bundles Apache-2.0 libraries, which are GPL-3.0-compatible but not GPL-2.0-compatible, so the ZIP as a whole is GPL-3.0-or-later: `metadata.txt` `license=GPL-3.0-or-later`, the GNU GPL v3 text in `LICENSE-GPL-3.0.txt`, and `THIRD_PARTY_LICENSES` says the same. `verify_package.py` fails a ZIP where these disagree. The AEI libraries are not relicensed.
- **Installer wording.** README and `about`: no extra Python setup on the Windows and macOS installers. The Windows standalone installer is built from OSGeo4W `qgis-full`, which includes `python3-pandas`; the macOS 4.2.2 bundle includes pandas. On Linux, or with an OSGeo4W network install of `qgis`, pandas is not included: install `python3-pandas`. The missing-pandas message says the same.

### Not changed
- Calculations, thresholds, statuses, the bundled library versions (`tools/vendor.lock`), and the Canada and USA data.

## 2.0.1 — 2026-12-04 (GitHub release only)

Not published on plugins.qgis.org (blocked by its security scan). Its changes are listed under 2.0.2.

## 2.0.0 — 2026-12-04 (compared with 1.1.12)

### What's new in 2.0

Why it matters: until 1.1.12 you had to open the QGIS Python Console and pip-install four libraries after installing the plugin, and most people stopped there. 2.0.0 installs in one click from the Plugin Manager and works straight away. Analyses, thresholds, statuses, evidence wording, exports and data are unchanged.

### Added
- **Bundled dependencies.** The ZIP carries `aei-link-clearance` 0.4.0, `aei-microwave-link-exposure` 0.3.1, `aei-geo-features` 0.1.5, `aei-history-contract` 0.2.1, `skyfield` 1.55, `jplephem` 2.24, `sgp4` 2.27 and `certifi` 2026.11.20 in `_vendor/`. They are all pure Python (`py3-none-any` wheels; `sgp4` runs its pure-Python implementation) and their versions and SHA-256 hashes are pinned in `tools/vendor.lock`. numpy and pandas still come from QGIS. Licences: `THIRD_PARTY_LICENSES` and `_vendor/LICENSES/`.
- At start-up `_vendor/` is put first on `sys.path`, once, so these exact versions are used even if another version is installed in QGIS's Python. `certifi` is added last, so QGIS's own CA bundle stays in use when QGIS has one (`vendor_bootstrap.py`).
- The QGIS log (tab *Velorona*) records each library's source (bundled, QGIS, or another installed copy), version and path, and whether sgp4 runs as pure Python.
- Local history and "What changed" now work without any extra install.
- `metadata.txt` tags (microwave, telecom, RF, radio link, Fresnel, path profile, line of sight, terrain clearance, rain fade, ITU-R, FCC, ISED, satellite, link budget, wireless, network planning).

### Changed
- No message tells the user to pip-install anything. The missing-package stub, the start-up range warning, the old-library refusals and the history message now say to restart QGIS or reinstall Velorona from the Plugin Manager. A missing numpy or pandas is named separately with how to add it.
- `about` in `metadata.txt` no longer has the install-the-packages sentence; README Requirements now reads "Install from Plugins → Manage and Install Plugins. No extra Python setup." The README also gains a "Latest QGIS release" section.

### Upgrading from 1.x
- Install 2.0.0 over 1.x as usual. Your local history (`<profile>/velorona/history.sqlite`) and the plugin's enabled state are kept. Restart QGIS once: libraries that 1.x had already loaded in the running session stay in use until then, and the log says so.
- Libraries you pip-installed for 1.x can stay. Velorona no longer uses them.

### Build and release (development)
- `tools/vendor_deps.py` downloads the locked wheels, verifies each SHA-256 (failing on any mismatch), rejects binaries and paths that escape `_vendor/`, and extracts into `_vendor/`, which is gitignored build output.
- `tools/build_plugin.py` runs vendoring, then `package.sh`, then a binary scan of the ZIP (by suffix and by ELF/Mach-O/PE header; any binary fails the build), then `verify_package.py`, then reports the size. `verify_package.py` also requires the bundled packages and their licences and rejects tokens, private keys, local home paths and preview URLs. `tools/gate.sh` uses `build_plugin.py`.
- Unit tests and the Map parity runner use the bundled copies by default (`VELORONA_TEST_SYSTEM_LIBS=1` uses the installed ones). New: `tests/test_vendor.py`, `parity/sgp4_pure_vs_compiled.py`, `tests/qgis_app_acceptance.py` with `tools/acceptance_qgis.sh` (real QGIS app, fresh profile, Install from ZIP, upgrade from 1.1.12).
- `parity/QGIS3_FEASIBILITY.md`: investigation only. `qgisMinimumVersion` stays 4.0.

### Not changed
- Analyses, thresholds, statuses, evidence wording (Observed / Calculated / Inferred), exports, the Canada and USA data, and the satellite engine. The same library versions give the same results as 1.1.12.

## 1.1.12 — 2026-11-11 (compared with 1.1.11)

Why it matters: the AEI libraries' 2026-11 security releases can be installed without Velorona warning you to downgrade. Those releases refuse a missing or NaN rain value instead of reading it as 0 mm/h or "low", and refuse non-finite link inputs. Nothing in Velorona's own analyses, wording, exports or settings changed.

### Requirements
- `aei-link-clearance>=0.3.0,<0.5` (was `<0.4`) and `aei-microwave-link-exposure>=0.2.0,<0.4` (was `<0.3`). The minimums are unchanged, so nothing has to be upgraded; the plugin's install command now fetches the security releases. `aei-history-contract>=0.2.0,<0.3` (optional) is unchanged and accepts 0.2.1.
- The start-up range warning and the install instructions follow the new ranges.

### Tests
- `test_dependencies.py`: the supported and out-of-range version cases follow the new ranges (0.4.x supported, 0.5.0 out of range for aei-link-clearance), and new cases check that aei-microwave-link-exposure 0.3.x gives no warning while 0.4.0 still does. The full suite passes against aei-link-clearance 0.4.0, aei-microwave-link-exposure 0.3.0 and aei-history-contract 0.2.1 release candidates.

## 1.1.11 — 2026-11-01 (compared with 1.1.10)

Why it matters: ECCC radar no longer shows an "Observed" 0.0 mm/h for a place it cannot see (Phoenix did); heights can come from a raster you hold (offline, no rate limit), a weather analysis now leaves a record on your computer that "What changed" compares against, and rain-fade wording no longer claims a prediction.

### Added
- **Elevation source choice** in the terrain dialog: online (Open-Meteo, as before) or any single-band raster layer of the project. Elevation is typed **Reference data (DEM)** in the Evidence view, exports, Excel data dictionary and the dock (online or local), never Observed. A raster that does not cover the whole path, has nodata cells on it, or has no coordinate system makes the analysis NO DATA with the reason; nothing is substituted and 0 m is never used.
- **Local history** (this computer only, nothing is uploaded): weather values and the three numbers derived from them are kept in `<QGIS profile>/velorona/history.sqlite` for 24 h (1 h to 7 d), at most 5 MB / 20,000 values. A History window (timeline with "N hours ago", observed and model-derived apart, CSV export, retention, clear this link / clear all) and a "What changed" block in the weather result. The rules, wording, retention/size pruning, validation and CSV are the shared `aei-history-contract` package (also used by Velorona Map), an optional dependency: without it history is off with an instruction and nothing else changes. The names of your own sites and links are stored in the same local file next to their codes.
- Caching of elevation values and bounded backoff on HTTP 429 now come from the library (aei-link-clearance 0.3). The plugin's own terrain fallback for the 0.2.x library is removed; `provider_retry` stays for the weather fetch.
- **Guide links and message IDs** shared with Velorona Map (`core/messages.json`, refreshed with `tools/sync_messages.py`): a "?" button and a Guide button open `https://map.velorona.ai/guide#<ID>`; the Summary shows the ID of a NO DATA reason. Nothing is sent from the plugin.
- **Menu: Get updates** opens `https://map.velorona.ai/join` in the browser. The plugin sends and counts nothing.
- **Data credits**: "Elevation/Weather data by Open-Meteo.com" (CC BY 4.0, with links) and the Copernicus DEM GLO-90 licence notice (ESA licence Art. 6(b) and 6(c)) under the results panel, in the CSV preambles, the Excel Summary and the README; terrain from your own raster credits neither.
- `tools/gate.sh`: local release gate and pre-push hook (replaces GitHub Actions while they are unavailable).

### Fixed
- **ECCC radar only inside Canada (message `I-WEATHER-RADAR-NOT-COVERED`).** ECCC's radar mosaic includes US radars and answers 0 mm/h "Undetected" where no radar can see, so a link in Phoenix showed an Observed radar 0.0. The outline is the Map's own (`core/eccc_coverage.json`, from Natural Earth, cut back about 1 km from the US border; `tools/sync_eccc_coverage.py`). Outside it the radar service is not asked, nothing is shown or stored, and the result and exports say "Not covered: ECCC radar is used only inside Canada, so no radar value is shown or stored for this location." The station (within 50 km) and the model value are unchanged. Tests run 85 places through both the plugin and the Map's function: 0 disagreements.

### Changed
- **Terrain and weather analyses, and the weather of a selected Fixed Service link, run in a background task** (QGIS task manager) instead of freezing the interface during the network request. Selecting a link shows its record at once with "Loading weather"; the panel updates when the weather arrives (only if that link is still selected). One request runs at a time and the newest selection wins.
- **"Predicted rain fade" is now "Estimated rain fade", derived from the current rain rate**; status definitions say so. Library field names are unchanged.
- Every model weather row (exports and the weather panel) states source, kind, time and unit. Open-Meteo's time is the site's local time and is labelled so, never as UTC.
- Evidence, summary, workbook, layer text and the dock name the elevation source actually used instead of always the 90 m surface model.

### Requirements
- `aei-link-clearance>=0.3.0,<0.4` (was `>=0.2.0,<0.3`); `aei-history-contract>=0.2.0,<0.3` (optional); `aei-microwave-link-exposure>=0.2.0,<0.3` unchanged.

### Tests
- New: `test_elevation_seam.py`, `test_history_store.py`, `test_history_changes.py`, `test_history_capture.py`, `test_history_view.py`, `test_freshness.py`, `test_no_predicted_wording.py`, real-QGIS `qgis_local_dem_e2e.py`, `qgis_history_e2e.py` and `qgis_link_weather_e2e.py`.

## 1.1.10 — 2026-10-19 (compared with 1.1.9)

Why it matters: terrain clearance can now be run for many links at once with the same result as the single-link analysis; a selected record can no longer be left selected, or shown, against a different record after a layer reloads, a layer is removed or the plugin is reloaded; and exported CSV files can no longer run formulas in a spreadsheet. No terrain, weather, status or threshold calculation changed.

### Added
- **Terrain clearance for many links**: a native Processing algorithm (`velorona:terrain_clearance_batch`, Processing Toolbox > Velorona, and Analyze: Terrain Clearance for Many Links) runs the existing single-link analysis for every link of a layer or its selected links. One row per link, each equal to the single-link result; per-row status and reason (CLEAR / WATCH / AT RISK / CRITICAL / NO DATA / ERROR / NOT RUN); one failing link never stops the run; optional CSV. See `docs/BATCH_TERRAIN.md`.
- Batch terrain clearance: the pause parameter and help now explain the elevation provider's HTTP 429 limit (rate-limited links are NO DATA, transient, never a result) and advise several seconds of pause for more than a handful of links; the default stays 0.

### Fixed
- **USA data works like Velorona Map: on by default, no setup, clusters appear as you move.** Before, US records only entered the map through the manual Load USA Links in View action (after a data setup), for the view at that moment: nothing showed when you installed the plugin and panned to the United States, and the Records table stayed on Canada. Now, in a Velorona project (after Load Public Data), USA data is read from Velorona's online pack by default (the same data the Map shows; only the tiles under your view): zoomed out you see the **USA overview** (pale count bubbles from the Map's own `us-overview.json`: presence, not records, not selectable); zoomed in to a drawable view the USA links and sites load by themselves, the sites as the same subtle clusters as Canada's, and they follow every pan and zoom. Nothing is read in a QGIS project without Velorona layers; one message states that the online data is used; Explore: USA Data Setup can change the source or turn it off (`off`); a broken pack is a quiet Records note, retried after a minute. An explicit USA load also shows the USA links in Records. The cluster look is unchanged and pixel-identical to Canada's for the same points.
- **Selection after a layer reload.** A selected record is kept by its record id and unchanged content (never by a reissued feature id); a record that is gone, changed, or has no id is deselected and the details panel empties. Resolves the 1.1.9 known issue "after a live layer refresh a previous selection can remain while the details panel still shows the earlier record".
- **Layer lifecycle.** The selection handler is connected once per Velorona layer, also for layers already in the project after a plugin reload or when a project restores its layers; it is disconnected on unload and when a layer is removed.
- **Removed layers.** Removing a Velorona layer no longer breaks the Records picker (an uncaught "object has been deleted" error); its details are cleared.
- **Records table.** No row stays highlighted when the map selection moved to a record the search hides; switching dataset shows that layer's own selection; the Records dataset and the QGIS active layer follow each other without selecting anything.
- **Terrain Details wording.** Antenna heights and the analysis frequency now say where each value came from (the link record's own value is Observed; a default or override is Assumed), as the Evidence view and the exports already did. The Excel Summary says the same. Previously Details said "entered by the user" even for link-record runs.

### Changed
- The imagery group `USA Imagery (optional)` is now `USA Aerial Imagery & Topo (USGS)` (projects saved with the old name are renamed in place; the layers are still off by default and the layer metadata says so). The plugin description no longer claims a GeoJSON export (CSV and Excel only). The Operator filter text says it covers the Canadian layers; an empty search says which search matched nothing.

### Security
- **CSV formula injection.** Exported CSV text cells that begin with `=`, `+`, `-`, `@`, tab or CR (identifiers, names, licensees, source and reason text from imported or public records) are prefixed with an apostrophe so Excel and Numbers do not evaluate them; calculated numbers (negative ones too) are unchanged. Applies to the single-link, single-record, selection-summary and Batch CSV exports (`core/csvsafe.py`); the Excel export stores plain strings and is unaffected. The apostrophe is visible when a CSV is opened.

### Tests
- New `tests/test_csv_safety.py` (35 tests), `tests/qgis_selection_sync_e2e.py` (58 checks), `tests/test_satellite_reliability.py`, a satellite refresh scenario in `tests/qgis_workflow_e2e.py`, terrain-origin wording tests, and `tests/test_workflow_core_semantics.py` (compares the unmerged shared workflow core with the plugin flow; skipped when that package is absent). `tests/qgis_e2e.py` now forbids reaching into the Processing Toolbox panel instead of forbidding any mention of Processing, because the batch algorithm registers a Processing provider.
- `tests/test_terrain_batch.py` (QGIS-free) compares every batch row with an independent single-link analysis on all shared parity fixtures. `tests/qgis_batch_e2e.py` is the QGIS runtime test of the Processing layer; it passes 13/13 headless in QGIS 4.2.2 (offscreen, stand-in `iface`). It is not an interactive desktop test: the Processing dialog, Cancel, Task Manager and project reopening are still to be verified by hand.

### Verified, and known limits
- Headless QGIS 4.2.2 runs (offscreen), live Open-Meteo for Batch-versus-single-link parity (7 Canadian links, 11 numeric fields each, exact equality; one USA link) and Excel 16.114 for the CSV and .xlsx exports. **Not run:** the live-satellite end-to-end tests (CelesTrak was unreachable from the test machine, so no orbit cache existed; nothing was substituted). Open-Meteo rate-limits requests made closer together than a few seconds (see the pause parameter).

## 1.1.9 — 2026-10-15 (compared with 1.1.8)

Why it matters: the map is readable in the light theme in the field, the layer list says what each layer is and where its data comes from, and every live or bundled data source now states its status (live, cached with a time, empty, unavailable, or a dated snapshot) instead of failing silently.

### Changed
- **Light map readability.** Roads, rail, buildings and waterways are retinted for the light basemap only (minor roads were white on cream, about 1.07:1); street-name labels appear in both themes at neighbourhood scale; city and town names no longer vanish when zoomed past tile zoom 14.
- **Layers panel.** Names are short and carry the country (`Fixed Service sites (CAN)`, `... (USA)`, `Satellites (CelesTrak)`); the group `Space` is now `Satellite / Orbital Data` (a project saved with the old group or old names is renamed in place, a layer you renamed keeps your name); the public-records disclosure moved from the layer names to each layer's metadata and the Records status line.
- **Optional USA imagery** (off by default, own group): USGS aerial imagery and USGS topographic map, United States only, zoom 0-16. These are aerial photography and a map, not the orbital data; the Satellites layer shows satellite positions, not imagery.
- **Records.** The sort arrow no longer clips the header; columns are fitted by priority (coordinates are never squeezed) at 1024-1920 px windows and refit on resize unless you sized a column; a selected row is readable on the light theme; the dock opens at 37 percent of the window; full values stay in cell tooltips.
- **Evidence view.** Labels line up in one column; a NO DATA panel for a link names the link (it was blank); NO DATA is shown once.

### Data integrity (what is shown is real, or says why not)
- **Ontario towers and ISED cellular sites (live services).** Each layer's status is stated in the Records status line and, for an outage, once on the message bar: live (just retrieved), cached (retrieved within the last 5 minutes, with that time), empty (the service answered with no records for this view) or unavailable (the request failed). After a failed request the layer is emptied rather than keeping the previous view's records; the service's 1,000-record limit is reported instead of ignored.
- **Satellites.** The status line says fresh, stale (with the retrieval time), partial or unavailable; positions are described as calculated (SGP4) from the provider's element sets.
- **Invalid coordinates.** A record whose coordinates are missing, not finite or outside the valid range is not drawn, on any layer, and is counted; a selected feature without usable geometry no longer moves the map.
- **SatNOGS ground stations.** 206 of 4,461 stations in the bundled snapshot are reported by the source at latitude 0, longitude 0 (an unset location). They were drawn in the Gulf of Guinea; they are no longer drawn, and the layer says how many and why.
- **Snapshots are dated.** Canada Fixed Service records state the ISED file date and bundle date; ground stations state the snapshot retrieval date.
- **Selection.** Clearing a map selection also clears the highlighted Records row (a stale highlight remained).
- **Selecting a satellite** now shows a regional view (about 3,000 km wide) around its sub-satellite point instead of a 1 km box over empty ocean.

### Internal
- New cross-component workflow test (`tests/qgis_workflow_e2e.py`: Records row to map to details, map to Records, filters, sort, dataset change, provider outages with test doubles, no fabricated records), a Records layout/header test set, a satellite render test and a dev-only live probe workflow.

### Verified, and known limits
- Real sources reached from this machine on 2026-10-14: ISED snapshot checked against the raw ISED file (300 of 300 sampled links identical in endpoints and frequencies), SatNOGS snapshot checked against the live API (397 of 400 sampled stations identical, 3 moved since), live ISED cellular (453 sites in one view), live Open-Meteo and ECCC weather for a real link, the USA pack from map.velorona.ai (7,232 links and 3,606 sites in one view). Ontario towers: the service answered (278 in a wide Ontario view, none in downtown Toronto).
- **Live CelesTrak, on the code in this release.** Workflow run 38661544311 (GitHub-hosted runner, real QGIS 4.0, 2026-10-15 00:43 UTC, commit e85c28e): HTTP 200 for all five GEO groups, 599 unique real records retrieved and parsed, 599 positions computed with SGP4 (TLE and OMM paths agree to 0.005 km), all coordinates valid and finite, and the render and selection checks (Records row to map to details) passed 10/10, including physical-invariant checks on all 564 geosynchronous-period records (inclined BeiDou, QZSS and IRNSS satellites included). CelesTrak is intermittently unreachable: the same source timed out at 21:13 UTC and returned HTTP 500 at 22:12 UTC on 2026-10-14, and was unreachable from the maintainer's machine; in those cases the layer stayed empty, said so, and made no further requests (verified live).
- **Package provenance.** The first validated package (SHA-256 630863132e2d71fb1b310a0188e66445de8b6975f159b37f0a0b6ebcdf235cfe) was built from commit 05f9a3a. The live probe above ran on e85c28e, a test-only child of 05f9a3a (it changes only a development test that the package excludes). This release was rebuilt after a documentation-only change (this changelog); all packaged code is byte-identical to that first package.
- Known and planned for 1.1.10: after a live layer refresh a previous selection can remain while the details panel still shows the earlier record (a stale, not a wrong, record).
- Not verified: Windows and Linux; a real user's desktop session (the checks ran in the real QGIS application with an offscreen display).

## 1.1.8 — 2026-10-14 (compared with 1.1.7)

Why it matters: the Satellites layer no longer asks the orbital source every ten minutes, no longer repeats a request that just failed, can show satellites with catalog numbers above 99999, and says how old its element sets are. Nothing about terrain clearance, weather exposure, statuses, exports or Canada/USA data changes.

### Changed
- **Satellites layer data path.** Element sets are cached for 2 hours, a failed request is not repeated until its back-off passes (previously the source was asked every 10 minutes and again on each layer toggle after a failure), decayed element sets are no longer drawn or analysed, satellites with catalog ids above 99999 are now supported (from their OMM record) instead of being unsupported, and each satellite records when its element set was retrieved and whether it is fresh or stale. The new path was exercised in a real QGIS 4.0.3 runtime against the live CelesTrak response on 2026-10-14 (28/28 checks; details and limits in docs/ORBIT_DATA.md), and the load now runs in a background task so the map stays responsive.
- **Satellite analysis.** The satellite-to-station analysis rejects an element set that cannot be propagated (SGP4 error) with an explanation instead of returning a number; an OMM-only satellite is analysed from its OMM record (agrees with the TLE path within 0.05 degrees in the real-QGIS test).
- **Source text.** The CelesTrak source line now links the provider's usage policy instead of calling the data "Public Domain" (no source for that claim).

### Internal
- Narrower error handling where an unreadable provider response body is classified by its HTTP status (Bandit B608/B110); `metadata.txt` escapes a literal percent sign (plugins.qgis.org rejected 1.1.7 for it); the tests read the expected version from `metadata.txt`; CI gates (unit, Qt6 enums, security, package, real-QGIS offline suites on 4.0 and 4.2) and a release-validation workflow.

### Verified, and known limits
- Real CelesTrak data through this feed (five GEO groups, 599 unique records, 3 only representable as OMM) and a real QGIS 4.0.3 runtime test of the Satellites layer (28/28 checks), on this code, 2026-10-14; details in docs/ORBIT_DATA.md. The source is intermittently unreachable (seen from several networks); when it is, the layer stays empty, says so, and backs off, and nothing is substituted.
- Not changed and not part of this release: two QGIS 4.0 layer-group-order checks in the live end-to-end suite fail the same way on 1.1.7; a provider connection error can be shown to the user as raw text (existing behaviour).

## 1.1.7 — UI polish (compared with 1.1.6; 1.1.6 was never published separately, so 1.1.7 also carries the 1.1.6 guided USA data setup below)

### Changed (appearance only)
- **Calmer USA map.** Cluster discs and link lines now fade with map scale: more transparent and slightly smaller at regional zoom (so dense areas read as a soft density cue instead of a solid blue mass), progressively stronger at medium and close zoom. Hues, cluster logic, counts, tolerance and selection symbols are unchanged; no data is hidden.
- **Records tab.** The "Operator" label is readable on the dark theme; the operator list no longer shows a record count that contradicts the table footer (the total moved into the hint line); cells have full-value tooltips.
- **Evidence view.** Endpoint name and coordinates no longer run together ("Site A49.16072").
- **Link title.** The on-screen title leads with the authorization number when the record carries one ("<authorization> · Site A ↔ Site B"); a missing or placeholder value shows the plain endpoint pair. The exported location text is unchanged.
- **NO DATA.** The status line gives the reason once; the repeated plain-language answer is dropped for NO DATA only. Status semantics are unchanged.
- **What changed.** Hourly comparisons are grouped by baseline (each baseline in its own table) instead of interleaved.
- **Narrow windows.** Records tab: search on its own row, wrapping hints, size-adjusting dropdowns, accessible names.
- **Records columns.** A *Columns* menu (and header right-click) shows or hides columns per dataset for the session. Display only: search, sorting, selection and exports still use every column; the last visible column cannot be hidden.

### Not changed
Calculations, five-level status contract, provenance, parity fixtures, exports, data limits.

## 1.1.6 — 2026-10-09 (compared with 1.1.5)

Why it matters: setting up USA data no longer starts with an unexplained box asking you to type a folder path or web address. Nothing about calculations, statuses, data or Canada changes.

### Changed (user experience)
- **Guided USA data setup.** *Explore: USA Data Setup…* opens a window that says what the USA data is (a separate download, not included in the plugin; Canada works without it) and offers *Use Velorona's online USA data*, *Choose a folder…* (the normal folder picker) or an https address, with a built-in "How do I get the data?" guide. Previously, pressing *Load USA Links in View* with nothing set up opened a bare text box ("Folder on this computer, or https address…").
- **Honest status.** *Not set up yet* / *Ready* (link count and dates read from the data itself, after the index and one real tile were validated) / *Problem* (what is wrong and what to do: missing folder, `index.json` not found, incomplete or damaged tiles, a newer data version, unreachable address, plain http). *Use this data* is enabled only after a successful check.
- **Safe to back out.** Cancel changes nothing; *Forget the saved setting* removes it; a cancelled first-time window ends with a calm note that Canada is unaffected. Small slips are forgiven (typing `index.json`, quotes, choosing the folder above the pack).
- **Never unprompted.** The window opens only when you ask for US data; starting Velorona, loading Canada and every Canadian analysis never open it (covered by an end-to-end test).
- The action *Explore: Set USA Data Pack Source* is now *Explore: USA Data Setup…*. The setting is still saved in the QGIS project (never global QGIS settings), with `VELORONA_USA_PACK` as the fallback; existing projects keep working.

### Not changed
Calculations, the five-level status contract, parity fixtures, Canadian data and heights, US antenna heights (30 m, Assumed), data limits (20,000 links / 36 tiles per view), the required library versions.

## 1.1.5 — 2026-10-09 (compared with 1.1.4)

Why it matters: 1.1.5 changes numbers. Terrain clearance on long paths is lower, weather rain loss is higher (mostly 6–10 GHz), many Canadian terrain statuses move because real antenna heights replace a 30 m assumption, and anything that cannot be decided now says NO DATA instead of guessing. Re-run saved analyses.

### Calculation corrections (results change)
- **Earth curvature.** `aei-link-clearance` 0.1.x applied the earth's bulge in the wrong direction (it added clearance). From 0.2.0 it is subtracted: clearance at mid-path is lower by about D²/(4·k·R) metres (k = 4/3, R = 6371 km): ~1 m at 6 km, 5 m at 13 km, 43 m at 38 km. The plugin refuses to run terrain analysis against an older library.
- **Rain attenuation (ITU-R P.838-3).** `aei-microwave-link-exposure` up to 0.1.5 used a 24-row coefficient table that differed from the Recommendation's Table 5 in 21 rows (rain loss understated, most at 6–10 GHz). 0.2.0 evaluates the Recommendation's equations. The plugin requires `>=0.2.0,<0.3` and shows an open-issue notice on weather results if an older model is installed.
- **Rain rate is per hour.** Open-Meteo reports millimetres per 15 minutes; 1.1.4 used that as mm/h. It is now ×4. Snow, freezing and mixed precipitation are no longer counted as rain; showers are. If the source does not split precipitation by type, the weather result is NO DATA.
- **Near threshold is a flag, not WATCH.** In 1.1.4 "near threshold" turned a result WATCH; now it is a verification note beside the status. Terrain WATCH means clearance ratio < 1.3, a provisional threshold, neither physics- nor operator-validated.

### Decision contract (shared with Velorona Map)
- The five levels CLEAR / WATCH / AT RISK / CRITICAL / NO DATA and "overall = worst of terrain and weather" already appeared in 1.1.4's Summary. 1.1.5 makes them a contract: same frozen input → same status, evidence, provenance and NO DATA as Velorona Map, checked on 96 shared fixtures (2,026 comparisons, 0 divergences; agreement between two implementations, not proof of correct physics).
- **NO DATA only through explicit validation**: invalid coordinates, identical endpoints, missing/null elevation (never 0 m), unusable weather interval, provider unreachable, weather frequency outside 1–100 GHz, antenna height outside 0.1–1000 m. A rate limit or outage is reported with its cause (bounded retry, never a status of its own); a data-pack problem is reported as a pack problem, never as a link's NO DATA.
- **Provenance.** Observed / Model-derived / Calculated / Inferred / Assumed. Anything you type or change is Assumed. Terrain can now start from one selected link: its highest published frequency is Observed while unchanged (in 1.1.4 the terrain dialog always typed frequency Assumed).

### New
- **USA (FCC ULS microwave links).** Explore: Set USA Data Pack Source, then Load USA Links in View. The dataset is **not bundled** (size, weekly refresh): you point Velorona at a pack folder or https address; only the 1° tiles under the map view are read; views over 20,000 links are refused. Source, source-file date, pack date and attribution travel with the layer and every export; it is licensee-reported record data, not a field measurement. US antenna heights stay 30 m (Assumed): the FCC's field documentation gives no unit or reference for its height field. See `docs/USA.md`. Not validated.
- **Canadian antenna heights.** The bundled Canada snapshot is schema 1.1 (shared byte-for-byte with Velorona Map): each link carries the heights its licensee reported (ISED column 29, "Height above ground level [m]"). They replace the 30 m assumption: Observed while unchanged, Assumed once you change them, 30 m Assumed when missing, terrain NO DATA when outside 0.1–1000 m (never clamped). ISED does not say whether the height is to the antenna centre or tip; an endpoint with several values uses the first row in the file (5.8 % of endpoints). Citation: `parity/contract/ISED_COLUMN29_CITATION.md`.
- **Exports** carry product/spec/library versions, the earth-curvature convention and the data source as `#` comment lines above the evidence table (table unchanged).
- **Start-up warning** when `aei-link-clearance` / `aei-microwave-link-exposure` is outside the supported range; install messages now give the exact line to run in QGIS's Python Console.

### Fixed
- The analysis dialog rounded a published frequency (6.22689 GHz → 6.23); an untouched field now returns its exact value.
- A deterministic NO DATA (e.g. a sub-GHz link) was remembered as "unavailable a moment ago"; it is now reported as what it is, every time.
- README claimed a GeoJSON export that the plugin does not have (CSV and Excel).
- Wording that said "ISED" for every record now follows the record's source.

### Dependencies and installation
- Requires `aei-link-clearance>=0.2.0,<0.3` (was unpinned) and `aei-microwave-link-exposure>=0.2.0,<0.3` (was `>=0.1.4`), `aei-geo-features`, `skyfield`, in QGIS's own Python. **QGIS does not install Python packages for plugins**; see the README for the one-line install from the Python Console.

### Documentation and development (no effect on results)
- New: `docs/USA.md`, `docs/RAIN_COEFFICIENTS_CAVEAT.md`, this file; `parity/` harness and handoff notes; `tools/verify_package.py`; USA end-to-end test and loading benchmark.

### Not changed
Thresholds, the Fresnel/clearance formulas, the earth-model constants (k = 4/3), the satellite engine.

## 1.1.4 — 2026-10 (reference)
Operational output: plain-language Summary / Details / Evidence, Ask box, Excel export, hourly weather history; Bandit/Flake8 cleanups. Earlier versions: below (reconstructed from `metadata.txt` and the Git tags; the 1.1.4 tag is dated 2026-10-07).

## 1.1.3 — 2026-10-03
Canada data correction: one site of the bundled Canada Fixed Service snapshot (Regina, SK) had its station role stored as the literal text `"TX"` with quote characters; it is now `TX`. Nothing else in the snapshot changed (24,859 sites and 16,956 links, same ids and order, ISED file of 2026-09-01).

## 1.1.2 — (no tag; recorded in Git on 2026-10-03 as an already-published version)
Qt6 compatibility fixes for the QGIS plugin repository scan: scoped enum names and `QMetaType.Type` field specifications. No functional changes.

## 1.1.1 — 2026-09-24
Static-analysis fixes for the plugin repository scan: narrower exception handling in the satellite source (CelesTrak requests catch only requests errors; element-set parsing catches only `ValueError` / `ZeroDivisionError`, so unexpected errors surface in the satellite status message), two lambda assignments replaced by named functions, an ambiguous loop variable renamed. No other functional changes.

## 1.1.0 — 2026-09-24
Missing-dependency guard: if `aei-link-clearance`, `aei-microwave-link-exposure`, `aei-geo-features` or `skyfield` is not installed in QGIS's Python, the plugin loads and shows a message-bar and log entry naming what to install, instead of failing with an import traceback. Adds `requirements.txt`.

## 1.0.1 — 2026-09-23
Version bump after metadata fixes (repository, tracker and homepage fields, a category value). The Git history is the only evidence; no further description was recorded.

## 1.0.0 — 2026-09-22
First production release. The ISED Fixed Service and SatNOGS ground-station snapshots are bundled with the plugin; Qt6/PyQt6 hardening (the Results dock and both analysis parameter dialogs used PyQt5-only idioms that failed on first use under QGIS 4); live tower/cellular queries debounced, skipped while their layers are hidden, deduplicated per viewport and served from a bounded session cache; the initial extent comes from the terrestrial layers; plugin unload is idempotent and removes its own analysis overlays while leaving loaded public data in place.

Historical gaps: no changelog was kept before 1.1.4 other than the `metadata.txt` entries reproduced above; 1.1.2 and 1.1.6 have no Git tags (1.1.6 was never published separately and ships inside 1.1.7); the exact date of 1.1.4 is recorded only as "2026-10".
