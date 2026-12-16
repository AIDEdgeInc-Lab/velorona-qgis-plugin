# Velorona for QGIS

**Velorona QGIS Plugin 2.1.1** — Telecom link evidence, inside QGIS.

Velorona puts public fixed-service telecom infrastructure (Canada and the United States) on your QGIS map, checks whether a radio link has line-of-sight clearance, estimates its rain exposure, and gives you the evidence behind every answer: what was observed, what was calculated, and what was assumed. It is for telecom and microwave-link engineers, spectrum and infrastructure analysts, and GIS users who need an answer and its justification, not just a number.

## Start here

1. **Install:** in QGIS 4, open **Plugins → Manage and Install Plugins**, search for *Velorona* and install. No extra Python setup. ([Plugin Repository listing](https://plugins.qgis.org/plugins/velorona/))
2. **First analysis:** run **Explore: Load Public Data**, zoom to a Canadian link, select it and run a path clearance. For US links, see [docs/USA.md](docs/USA.md).
3. **Learn more:** [Velorona guide: QGIS](https://map.velorona.ai/guide#qgis) · [result messages](https://map.velorona.ai/guide#messages) · [batch terrain clearance](docs/BATCH_TERRAIN.md) · [all QGIS tutorials](https://www.youtube.com/playlist?list=PLSGSLLnnTa10)

## Video tutorials

Recorded with version 1.1.9. In 2.1, Velorona asks for both antenna heights (no 30 m default), samples terrain about every 200 m, needs a rain reading less than 2 hours old and shows "Inferred" values as "Rule-based", so some results differ from the videos.

| Watch | Tutorial |
|---|---|
| <a href="https://www.youtube.com/watch?v=DhsqkmHQlRk"><img src="https://img.youtube.com/vi/DhsqkmHQlRk/mqdefault.jpg" width="200" alt="Tutorial 1: Microwave link analysis from public data"></a> | [Tutorial 1: Microwave link analysis from public data](https://www.youtube.com/watch?v=DhsqkmHQlRk) |
| <a href="https://www.youtube.com/watch?v=dEAPAB4tyHA"><img src="https://img.youtube.com/vi/dEAPAB4tyHA/mqdefault.jpg" width="200" alt="Tutorial 2: Terrain and Fresnel clearance"></a> | [Tutorial 2: Terrain and Fresnel clearance](https://www.youtube.com/watch?v=dEAPAB4tyHA) |
| <a href="https://www.youtube.com/watch?v=iDS4K1ghAAw"><img src="https://img.youtube.com/vi/iDS4K1ghAAw/mqdefault.jpg" width="200" alt="Tutorial 3: Rain fade analysis"></a> | [Tutorial 3: Rain fade analysis](https://www.youtube.com/watch?v=iDS4K1ghAAw) |
| <a href="https://www.youtube.com/watch?v=5cbc7q2AXH8"><img src="https://img.youtube.com/vi/5cbc7q2AXH8/mqdefault.jpg" width="200" alt="Tutorial 4: Path planning and what-if analysis"></a> | [Tutorial 4: Path planning and what-if analysis](https://www.youtube.com/watch?v=5cbc7q2AXH8) |
| <a href="https://www.youtube.com/watch?v=8W54KrMMNWw"><img src="https://img.youtube.com/vi/8W54KrMMNWw/mqdefault.jpg" width="200" alt="Tutorial 5: Export results to Excel and CSV"></a> | [Tutorial 5: Export results to Excel and CSV](https://www.youtube.com/watch?v=8W54KrMMNWw) |

## Velorona Map: the same analysis in your browser

[Velorona Map](https://map.velorona.ai/?utm_source=github&utm_medium=referral&utm_content=qgis_readme) runs path clearance and weather exposure in a web browser, with rain sampled along the whole path. It needs a free account. ([Guide](https://map.velorona.ai/guide) · [Map tutorial 1](https://www.youtube.com/watch?v=TBo8epjp5Z0) · [CSV template](https://map.velorona.ai/link_template.csv))

| | Velorona for QGIS | Velorona Map Free | Velorona Map Pro |
|---|---|---|---|
| Price | Free, open source | Free account | [CA$24/month or CA$240/year](https://map.velorona.ai/#pricing) |
| Terrain clearance and rain exposure | Yes | Yes | Yes |
| Rain along the whole path | No (link ends) | Yes | Yes |
| Many links | Terrain batch, up to 1,000 | CSV import, up to 100 | CSV import, up to 100 |
| Saved links | No | Latest result | 12 months of history, notes, comparison |
| Reports | CSV, Excel | CSV, GeoJSON | CSV, GeoJSON, PDF |

Degradation analysis on an operator's own telemetry is [Velorona.ai](https://velorona.ai/pilot/). For an engineering review of your link inventory, [contact AID Edge](https://aidedgeinc.com/contact/).

## Explore → Select → Analyze → Evidence → Export

1. **Explore** — Load public telecom infrastructure and your own data.
2. **Select** — Choose a site, link, or two endpoints.
3. **Analyze** — Run path clearance (one link, or many links at once), microwave weather exposure, or satellite geometry.
4. **Evidence** — See what is observed, what is calculated, and what is inferred.
5. **Export** — Take the evidence with you as a structured CSV result or an Excel (.xlsx) workbook.

## Where this fits

Link analysis in QGIS answers *where* and *under what conditions*. In Velorona, that context sits next to live
telemetry so operations teams can understand *why* a link degrades. Velorona for QGIS and
[Velorona Map](https://map.velorona.ai/) are the context layer; [Velorona.ai](https://velorona.ai/) is the
decision layer.

## What this is

A local QGIS plugin that runs Velorona's existing, unmodified engineering
libraries — [`aei-link-clearance`](https://github.com/AIDEdgeInc-Lab) and
[`aei-microwave-link-exposure`](https://github.com/AIDEdgeInc-Lab/aei-microwave-link-exposure)
— against public telecom/space data or your own imported data, inside QGIS.
No new engineering logic lives here; this plugin only adapts QGIS features
into those libraries' existing function calls and presents their existing
results.

## Data sources (Explore)

Use **Explore: Load Public Data** to start a Velorona project. Each source covers its own real geography.

**Canada (bundled, no download).** ISED Fixed Service sites and links (national; snapshot dated 2026-09-01, 24,859 sites and 16,956 links) are on by default, drawn as clusters that become individual sites and links as you zoom in. Present but off by default: Ontario GeoHub tower structures (Ontario), ISED cellular/mobile sites (Canada-wide) — both queried live for the area you view — CelesTrak satellites (global, live) and SatNOGS ground/earth stations (global, bundled snapshot).

**United States (FCC ULS microwave links) — needs a local US pack.** Velorona's online USA data (`https://map.velorona.ai/data/us/`, the plugin's default source) is served only to browsers signed in on map.velorona.ai. **The plugin cannot sign in**, so with the default source no US data loads and the plugin says so. To see US links, either sign in on [map.velorona.ai](https://map.velorona.ai) and use the Map, or give the plugin a local pack:

* **Explore: USA Data Setup… → Choose a folder…** and pick a folder that directly contains `index.json` and `tiles/`. How to build one: [docs/USA.md](docs/USA.md).
* Once a source works, US data follows the map in a Velorona project: pan or zoom to the United States and only the tiles under the view are read (at most 36 one-degree tiles or 20,000 links; a larger view shows overview count bubbles if the source has an overview file). **Turn USA data off** (or `VELORONA_USA_PACK=off`) stops it. **Canada works without any of this.**
* Source: U.S. Federal Communications Commission, Universal Licensing System (ULS) public access database (`l_micro`); the source-file date, pack date and attribution are shown on the layer and written into every export. It is licensee-reported record data, not a field measurement. See [docs/USA.md](docs/USA.md).

**Basemap imagery is not infrastructure data.** The base map and the optional **USA Aerial Imagery & Topo (USGS)** layers (off by default; US only) are pictures of the ground. They are not Velorona records and do not produce clusters; the USA sites, links, overview bubbles and clusters above are separate Velorona layers.

Import your own point data via QGIS's native Add Layer — it appears on the same map, analyzed the same way as public data.

## Analysis engines (Analyze)

Three, all reused unmodified:

- **Terrestrial Path Clearance** (`aei_link_clearance`) — Fresnel-zone /
  earth-curvature terrain clearance between two selected sites, or for ONE
  selected Fixed Service link (its endpoints, highest published frequency and,
  where the licensee reported them, antenna heights are used; the frequency is
  typed Observed only while you leave it unchanged).
- **Microwave Weather Exposure** (`aei_mw_exposure`) — ITU-R P.530
  rain-attenuation exposure between two selected sites, or for a selected
  link, with live Open-Meteo/ECCC weather evidence. The rain coefficients come
  from the library: `aei-microwave-link-exposure` up to 0.1.5 used a table that
  differs from ITU-R P.838-3 in 21 of 24 rows (rain loss understated, most at
  6-10 GHz); 0.2.0 evaluates the Recommendation's equations. Velorona spot-checks
  the installed model against the Recommendation's Table 5 (6, 10 and 38 GHz) and
  shows an open-issue notice on weather results while that check fails
  (docs/RAIN_COEFFICIENTS_CAVEAT.md). The check is not a validation of the model.
- **Satellite / Earth-Space** (`skyfield`/SGP4) — look-angle geometry
  (elevation, azimuth, slant range, visibility) between a selected ground
  station and satellite.

### Many links at once (terrain clearance batch)

**Processing Toolbox ▸ Velorona ▸ Terrain clearance for many Fixed Service links**, or **Plugins ▸ Velorona ▸ Analyze: Terrain Clearance for Many Links (batch)**.

- Runs the Terrestrial Path Clearance above for every link of a line layer, or only its selected links, and writes **one row per link** with its status and reason. Each row is the same calculation as analysing that link on its own with the dialog's pre-filled values: the record's highest published frequency (Observed) and its antenna heights where the record carries them (Observed), otherwise the row is NO DATA until a height is given.
- **Statuses per link:** CLEAR, WATCH, AT RISK, CRITICAL (the terrain result), **NO DATA** (a required input is missing or invalid, or elevation could not be retrieved — the reason is in the table, nothing is guessed), **ERROR** (an unexpected failure for that link) and **NOT RUN** (not attempted: over the limit, or the run was cancelled). One failing link never stops the others, and the input layer is never changed.
- **Runs in the background** through QGIS's Processing framework, with progress and **Cancel**. Cancelling stops after the link in progress; links not reached are listed as NOT RUN, none are dropped.
- **Limits:** up to 100 links per run by default (1,000 at most; a larger input is refused up front), terrain clearance only (no weather or satellite batch). Each link requests 50 to 500 terrain points. A rate-limited link is reported as NO DATA (transient), never as a result, and a warning at the end says how many: "Elevation service limit reached (Open-Meteo free tier, counted per point). Long links use many points. Try again later, or use a local DEM for large batches." The batch can read a local DEM (an elevation raster in your project) instead of the online service. The **pause between links** is 5 s by default (0–30 s); long links need a longer pause or a re-run. A record without a published frequency is NO DATA unless you give a **fallback frequency** (then typed Assumed). On a layer of your own, a `link_id` column names each link and a `frequency_ghz` column gives it its own frequency; its heights and frequency are your data and are typed Assumed, never Observed.
- **Velorona Map's link_template.csv** can be the input instead of a layer (2.0.1): same columns, units and results as the Map's batch; each row's `link_id`, heights and `frequency_ghz` are used (Assumed), and a row that cannot be used is NO DATA with its row number and reason.
- Optional **CSV** output. See [docs/BATCH_TERRAIN.md](docs/BATCH_TERRAIN.md).

## Status, NO DATA and where a value came from

Every result has a status: **CLEAR, WATCH, AT RISK, CRITICAL or NO DATA**. NO DATA means a required input was missing or invalid (invalid
coordinates, identical endpoints, no elevation, an unusable weather interval, a frequency outside the rain model's 1–100 GHz range, an antenna
height outside 0.1–1000 m): the reason is shown and no status is guessed. A data-pack problem (missing, corrupt, wrong version, unreachable) is
reported as a pack problem, never as a link's NO DATA. Each input is typed **Observed** (a named source reports it), **Model-derived**,
**Calculated**, **Rule-based** ("Inferred" in the CSV) or **Assumed** (a default, or anything you typed or changed — never Observed). No antenna height is assumed: without a record
height you enter one (Assumed), or there is no verdict. WATCH for terrain is a clearance ratio below 1.3, a provisional threshold that is neither
physics-validated nor operator-validated.

## Records (the Velorona dock)

The Velorona dock has two tabs. **Records** is a curated table over the
Velorona layers already loaded — dataset picker, search, sortable columns —
so you can browse and find a link without reading QGIS's generic Attribute
Table (which stays available if you want it). Selecting a row selects that
feature on the map and opens its evidence; selecting a feature on the map
highlights its row. The Operator filter covers the Canadian layers (the USA layers can be searched in the table).

## Evidence (the Results/Evidence dock)

Every result is organized into sections, never QGIS's generic Attribute
Table, labeled Observed / Calculated / Rule-based (the CSV keeps the stored type name "Inferred"). Terrestrial Path Clearance
and Microwave Weather Exposure both export the full canonical structure. See
`docs/EVIDENCE_EXPORT_AUDIT.md` for the exact current export schema and
known gaps against a canonical Evidence/Type/Source/Observation-Input/
Calculated-result/Interpretation structure.

## Export

- **CSV** — a single result, a single record, a selection summary, and the batch. Exports carry product, library and data-source information as `#` comment lines above the table. **CSV safety:** text cells (names, identifiers, licensees, source and reason text) that begin with `=`, `+`, `-` or `@` are marked with a leading apostrophe so Excel and Numbers do not run them as formulas; calculated numbers, including negative ones, are unchanged. The apostrophe is visible when you open a CSV.
- **Excel (.xlsx)** — for terrain, weather and Fixed Service link results: Summary, Link Analysis, Weather, Weather History, Elevation-Terrain, Evidence, Raw Data (un-rounded values with unit, source and calculation) and Data Dictionary. Cells are stored as plain values and text, never as formulas, so the original text is kept without the CSV apostrophe.
- Satellite geometry is a computed snapshot at one instant and is not exported.

## Data credits

Weather and online elevation come from [Open-Meteo.com](https://open-meteo.com/), licensed [CC BY 4.0](https://open-meteo.com/en/license). The credit is shown under every result that used it and written into its exports. Online elevation is the Copernicus DEM GLO-90 surface model, so its licence notice is shown and exported beside the Open-Meteo credit:

> Elevation: produced using Copernicus WorldDEM™-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM™-90.

Terrain from a raster of your own credits neither. ECCC radar is used only inside Canada; outside it a result says "Not covered" and no radar value is shown or stored.

## Requirements

Install from Plugins → Manage and Install Plugins. No extra Python setup.

QGIS 4.0–4.99 (validated against QGIS 4.2.2 / Qt 6.11.1 / Python 3.12). Since 2.0.0 everything Velorona needs ships inside the plugin, in its `_vendor/` folder:
`aei-link-clearance` 0.4.0, `aei-microwave-link-exposure` 0.3.2, `aei-geo-features` 0.1.6, `aei-history-contract` 0.2.1 (local history), `skyfield` 1.55, `jplephem` 2.24,
`sgp4` 2.27 (pure-Python build) and `certifi` (used only if QGIS's Python has none). Versions and SHA-256 hashes are pinned in [`tools/vendor.lock`](tools/vendor.lock); licences are
listed in [`THIRD_PARTY_LICENSES`](THIRD_PARTY_LICENSES). The ZIP contains no compiled code.

Licence: Velorona's own code is GPL-2.0-or-later ([`LICENSE`](LICENSE)). Because the ZIP bundles Apache-2.0 libraries, which are compatible with GPL-3.0 but not GPL-2.0, the plugin ZIP as a whole is distributed under GPL-3.0-or-later ([`LICENSE-GPL-3.0.txt`](LICENSE-GPL-3.0.txt)).

numpy is not bundled (it is compiled); it comes from QGIS's own Python, and every QGIS installation includes it. If it is missing, Velorona says so.
pandas is not needed (since 2.0.3).

The bundled copies are loaded first, so a different version installed in QGIS's Python (for example one you installed with pip for Velorona 1.x) is not used; you can leave
it or remove it. The QGIS log (View → Panels → Log Messages, tab *Velorona*) lists each library, its version and whether the bundled copy is in use.

The ISED Fixed Service and SatNOGS snapshots the Explore step needs are
bundled in `data/` — no extra download or configuration. The USA data pack is
not bundled (see Data sources).

Ground-station data: [SatNOGS Network](https://network.satnogs.org/) (SatNOGS / Libre Space Foundation), licensed
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); modified by AID Edge Inc. (fields selected and renamed, e-mail
addresses removed). This licence covers that dataset only, not the plugin's code. Details: `data/satnogs_snapshot.LICENSE.txt`.

## Dark workspace

Velorona's dock inherits the QGIS palette and hard-codes no background
colours, so it follows whatever application theme you choose. To match the
CARTO Dark Matter basemap, set QGIS itself to a dark theme:

Settings → Options → General → **UI Theme → Night Mapping**, then restart
QGIS. Velorona does not change this setting for you — it is a global QGIS
preference that affects every plugin and project.

## Install

Velorona is published in the **QGIS Plugin Repository** ([plugins.qgis.org/plugins/velorona](https://plugins.qgis.org/plugins/velorona/)) and as a ZIP on [GitHub Releases](https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/releases). In QGIS: **Plugins → Manage and Install Plugins**, search for *Velorona* and install; or download the ZIP from GitHub and use **Install from ZIP**. That is all: no Python Console, no pip.

**Upgrading from 1.x:** install 2.1.1 over it as usual, then restart QGIS once so the bundled libraries are used. Your local history and QGIS settings are kept.

## Latest QGIS release

**2.1.1** — from the [QGIS Plugin Repository](https://plugins.qgis.org/plugins/velorona/) (Plugin Manager, or [download the ZIP](https://plugins.qgis.org/plugins/velorona/version/2.1.1/download/)). The newest ZIP attached to [GitHub Releases](https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/releases) is [2.0.4](https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/releases/tag/v2.0.4).

## Version history

### What's new in 2.x

**2.1.1** — Weather exposure bands use the unrounded ratio.

**2.1.0** — Same terrain decision rules as Velorona Map: no verdict without antenna heights, terrain sampled about every 200 m (50 to 500 points), record antenna heights used, US data from a local pack, a local DEM for batches, and a weather verdict only from a current rain reading. Some links show a different verdict or obstruction location than in 2.0.4.

**2.0.4** — Zero findings on the plugins.qgis.org scan (Bandit and flake8): code-style fixes in Velorona and in the bundled libraries ([PATCHES.md](PATCHES.md)). No behaviour change.

**2.0.3** — **No extra Python setup on any platform.** pandas is no longer needed (bundled `aei-geo-features` 0.1.6), so QGIS on Linux and OSGeo4W network installs work without `python3-pandas`.

**2.0.2** — Passes the plugins.qgis.org security scan: the bundled libraries no longer ship code Velorona never runs (their test suites and tools), a few lines in them are rewritten (listed in [PATCHES.md](PATCHES.md)), and start-up writes any ignored error to the QGIS log. Includes 2.0.1, which was released on GitHub only.

**2.0.1** — Heights from your own layer are now labelled Assumed, not Observed (same rule as Velorona Map). The batch reads Velorona Map's link_template.csv directly, with each row's own link_id and frequency. The licence of the ZIP is stated consistently as GPL-3.0-or-later.

**2.0.0** — **One-click install.** The AEI libraries, skyfield and their pure-Python dependencies now ship inside the plugin, so installing from the Plugin Manager is all it takes: no Python Console, no pip. Local history works out of the box. Messages no longer ask you to run pip, the QGIS log shows which library copies are in use, and plugin tags make Velorona easier to find. Analyses, thresholds, statuses, wording, exports and data are unchanged.

**1.1.12** — Accepts the AEI libraries' 2026-11 security releases.

**1.1.11** — Elevation from a raster of your own (or online); **local history** and "What changed"; analyses run in the background; guide links and shared message IDs; data credits (Open-Meteo, Copernicus DEM); menu **Get updates**; **ECCC radar only inside Canada** ("Not covered" elsewhere, never shown or stored); requires `aei-link-clearance` 0.3.x.

**1.1.10** — Terrain-clearance **batch** (Processing algorithm and menu action, cancellable, one row per link); **USA data on by default** with overview count bubbles when zoomed out and detailed sites, links and clusters that load automatically as you pan; selection and layer-lifecycle fixes (stale selection after a reload, removed layers, Records highlight, active layer); **CSV formula-injection protection**; clearer provenance wording in Details; imagery group renamed *USA Aerial Imagery & Topo (USGS)*. No change to terrain or weather calculations, thresholds, statuses, Canada data or the satellite engine.

Earlier releases: 1.1.9 field readability and stated data status; 1.1.8 satellite data path; 1.1.7 UI polish (also carries the 1.1.6 guided USA data setup); 1.1.5 corrected earth curvature, ITU-R P.838-3 rain model, five-level status contract, Observed/Assumed provenance, Canadian antenna heights and first USA support; 1.1.4 operational output (Summary / Details / Evidence, Ask, Excel). Full details: [CHANGELOG.md](CHANGELOG.md) and the [release pages](https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/releases).

## Status

Version 2.1.1, for QGIS 4.x. Automated tests run headless on QGIS 4.2.2. Velorona is decision support for operational analysis, not a field measurement and not an outage prediction.
