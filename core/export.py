"""Evidence export -- canonical long-format table (one row per evidence
item): Evidence | Type | Source | Observation-Input | Calculated result |
Interpretation, Type in {Observed, Model-derived, Calculated, Inferred, Assumed, Reference data (DEM)}. Elevation is Reference data (DEM), never Observed. Observed is
a measurement (station, radar-as-estimated is typed Observed with its estimate
note); Model-derived is a weather-model value such as Open-Meteo. Every value
comes from the existing engine result objects (aei_link_clearance /
aei_mw_exposure), unmodified -- this module only serializes what's
already there. See docs/EVIDENCE_EXPORT_AUDIT.md in the source repository for the gap analysis
this structure closes.

Single-feature (site/link) exports stay their own simpler shape --
raw records, not analysis results, so O/C/I framing doesn't apply the
same way; unchanged from the previous pass.

Satellite-earth-space results are excluded, same judgment call already
made in space.js (a computed geometry snapshot at one instant, not a raw
record or a link result with a stable identity to export)."""

from __future__ import annotations

import io
from datetime import datetime, timezone

from . import attribution, csvsafe, eccc_coverage, elevation_source
from .evidence_record import identity_lines, source_lines
from .presentation import freshness
from .presentation.registry import REFERENCE as REFERENCE_DEM
from .record_source import frequency_origin, record_labels
from .presentation.edges import edge_text, pair_text
from .presentation.terrain import RATIO_EDGES, outcome_note, ratio_meaning, ratio_value, terrain_explanation, terrain_status
from .presentation.weather import weather_status
from . import weather_freshness

EVIDENCE_HEADER = ["Evidence", "Type", "Source", "Observation-Input", "Calculated result", "Interpretation"]

NOT_DETERMINED = "Not determined"


class NotExportable(Exception):
    pass



def _elevation_source_text(result) -> str:
    """The evidence source for the ground-elevation row: the online wording (unchanged) or the raster the user chose."""
    if elevation_source.is_online(result):
        return "aei_link_clearance (Open-Meteo Elevation API, Copernicus DEM GLO-90, 90m surface model)"
    return f"aei_link_clearance ({elevation_source.source_of(result)}; values taken as metres; surface/bare-earth model and vertical datum not known to Velorona)"

def _credit(result) -> list:
    """The data credit (core/attribution.py: Open-Meteo CC BY 4.0, Copernicus DEM notice) when the result used that data."""
    line = attribution.text(attribution.credit_parts(result))
    return [f"Data credit: {line}"] if line else []


RULE_BASED_NOTE = "Type 'Inferred' (an interpretation, never a measurement) is shown on screen and in Excel as 'Rule-based'."


def _preamble(lines: list[str]) -> str:
    return "".join(f"# {line}\n" for line in lines) + "#\n"


def _evidence_row(evidence: str, type_: str, source: str = "", observation_input="", calculated_result="", interpretation: str = "") -> list:
    return [evidence, type_, source or "", observation_input if observation_input not in (None, "") else "",
            calculated_result if calculated_result not in (None, "") else "", interpretation or ""]


# entriesToCsv()'s exact header (app.js) -- same column order for a
# single-feature drawer export as for the Map's own selection/results-panel
# export. Raw records, not analysis results -- kept in this simpler shape.
_FEATURE_CSV_HEADER = [
    "Name / Licensee", "Record ID / Authorization", "Call Sign", "Frequency (MHz)",
    "Site / Link", "Feature Type", "Latitude", "Longitude", "Province", "Source", "Retrieved / Generated",
]


def feature_to_csv(attrs: dict, latitude: float, longitude: float) -> str:
    """Single 'site' feature (tower/cellular/fixed-site/satellite/ground-station)
    -- same row shape as entriesToCsvRow()'s generic (non-link) branch."""
    preamble = _preamble([
        "Velorona QGIS export",
        f"Record: {attrs.get('name') or attrs.get('licensee') or 'site'}",
        *source_lines(attrs),
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
    ])
    buf = io.StringIO()
    buf.write(preamble)
    writer = csvsafe.writer(buf)
    writer.writerow(_FEATURE_CSV_HEADER)
    writer.writerow([
        attrs.get("name") or attrs.get("licensee"), attrs.get("record_id"),
        attrs.get("call_signs") or attrs.get("radio_call_sign"), attrs.get("frequencies_mhz"),
        "Site", attrs.get("feature_type"), latitude, longitude,
        attrs.get("province"), attrs.get("source"), attrs.get("retrieved_at") or attrs.get("coverage"),
    ])
    return buf.getvalue()


def link_feature_to_csv(attrs: dict, site_a_point, site_b_point) -> str:
    """Single 'link' feature (fixed-service link) -- same row shape as
    entriesToCsvRow()'s link branch."""
    preamble = _preamble([
        "Velorona QGIS export",
        f"Record: {attrs.get('authorization_number') or 'link'}",
        *source_lines(attrs),
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
    ])
    buf = io.StringIO()
    buf.write(preamble)
    writer = csvsafe.writer(buf)
    writer.writerow(_FEATURE_CSV_HEADER)
    writer.writerow([
        attrs.get("licensee"), attrs.get("authorization_number"), "", attrs.get("frequencies_mhz"),
        "Link", "Fixed Service link", site_a_point[0], site_a_point[1],
        "", attrs.get("source"), attrs.get("coverage"),
    ])
    return buf.getvalue()


def _exact(value) -> str:
    """An input value reproduced exactly, not rounded.

    Precision is set by whoever produced the number. Lat/lon already follow
    this rule with ``:.5f`` because ISED publishes 5 decimal places of
    degrees; this is the same principle for the quantities whose precision is
    not fixed in advance:

      operator-keyed   ParamDialog accepts 2 decimals, so 7.25 GHz, 30.5 m and
                       32.5 dB must come back identical -- the operator can
                       check these against what they typed, and a file that
                       gets them wrong is not trusted on anything else
      ISED-derived     frequencies carry up to 5 decimal places in MHz
                       (959.9375 MHz = 0.9599375 GHz -- 7 in GHz)
      engine default   a declared constant, not an estimate

    Shortest round-trip rather than a wide fixed format: it cannot truncate,
    and it does not render an ordinary 18 GHz as 18.00000000. Calculated
    values do NOT use this -- their precision is justified by the method and
    by their coarsest input, and they stay explicitly rounded.
    """
    return repr(float(value))


def _fmt_extent(extent) -> str:
    """WGS84 bounding box as minlon,minlat,maxlon,maxlat -- the same axis order
    QGIS reports and the Web Map's export writes, so the two agree."""
    if not extent:
        return NOT_DETERMINED + " -- the selected records carry no usable geometry"
    return ", ".join(f"{value:.5f}" for value in extent)


# A regional selection can span dozens of licensees (46 on a 1,455-link
# Golden Horseshoe selection), and one preamble line carrying all of them is
# unreadable in a CSV header. The names are truncated to a budget; the COUNT on
# the line above is never truncated, so the real figure is always present and
# the omission is presentational only, never a loss of the number.
LICENSEE_PREVIEW_ITEMS = 12
LICENSEE_PREVIEW_CHARS = 400


def _licensee_preview(licensees) -> str:
    """Licensee names up to a readable budget, then an explicit remainder."""
    shown, used = [], 0
    for name in licensees:
        if len(shown) >= LICENSEE_PREVIEW_ITEMS or used + len(name) > LICENSEE_PREVIEW_CHARS:
            break
        shown.append(name)
        used += len(name) + 3  # the " | " separator
    remaining = len(licensees) - len(shown)
    if not shown:  # a single pathologically long name still has to say something
        return f"... {remaining:,} licensee(s), all names too long to list here"
    text = " | ".join(shown)
    return text + (f" ... and {remaining:,} more" if remaining else "")


def selection_summary_to_csv(result) -> str:
    """A multi-record selection: one row per selected public record.

    Raw records, not an analysis result, so this keeps the wide record shape
    that feature_to_csv()/link_feature_to_csv() already use rather than the
    Observed/Calculated/Inferred long format. That is the same judgment call
    already documented at the top of this module, and it is the honest one
    here: nothing in a selection is inferred, so an O/C/I table would carry a
    structurally empty Inferred column and read as though an analysis had run
    and found nothing to infer. Nothing was run.

    The columns are the Records table's own curated columns via
    records_table.display_row(), so a record reads identically in the table and
    in the exported file -- no third representation to reconcile.

    Everything that narrowed the selection goes in the preamble, so the file
    can answer "is this every record, or the ones you picked?" on its own.
    """
    count = result.count or 0
    scanned = result.scanned or 0
    partial = scanned < count

    licensee_filter = (result.licensee_filter or "").strip()
    lines = [
        "Velorona QGIS export -- multi-record selection",
        f"Selection: {count:,} {result.kind_label}",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        f"Licensee filter: {licensee_filter or 'None -- all licensees'}",
        f"Records selected: {count:,}",
    ]

    # The aggregates below are computed over the scanned subset, not
    # necessarily over every selected record. Say so rather than letting the
    # numbers imply a completeness they do not have.
    if partial:
        lines.append(
            f"Records scanned for the aggregates below: {scanned:,} "
            f"-- the remaining {count - scanned:,} were not read, so the "
            f"licensee, frequency and extent lines describe the scanned subset only")
    else:
        lines.append(f"Records scanned for the aggregates below: {scanned:,} (all of them)")

    if result.licensees:
        lines.append(f"Distinct licensees: {len(result.licensees):,}")
        lines.append("Licensees: " + _licensee_preview(result.licensees))
    else:
        lines.append("Distinct licensees: " + NOT_DETERMINED
                     + " -- the selected records carry no licensee field")

    if result.frequency_range:
        low, high = result.frequency_range
        # Printed at full float precision, not rounded: ISED publishes
        # frequencies to 4 decimal places (959.9375 MHz and the like) and a
        # %g-style 6-significant-figure format silently drops the last digit.
        lines.append(f"Published frequency range: {low} - {high} MHz")
    else:
        lines.append("Published frequency range: " + NOT_DETERMINED
                     + " -- no published frequency on the selected records")

    lines.append("Selection extent (WGS84 minlon, minlat, maxlon, maxlat): "
                 + _fmt_extent(result.extent_wgs84))
    lines.append("Evidence typing: not applicable -- these are raw public records as "
                 "selected, not an analysis result. No weather was fetched, no "
                 "per-record analysis was run, and nothing here is inferred.")

    rows = result.rows or []
    if not rows and count:
        lines.append(
            f"Per-record listing: {NOT_DETERMINED} -- the selection exceeds the "
            f"{result.listing_limit:,}-record export limit, so no rows were captured. "
            f"Narrow the selection to {result.listing_limit:,} records or fewer to "
            f"include them.")

    buf = io.StringIO()
    buf.write(_preamble(lines))
    writer = csvsafe.writer(buf)
    if result.columns:
        writer.writerow(result.columns)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def result_to_csv(result) -> str:
    if result.kind == "terrestrial":
        return _terrestrial_to_csv(result)
    if result.kind == "microwave-exposure":
        return _microwave_to_csv(result)
    if result.kind == "link-investigation":
        return _link_investigation_to_csv(result)
    if result.kind == "selection-summary":
        return selection_summary_to_csv(result)
    if result.kind == "link":
        return link_feature_to_csv(result.data, result.site_a_point, result.site_b_point)
    if result.kind in ("site", "satellite", "ground-station"):
        return feature_to_csv(result.data, result.latitude, result.longitude)
    raise NotExportable(
        "Satellite / Earth-Space analysis results are a computed geometry snapshot at one "
        "instant, not a raw record -- excluded from export, same as Velorona Map's web app."
    )


def _ratio_note(r) -> str:
    """The ratio with its meaning; the bare number alone is not interpretable."""
    return f"{ratio_value(r)} the required minimum. {ratio_meaning(r)}."


def _attenuation_text(e) -> str:
    from .presentation.bands import db_below_text, exact_attenuation_db
    return f"{db_below_text(exact_attenuation_db(e), e.link.fade_margin_db)} dB"


def _exposure_text(e) -> str:
    """Exposure ratio with its baseline and the dB it stands for."""
    from .presentation.bands import db_below_text, exact_attenuation_db, exact_ratio, ratio_pct_text
    return (f"{ratio_pct_text(exact_ratio(e))}% of the fade margin "
            f"({db_below_text(exact_attenuation_db(e), e.link.fade_margin_db)} dB of {_exact(e.link.fade_margin_db)} dB)")


def result_to_xlsx(result) -> bytes:
    """The operational workbook for a terrain / weather / link result. Its
    EVIDENCE sheet is read back from result_to_csv(), so the two exports share
    one source of rows."""
    from .presentation.workbook import build_workbook, context_for
    if context_for(result) is None:
        raise NotExportable(
            "An Excel workbook is available for terrain clearance, weather exposure and Fixed Service link "
            "results. Single records and selections export as CSV; satellite geometry is not exported.")
    with csvsafe.disabled():          # the workbook stores plain strings, never formulas: no apostrophes in its EVIDENCE sheet
        evidence_csv = result_to_csv(result)
    return build_workbook(result, evidence_csv)


def _terrain_height_row(result, which, label, height_m, from_feature) -> list:
    """Antenna height typed by its origin: the record's own value (Observed, with the record's source text), a feature attribute (Observed), or
    the user's value (Assumed)."""
    origins = getattr(result, "height_origins", None)
    if origins:
        kind, source = origins[which]
        return _evidence_row(label, kind, source, observation_input=f"{_exact(height_m)} m")
    return _evidence_row(label, "Observed" if from_feature else "Assumed",
                         "Feature attribute" if from_feature else "User-provided (entered by you in the analysis dialog)",
                         observation_input=f"{_exact(height_m)} m")


def _terrain_frequency_row(result, r) -> list:
    """Frequency typed by its ORIGIN. A terrain analysis started from a link record carries the origin (core/record_source.py); the two-site
    flow does not, and its frequency is the user's (Assumed) -- never Observed."""
    origin = getattr(result, "frequency_origin", None) or frequency_origin(None, "", r.frequency_ghz)
    kind, source = origin
    return _evidence_row("Frequency", kind, source, observation_input=f"{_exact(r.frequency_ghz)} GHz",
                         interpretation="" if kind == "Observed" else
                         "Assumed: not observed from a source." if source.startswith("Default ") else "Assumed / user-provided: not observed from a source.")


def _terrestrial_to_csv(result) -> str:
    r = result.result
    site_a_pt = r.profile[0] if r.profile else None
    site_b_pt = r.profile[-1] if r.profile else None

    preamble = _preamble([
        "Velorona QGIS -- Terrestrial Path Clearance export",
        f"Link: {result.site_a_name} <-> {result.site_b_name}",
        "Calculated via aei_link_clearance (ITU-R P.530 Fresnel-zone / earth-curvature terrain clearance), unmodified.",
        *identity_lines(decision=True),
        *source_lines(getattr(result, "record", None)),
        *_credit(result),
        RULE_BASED_NOTE,
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
    ])
    buf = io.StringIO()
    buf.write(preamble)
    writer = csvsafe.writer(buf)
    writer.writerow(EVIDENCE_HEADER)

    rows = [
        _evidence_row(f"Site A location ({result.site_a_name})", "Observed", result.site_a_source,
                      observation_input=(f"{site_a_pt.latitude:.5f}, {site_a_pt.longitude:.5f}" if site_a_pt else NOT_DETERMINED)),
        _evidence_row(f"Site B location ({result.site_b_name})", "Observed", result.site_b_source,
                      observation_input=(f"{site_b_pt.latitude:.5f}, {site_b_pt.longitude:.5f}" if site_b_pt else NOT_DETERMINED)),
        _terrain_height_row(result, "a", "Site A antenna height", result.site_a_height_m, result.site_a_height_from_feature),
        _terrain_height_row(result, "b", "Site B antenna height", result.site_b_height_m, result.site_b_height_from_feature),
        _terrain_frequency_row(result, r),
        _evidence_row("Ground elevation profile", REFERENCE_DEM, _elevation_source_text(result),
                      observation_input=f"{len(r.profile)} samples along path"),
        _evidence_row("Path distance", "Calculated", "aei_link_clearance (haversine)",
                      calculated_result=f"{r.distance_km:.3f} km"),
        _evidence_row("Bearing", "Calculated", "aei_link_clearance",
                      calculated_result=f"{r.bearing_deg:.1f}°"),
        _evidence_row("First Fresnel radius (critical point)", "Calculated", "aei_link_clearance (ITU-R P.530 Fresnel-zone geometry)",
                      calculated_result=f"{r.first_fresnel_radius_m:.2f} m"),
        _evidence_row("Required clearance (critical point)", "Calculated", "aei_link_clearance (60% of first Fresnel zone)",
                      calculated_result=f"{pair_text(r.terrain_clearance_m, r.required_clearance_m, 2)[1]} m"),
        _evidence_row("Terrain clearance (critical point)", "Calculated", "aei_link_clearance (earth-curvature-adjusted)",
                      calculated_result=f"{pair_text(r.terrain_clearance_m, r.required_clearance_m, 2)[0]} m"),
        _evidence_row(
            "Obstruction distance from Site A", "Calculated", "aei_link_clearance",
            calculated_result=(f"{r.obstruction_distance_km:.3f} km" if r.obstruction_distance_km is not None else ""),
            interpretation=("" if r.obstruction_distance_km is not None else "Not applicable -- link is not obstructed"),
        ),
        _evidence_row("Clearance ratio", "Calculated", "aei_link_clearance (terrain clearance / required clearance)",
                      calculated_result=edge_text(r.clearance_ratio, RATIO_EDGES, 3), interpretation=_ratio_note(r)),
        _evidence_row("Line-of-sight status", "Inferred", "aei_link_clearance",
                      interpretation=("NEAR THRESHOLD" if r.near_threshold else r.los_status.upper())),
        _evidence_row("Terrain status", "Inferred", "Canonical status model (clear below a provisional clearance ratio of 1.3 = WATCH; near threshold is a flag, not a status)",
                      interpretation=(lambda s: " ".join(filter(None, (s[0], outcome_note(result)))) + f" -- {s[1]}")(terrain_status(r))),
        _evidence_row("Explanation", "Inferred", "Velorona presentation of the aei_link_clearance result",
                      interpretation=terrain_explanation(r)),
    ]
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def _microwave_to_csv(result) -> str:
    e = result.exposure
    link = e.link
    att = e.attenuation

    preamble = _preamble([
        "Velorona QGIS -- Microwave Weather Exposure export",
        f"Link: {link.site_a.name} <-> {link.site_b.name}",
        "Evidence of weather, not a hardware diagnosis or an outage prediction. Calculated via aei_mw_exposure (ITU-R P.530 / P.838-3), unmodified.",
        *([result.withheld] if getattr(result, "withheld", None) else []),
        *identity_lines(decision=False, weather=True),
        *_credit(result),
        RULE_BASED_NOTE,
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
    ])
    buf = io.StringIO()
    buf.write(preamble)
    writer = csvsafe.writer(buf)
    writer.writerow(EVIDENCE_HEADER)

    rows = [
        _reading_row(result),
        _evidence_row("Rain rate used", "Model-derived", f"Open-Meteo weather model ({e.source_site_id})",
                      observation_input=f"{e.rain_rate_mm_h:.1f} mm/h ({_rain_freshness(result, e)})",
                      interpretation=_rain_note(e, getattr(result, "precipitation", {}))),
        *_precip_rows((getattr(result, "precipitation", None) or {}).get(e.source_site_id)),
        _evidence_row("Fade margin (link spec)", "Assumed", "User, via analysis dialog (not sourced from license data)",
                      observation_input=f"{_exact(link.fade_margin_db)} dB", interpretation="Assumed / user-provided: supplied by the user, not observed from a source."),
        _evidence_row("Frequency / polarization", "Assumed", "User, via analysis dialog (not sourced from license data)",
                      observation_input=f"{_exact(link.frequency_ghz)} GHz, {link.polarization}", interpretation="Assumed / user-provided: supplied by the user, not observed from a source."),
        _evidence_row("Estimated rain attenuation", "Calculated", f"aei_mw_exposure ({att.method})",
                      observation_input=f"{e.rain_rate_mm_h:.1f} mm/h, {_exact(link.frequency_ghz)} GHz, {link.polarization}, {link.length_km:.2f} km",
                      calculated_result=_attenuation_text(e), interpretation=att.assumption),
        _evidence_row("Exposure ratio", "Calculated", "aei_mw_exposure (estimated attenuation / fade margin)",
                      calculated_result=_exposure_text(e)),  # 0.1%: at :.0f,
                      # 99.6% and 100.4% both printed 100%, erasing which side of
                      # the fade margin the link sits on -- the one thing this row says
        _evidence_row("Severity", "Inferred", "aei_mw_exposure", interpretation=_severity_text(result, e)),
        _evidence_row("Weather status", "Inferred", "Canonical status model (CRITICAL when estimated attenuation >= fade margin)",
                      interpretation=_weather_status_text(result, e)),
        _evidence_row("Hardware condition", "Inferred", "", interpretation=f"{NOT_DETERMINED} -- no hardware telemetry input to this analysis."),
    ]

    rows.extend(_representativeness_rows(result.representativeness, getattr(result, "precipitation", {})))

    for row in rows:
        writer.writerow(row)
    return buf.getvalue()



def _reading_row(mw) -> list:
    return _evidence_row("Weather reading time", "Model-derived", "Open-Meteo weather model",
                         calculated_result=weather_freshness.reading_shown(getattr(mw, "reading_utc", None)), interpretation=weather_freshness.SHOWN_NOTE)


def _severity_text(mw, e) -> str:
    withheld = getattr(mw, "withheld", None)
    return f"{NOT_DETERMINED} -- {withheld}" if withheld else f"{e.severity.upper()} -- {e.operational_note}"


def _weather_status_text(mw, e) -> str:
    status, reason, _answer = weather_status(e, getattr(mw, "withheld", None))
    return f"{status} -- {reason}"


def _rain_freshness(result, e) -> str:
    """The freshness line for the model rain rate behind exposure ``e``; ``result`` is a microwave result or a link investigation wrapping one."""
    rep = getattr(result, "representativeness", None)
    if rep is None:
        rep = getattr(getattr(result, "exposure", None), "representativeness", None)
    return freshness.for_site(rep, e.source_site_id)

def _precip_note(p) -> str:
    """What the model precipitation value is, and what was left out of it."""
    if p is None:
        return ""
    note = f"Liquid rain only ({p.basis}); class {p.precip_class}."
    if p.has_frozen:
        note += (f" Not counted as rain: frozen precipitation (about {p.frozen_mm:.2f} mm water equivalent"
                 + (f", snowfall {p.snowfall_cm:.2f} cm" if p.snowfall_cm else "") + "). Shown as a separate signal; it does not change the status.")
    if p.has_freezing:
        note += f" Freezing precipitation is reported (WMO code {p.weather_code}); it is not quantified by the rain model and is not counted as rain."
    return note


def _precip_rows(p) -> list:
    """Evidence rows for the precipitation class and the mm -> mm/h conversion (empty when no typed precipitation is available)."""
    if p is None:
        return []

    def f(v, d=2):
        return NOT_DETERMINED if v is None else f"{v:.{d}f}"
    return [
        _evidence_row("Precipitation class", "Inferred", "Open-Meteo rain / showers / snowfall fields and WMO weather_code",
                      observation_input=f"rain {f(p.rain_mm)} mm, showers {f(p.showers_mm)} mm, snowfall {f(p.snowfall_cm)} cm, weather_code {p.weather_code if p.weather_code is not None else NOT_DETERMINED}",
                      calculated_result=p.precip_class,
                      interpretation="Only rain and showers feed the rain-attenuation model. Snow, freezing and mixed precipitation are never counted as rain."),
        _evidence_row("Rain-rate conversion", "Calculated", "Open-Meteo reports millimetres accumulated over `interval` seconds",
                      observation_input=f"{p.liquid_mm:.2f} mm over {p.interval_s:.0f} s", calculated_result=f"{p.rate_mm_h:.2f} mm/h",
                      interpretation="rate = mm x 3600 / interval"),
    ]


def _rain_note(e, precipitation) -> str:
    p = (precipitation or {}).get(e.source_site_id)
    note = _precip_note(p)
    return (e.rain_rate_assumption + (" " + note if note else ""))


def _representativeness_rows(representativeness, precipitation=None) -> list:
    """Per-endpoint weather evidence rows, shared by the standalone microwave
    export and the Fixed Service link investigation export so the two cannot
    disagree about what the weather evidence said."""
    rows = []
    for rep in representativeness.values():
        site_label = rep.site.name
        station = rep.nearest_station
        if station is not None:
            precip = f"{station.rain_rate_mm_h:.1f} mm/h" if rep.station_reports_precipitation else NOT_DETERMINED
            rows.append(_evidence_row(f"Nearest ECCC station ({site_label})", "Observed", station.source,
                                       observation_input=station.timestamp))
            rows.append(_evidence_row(f"Station precipitation ({site_label})", "Observed", station.source,
                                       observation_input=precip,
                                       interpretation=("" if rep.station_reports_precipitation else "Station does not publish a precipitation reading")))
            rows.append(_evidence_row(f"Station distance ({site_label})", "Calculated", "aei_mw_exposure (haversine)",
                                       calculated_result=f"{rep.station_distance_km:.1f} km"))
        else:
            rows.append(_evidence_row(f"Nearest ECCC station ({site_label})", "Observed", "ECCC SWOB-Realtime",
                                       observation_input=NOT_DETERMINED,
                                       interpretation="No station reported within the last 90 minutes within the search radius used here."))

        if rep.model_observation is not None:
            rows.append(_evidence_row(f"Model precipitation ({site_label})", "Model-derived",
                                       f"{rep.model_observation.source} (weather model, not a station measurement)",
                                       observation_input=f"{rep.model_observation.rain_rate_mm_h:.1f} mm/h ({freshness.model_line(rep.model_observation)})",
                                       interpretation=_precip_note((precipitation or {}).get(rep.site.id))))
        else:
            rows.append(_evidence_row(f"Model precipitation ({site_label})", "Model-derived", "Open-Meteo weather model",
                                       observation_input=NOT_DETERMINED))

        if rep.radar_observation is not None:
            rows.append(_evidence_row(f"Radar precipitation ({site_label})", "Observed", rep.radar_observation.source,
                                       observation_input=f"{rep.radar_observation.rain_rate_mm_h:.1f} mm/h (estimated, {rep.radar_observation.timestamp})"))
        elif not eccc_coverage.covers(rep.site.latitude, rep.site.longitude):
            rows.append(_evidence_row(f"Radar precipitation ({site_label})", "Observed", "ECCC Radar (RADAR_1KM_RRAI)",
                                       observation_input=NOT_DETERMINED, interpretation=eccc_coverage.NOT_COVERED))
        elif station is not None:
            rows.append(_evidence_row(f"Radar precipitation ({site_label})", "Observed", "ECCC Radar (RADAR_1KM_RRAI)",
                                       observation_input=NOT_DETERMINED,
                                       interpretation="Not available for this location/time."))

        if rep.precipitation_difference_mm_h is not None:
            rows.append(_evidence_row(f"Station vs. model difference ({site_label})", "Calculated", "aei_mw_exposure",
                                       calculated_result=f"{rep.precipitation_difference_mm_h:.1f} mm/h"))
        elif station is not None:
            rows.append(_evidence_row(f"Station vs. model difference ({site_label})", "Calculated", "aei_mw_exposure",
                                       calculated_result=NOT_DETERMINED, interpretation="Not calculable -- see representativeness note."))

        rows.append(_evidence_row(f"Weather representativeness ({site_label})", "Inferred", "aei_mw_exposure",
                                   interpretation=f"{rep.level.replace('_', ' ').upper()} -- {rep.note}"))
    return rows


def _link_investigation_to_csv(result) -> str:
    """Fixed Service link investigation: the record's own identity plus the
    same weather evidence the Results/Evidence panel showed. UI and export come
    from one analysis, so they cannot disagree; when weather could not be
    retrieved the limitation is exported rather than a substituted value."""
    entry = result.entry
    d = entry.data
    origins = result.param_origins or {}
    authorization = d.get("authorization_number") or d.get("id") or "Fixed Service link"
    labels = record_labels(d)
    source = d.get("source") or labels.extract

    preamble = _preamble([
        "Velorona QGIS -- Fixed Service link investigation export",
        f"Authorization: {authorization}",
        "Evidence of weather, not a hardware diagnosis or an outage prediction.",
        *identity_lines(decision=False, weather=True),
        *source_lines(d),
        *_credit(result),
        RULE_BASED_NOTE,
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
    ])
    buf = io.StringIO()
    buf.write(preamble)
    writer = csvsafe.writer(buf)
    writer.writerow(EVIDENCE_HEADER)

    a_lat, a_lon = entry.site_a_point or (None, None)
    b_lat, b_lon = entry.site_b_point or (None, None)
    rows = [
        _evidence_row("Authorization", "Observed", source, observation_input=authorization),
        _evidence_row("Licensee", "Observed", source, observation_input=d.get("licensee") or NOT_DETERMINED),
        _evidence_row("In-service date", "Observed", source, observation_input=d.get("in_service_date") or NOT_DETERMINED),
        _evidence_row("Published frequencies", "Observed", source,
                      observation_input=(f"{d.get('frequencies_mhz')} MHz" if d.get("frequencies_mhz") else NOT_DETERMINED)),
        _evidence_row("Site A location", "Observed", source,
                      observation_input=(f"{a_lat:.5f}, {a_lon:.5f}" if a_lat is not None else NOT_DETERMINED)),
        _evidence_row("Site B location", "Observed", source,
                      observation_input=(f"{b_lat:.5f}, {b_lon:.5f}" if b_lat is not None else NOT_DETERMINED)),
        _evidence_row("Link pairing", "Observed", source,
                      observation_input="Shared authorization number, two distinct coordinates",
                      interpretation="Not inferred from proximity or frequency."),
        _evidence_row("Coverage", "Observed", source, observation_input=d.get("coverage") or NOT_DETERMINED),
    ]

    if result.exposure is None:
        rows.append(_evidence_row(
            "Weather evidence", "Model-derived", "Open-Meteo weather model", observation_input=NOT_DETERMINED,
            interpretation=(result.weather_error or "Live weather services were unavailable for this link.")))
    else:
        e = result.exposure.exposure
        link = e.link
        att = e.attenuation
        freq_kind, freq_note = origins.get("frequency_ghz", ("Assumed", ""))
        pol_kind, pol_note = origins.get("polarization", ("Assumed", ""))
        fade_kind, fade_note = origins.get("fade_margin_db", ("Assumed", ""))
        rows += [
            _reading_row(result.exposure),
            _evidence_row("Rain rate used", "Model-derived", f"Open-Meteo weather model ({e.source_site_id})",
                          observation_input=f"{e.rain_rate_mm_h:.1f} mm/h ({_rain_freshness(result, e)})",
                          interpretation=_rain_note(e, getattr(result.exposure, "precipitation", {}))),
            *_precip_rows((getattr(result.exposure, "precipitation", None) or {}).get(e.source_site_id)),
            # Type stays in the canonical Observed/Calculated/Inferred vocabulary;
            # whether a parameter came from the public record (Observed) or is an
            # engine default / user value (Assumed) is the Type; Source says where it came from.
            _evidence_row("Frequency used for attenuation", freq_kind,
                          source if freq_kind == "Observed"
                          else f"aei_mw_exposure default -- not published in the {labels.extract}",
                          observation_input=f"{_exact(link.frequency_ghz)} GHz", interpretation=freq_note),
            _evidence_row("Polarization", pol_kind,
                          source if pol_kind == "Observed"
                          else f"aei_mw_exposure default -- not published in the {labels.extract}",
                          observation_input=f"{link.polarization}", interpretation=pol_note),
            _evidence_row("Fade margin", fade_kind,
                          source if fade_kind == "Observed"
                          else f"aei_mw_exposure default -- not published in the {labels.extract}",
                          observation_input=f"{_exact(link.fade_margin_db)} dB", interpretation=fade_note),
            _evidence_row("Path length", "Calculated", "aei_mw_exposure (haversine)",
                          calculated_result=f"{att.path_length_km:.2f} km"),
            _evidence_row("Estimated rain attenuation", "Calculated", f"aei_mw_exposure ({att.method})",
                          observation_input=f"{e.rain_rate_mm_h:.1f} mm/h, {_exact(link.frequency_ghz)} GHz, {link.polarization}, {att.path_length_km:.2f} km",
                          calculated_result=_attenuation_text(e), interpretation=att.assumption),
            _evidence_row("Exposure ratio", "Calculated", "aei_mw_exposure (estimated attenuation / fade margin)",
                          calculated_result=_exposure_text(e)),  # 0.1%: at :.0f,
                      # 99.6% and 100.4% both printed 100%, erasing which side of
                      # the fade margin the link sits on -- the one thing this row says
            _evidence_row("Severity", "Inferred", "aei_mw_exposure",
                          interpretation=_severity_text(result.exposure, e)),
            _evidence_row("Weather status", "Inferred", "Canonical status model (CRITICAL when estimated attenuation >= fade margin)",
                          interpretation=_weather_status_text(result.exposure, e)),
            _evidence_row("Hardware condition", "Inferred", "",
                          interpretation=f"{NOT_DETERMINED} -- no hardware telemetry input to this analysis."),
        ]
        rows.extend(_representativeness_rows(result.exposure.representativeness, getattr(result.exposure, "precipitation", {})))

    for row in rows:
        writer.writerow(row)
    return buf.getvalue()
