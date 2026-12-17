# United States data in Velorona for QGIS

Status: **first release; not validated.** Parity with Velorona Map is demonstrated on 23 frozen US fixtures (decision statuses, evidence, provenance, NO DATA), which shows the two products decide the same way from the same input. It is not a validation of the physics, of the FCC data, or of any operational outcome, and no severity rate is claimed for US links.

## What you see on the map
The base map and the optional USGS aerial imagery / topographic layers are basemap imagery: pictures of the ground, not Velorona data. The USA **infrastructure** is separate Velorona layers: *Fixed Service sites (USA)* (drawn as subtle clusters like Canada's), *Fixed Service links (USA)*, and, when the view is too large for records, *USA overview (counts, not records)* — count bubbles that are not individual records and cannot be selected.

## Source
U.S. Federal Communications Commission, Universal Licensing System (ULS) public access database, microwave services (`l_micro`). The data is a public record; it is **licensee-reported record data, not a field measurement**. Attribution used on the layer and in exports (from the pack's own metadata): *"Source: U.S. Federal Communications Commission, Universal Licensing System (ULS) public access database, microwave services (l_micro). Data as published; not endorsed by the FCC."* The source-file date and the pack-build date are shown with it.

## Getting the data in (a local pack)
The plugin's default source, `https://map.velorona.ai/data/us/`, is served only to browsers signed in on map.velorona.ai. **The plugin has no sign-in**, so it answers HTTP 401 and Velorona shows a warning. Use the US data pack instead. It needs **no account and no access to any private repository**.

### The pack this guide was checked against
FCC source file dated **2026-12-13**, pack built 2026-12-16 (builder 1.1.0): **250,326 links, 147,735 sites** in 1,123 one-degree tiles, about 15 MB of files. 1,387 links had an expiry date before 2026-12-16 while the file still marked the licence Active; 1,609 links lack an antenna height at one or both ends. A later pack will have other figures: its own `README.txt` states them.

### Install the pack
1. The pack is distributed as a release attachment on the plugin's public GitHub Releases page, https://github.com/AIDEdgeInc-Lab/velorona-qgis-plugin/releases. Download the file named `velorona-us-fcc-pack-<FCC file date>.zip` and its `SHA256SUMS`. If no release there lists such a file, the pack has not been published yet. It is not inside the plugin ZIP and the Plugin Manager does not download it.
2. Check the download: `shasum -a 256 -c SHA256SUMS` (macOS, Linux) or `Get-FileHash <zip>` (Windows) and compare.
3. Unzip into a **new** folder. Do not unzip over an older pack.
4. In QGIS: **Explore: USA Data Setup… → Choose a folder…** and pick the `us` folder. Keep `us-overview.json` next to it.
5. Wait for **Ready** (it shows the link count and the FCC source file date), then **Use this data**.

### Which date is the data
The pack is a snapshot of one FCC file. Its date is in the pack's `README.txt`, in the setup window, on the layer and in every export. It does not update itself.

### Upgrading the plugin
Upgrade Velorona in the QGIS Plugin Manager (or install the new ZIP over the old one) and restart QGIS. A pack folder and a saved project's pack setting are kept; no new pack is needed. Version 2.1.1 reads this pack too, but logs an error while loading it and can keep showing a previous link's result after a Velorona layer is deleted or the project changes: use 2.1.2.

### Replacing a pack
Unzip the new pack into a new folder and choose it in USA Data Setup. A saved QGIS project keeps its own folder until you do that and save the project again. If the folder is moved or deleted, Velorona says so and loads no other source. Stored history is kept under the public reference (call sign and number); within AID Edge's published packs a reference is not reused for a different path.

### Licence records, not operation
A pack lists licences the FCC file marks Active. Licence status, expiry date and review flags describe the record; they do not show whether a link is operating. Check the current record in the FCC Universal Licensing System before relying on a link.

With a working source, in a Velorona project (after **Explore: Load Public Data**), pan or zoom to the United States:
* **Zoomed out** (a view too large to draw records): the **USA overview**, a few pale count bubbles, if `us-overview.json` is next to the pack folder. They are presence, not records: not selectable and not listed in Records.
* **Zoomed in** (the pack's budget: at most 36 one-degree tiles / 20,000 links, roughly a state-sized window): the USA **links and sites** of that view are loaded automatically, the sites drawn as the same subtle clusters as Canada's, and the overview disappears. A view inside tiles already loaded reads nothing. The Records table lists the USA datasets; a USA site or link can be selected and analysed like a Canadian one.
* Only the tiles under the view you look at are read. Nothing is read in a QGIS project that has no Velorona layers, or while every USA layer is switched off. A broken or unreachable pack is a quiet note in Records (retried after a minute); a sign-in refusal also shows a warning in the message bar.

**Explore: USA Data Setup…** (optional) changes where the data comes from or turns it off:
1. **Use Velorona's online USA data** — the default; currently answers "sign-in required" (see above).
2. **Choose a folder…** — a USA data pack on your computer: one folder that directly contains `index.json` and `tiles/` (about 15 MB); an overview file `us-overview.json` next to that folder, if present, is used for the zoomed-out counts. If you pick the folder above it, Velorona finds the pack inside when there is exactly one.
3. **A web address (https)** — the address that serves `index.json`.
4. **Forget the saved setting** returns to the online default; **Turn USA data off** saves `off` in the project (the environment variable `VELORONA_USA_PACK=off` does the same) and nothing is then loaded automatically (an explicit Load USA Links in View reopens this window).
The window checks the data (index plus one real tile) and shows **Ready** with the link count and source date from the data itself, or **Problem** with what to do (folder not found, `index.json` missing, incomplete or damaged data, a data version this release does not understand, address unreachable). **Use this data** is enabled only after a successful check; **Cancel** changes nothing. The setting is saved in the QGIS project (never in your global QGIS settings); the environment variable `VELORONA_USA_PACK` is the fallback.
**Explore: Load USA Links in View** still loads the current view on demand and shows the USA links in Records. The index's own counts are checked first: more than 20,000 links or 36 tiles is refused ("zoom in"). Links that cross a tile edge appear once.
A `.json` source (an older regional-extract file, set through the environment variable or a project that already uses it) is still read; its raw FCC antenna-height values are ignored (see below).

## What is analysed, and what is assumed
* **Frequency** — highest of the record's frequencies, in MHz ÷ 1000 → GHz. Observed while unchanged; Assumed once you change it.
* **Antenna heights** — the FCC "Height to Center RAAT" value from USA pack builder 1.1.0, **Observed**, licensee-reported. The FCC definitions state neither unit nor reference; metres above ground is inferred from the data, and the source text says so (Map `parity/contract/HEIGHTS_CONTRACT.md` section 2). Without a record height you enter one (Assumed); none is assumed.
* **Polarization, fade margin** — Assumed (not published by the FCC).
* **Weather** — Open-Meteo model values at the two endpoints only (the higher rain rate is used; nothing is integrated along the path; Velorona Map also screens mid-path rain). The ECCC station/radar cross-check covers Canada only; for US links it reports "Not determined". A highest frequency below 1 GHz is outside the rain model's range: **weather NO DATA** (13,055 of 250,326 links, 5.22 %, in the 2026-12-13 pack); terrain is still decided.
* **Terrain** — Open-Meteo elevation (Copernicus GLO-90, a 90 m surface model). A rate-limited or failed lookup is reported as unavailable elevation (NO DATA with the reason), never as a status.
* **Site A / Site B** follow the pack's ordering, not a transmit / receive role.

## Limits
* Only licences with status A are in the pack; flags on a record are review hints, not policy; some records are plainly wrong (e.g. a 7,577 km path) and are shown.
* Packs built before builder 1.1.0 carry no antenna heights; no pack carries gains, azimuths or power.
* The coordinate datum is not stated by the FCC definitions document (NAD83 is the FCC filing convention): treated as WGS84 degrees, an effect far below the 90 m terrain model's resolution (INFERRED, not measured).
* The Operator (licensee) filter covers the Canadian layers only; US layers can be searched in the Records table. The "shared endpoint" context lists only links in the currently loaded view.
