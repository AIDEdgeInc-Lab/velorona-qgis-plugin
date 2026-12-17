# Batch terrain clearance (Processing algorithm)

`velorona:terrain_clearance_batch` -- "Terrain clearance for many Fixed Service links" (Processing Toolbox > Velorona, or the menu item Analyze: Terrain Clearance for Many Links).
It runs the existing single-link Terrestrial Path Clearance for every link of a layer (or its selected links) and writes one row per link.

## What a row is
Each row is **the same calculation** as selecting that link and running Analyze: Terrestrial Path Clearance with the dialog's pre-filled values accepted: the record's own highest published
frequency (typed Observed), the record's own antenna heights where the record carries them (Observed; Canada, and USA with pack builder 1.1.0), otherwise the row is NO DATA (no height is assumed). `core/batch.py` calls
`terrestrial.build_link_params` and `terrestrial.analyze_link_record` -- there is no second calculation. Batch-only fields: `batch_index`, `source_fid`, and the statuses of links that were not attempted.

## Statuses (every row has one, with a reason)
| status | meaning |
|---|---|
| CLEAR / WATCH / AT RISK / CRITICAL | the terrain result, as in the single-link flow. WATCH (clearance ratio below 1.3) is a provisional threshold, not physics- or operator-validated. |
| NO DATA | a required input is missing or invalid, or elevation data could not be retrieved. The reason is in `reason`; `transient` is true when a retry may help. Nothing is guessed. |
| ERROR | an unexpected failure for that link (`error_type` and the message are given). The batch continues. |
| NOT RUN | not attempted: over the run limit, or the run was cancelled. |

A library too old for the corrected earth-curvature convention stops the whole batch (it would be wrong for every link); it is never reported row by row.

## One deliberate difference from the single-link flow
The single-link dialog always shows a frequency (the record's, else 7 GHz) and the user confirms it. A batch has no confirmation step, so **a record that publishes no usable frequency is NO DATA**
unless you enter a fallback frequency (then it is typed Assumed). On a layer that is not a Velorona Fixed Service layer, a `link_id` column names each link and a `frequency_ghz` column gives it its own frequency; its `site_a_height_m` / `site_b_height_m` are used. All are the user's data and typed Assumed (2.0.1; before, such heights were wrongly typed Observed). Without a frequency column or a fallback, a link is NO DATA.

## Parameters
Input line layer (only selected features if chosen) **or** a link_template.csv file (2.0.1: Velorona Map's batch file, same columns and units; each row's heights and frequency typed Assumed, `link_id` and `source_row` kept, unusable rows NO DATA with the reason; parity with the Map's batch in `parity/csv_batch/`); most links per run (default 100, at most 1000); optional fallback frequency (0.1-100 GHz); optional local elevation raster (DEM, metres): no online elevation requests and no pause; pause between links (0-30 s, default 5); output layer; optional CSV.
Each link requests 50 to 500 elevation points (about one every 200 m), up to 100 per request. The provider rate-limits (HTTP 429 after a few thousand points in a short time was seen in the Map's parity work), which is why a run is capped,
refused up front when the input is larger than the limit, and has an optional pause.

## Output
A line layer with each link's own geometry and the columns in `core/batch.COLUMNS` (ids, status, reason, terrain class, distance/bearing, frequency and its origin, both heights and their origins, Fresnel radius,
required/available clearance, margin, ratio, percent Fresnel clear, critical distance, elevation samples and source; since 2.1.2 also `licence_expiry_date` and `licence_review` at the end, filled for US licence records only). The optional CSV has the same rows under a `# ` header with the product, library versions,
curvature convention, what a row means and the counts. Input geometry and attributes are never modified; endpoints are reprojected to EPSG:4326 for the calculation only.

## How it is checked
* `tests/test_terrain_batch.py` (QGIS-free, runs anywhere): each batch row equals an independently written single-link analysis on all 58 shared Map/QGIS parity fixtures that carry terrain (real engine and library; only the
  elevation HTTP edge is replaced, with the fixtures' synthetic terrain); a failing link does not stop the batch; incomplete input, fallback frequency, empty input, limit, cancel, no input mutation, determinism, CSV.
* `tests/qgis_batch_e2e.py` (needs QGIS 4; part of `tests/run_qgis_tests.sh`): the Processing layer in a real QGIS -- provider registration, parameter validation, reading features (EPSG:4326 and a reprojected layer),
  selected-only input, output table, CSV, empty input, and row-equals-single-link on real `QgsFeature`s.
  **Status:** this file has been run headlessly (offscreen Qt, a stand-in `iface`) in QGIS 4.2.2 on macOS: 14/14 checks passed (rerun 2026-10-19). That is automated coverage of the Processing algorithm called through `processing.run`, not an interactive session. **Not yet verified in the QGIS desktop application**: the Processing dialog itself, its progress bar and **Cancel** button, the Task Manager, running from the menu action or the Toolbox, reopening a saved project, and any live-service behaviour. Cancellation is tested only through the core callback (`is_canceled`), not through a real `QgsProcessingFeedback`. The manual test steps are in the repository under `docs/acceptance/` (https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/tree/main/docs/acceptance); they have not been performed yet.

## Limits
Terrain only (no weather exposure in this algorithm). 90 m surface model that may include canopy and rooftops. Not an outage prediction, not a field measurement. Results at the elevation provider's mercy: a transient failure
is NO DATA for that link, not a retry loop. Record antenna heights are licensee-reported (ISED column 29); FCC heights are not used (see `parity/` HEIGHTS_CONTRACT in the Map repo).

## CSV safety
Text cells in the CSV (identifiers, `source`, `reason`, error text and anything else that comes from the layer) that begin with `=`, `+`, `-`, `@`, a tab or a carriage return get a leading apostrophe, because Excel and Numbers evaluate such a cell as a formula even when the field is quoted (`core/csvsafe.py`). Calculated numbers, negative ones included, and number-with-unit text are left unchanged, so column values and names do not change. Limitation: a CSV import shows the apostrophe literally; the original text is in the Excel export, which stores plain strings.

## Rate limits and the pause
Elevation service limit reached (Open-Meteo free tier, counted per point). Long links use many points. Try again later, or use a local DEM for large batches.

Each link requests 50 to 500 terrain points (about one every 200 m), up to 100 per request. Open-Meteo counts **every point**: in a live run on 2026-12-09, 666 points were accepted and the next request got HTTP 429 "Minutely API request limit exceeded" (`Retry-After: 27`). Its published free limits are 600 a minute, 5,000 an hour and 10,000 a day.

A simulation of that limit (20 links per run, the real library provider) gave:

| Pause | Long links, 466 points | Short links, 50 points |
|---|---|---|
| 0, 1 or 2 s | 1 of 20 | 12 of 20 |
| 5 s | 2 of 20 | 20 of 20 |
| 60 s | 10 of 20 | 20 of 20 |

The default pause is 5 s: it suits short links and does not solve long ones. A rate-limited link is NO DATA with `transient = true`, and the run ends with a message-bar warning that gives the count and the line above, with **Use a local DEM** and **Open Velorona Map** buttons. Try again later: heights already fetched are cached while QGIS stays open (up to 20,000 points). If it keeps failing, the hourly or daily limit is probably used up.
