"""Terrain clearance for MANY Fixed Service links -- the batch core. QGIS-free (the Processing algorithm in core/processing/ only adapts features to it).

There is no second calculation here. Each link goes through exactly the code a single selected link goes through (core/engines/terrestrial.build_link_params +
analyze_link_record), with exactly the values the single-link dialog would pre-fill and the user accept untouched: the record's own highest published frequency
(typed Observed), the record's own antenna heights where the record carries them (Observed), otherwise NO DATA (no height is assumed). So a batch row for a link equals
the independent single-link result for that link (tests/test_terrain_batch.py compares them field by field on the shared parity fixtures). What is batch-only:
the row index, the run time, the status of links that were not attempted, and the rule below.

One difference from the single-link flow, on purpose: the dialog always shows a frequency (the record's, else 7 GHz) and the user confirms it; a batch has no confirmation
step, so a record that publishes no usable frequency is NO DATA ("no frequency") unless the caller passes an explicit fallback frequency, which is then typed Assumed.
Nothing is guessed silently for hundreds of links.

Statuses of a row:
  CLEAR / WATCH / AT RISK / CRITICAL   the terrain result, as in the single-link flow (WATCH below a 1.3 clearance ratio is a provisional threshold, not validated)
  NO DATA   a required input is missing or invalid, or elevation data could not be retrieved; the reason is given and nothing is guessed (transient=True when a retry might help)
  ERROR     an unexpected failure for this link; its type and message are given and the batch continues
  NOT RUN   not attempted (over the link limit, or the run was cancelled)
A library that is too old for the corrected clearance convention stops the whole batch (it would be wrong for every link), never row by row.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Iterable, List, Optional, Tuple

from . import csvsafe, elevation_source, record_review
from .evidence_record import identity_lines
from .presentation import terrain as pterrain
from .presentation.model import AT_RISK, CLEAR, CRITICAL, NO_DATA, WATCH
from .validation import LibraryOutOfDateError, NoDataError

STATUS_ERROR = "ERROR"
STATUS_NOT_RUN = "NOT RUN"
RESULT_STATUSES = (CLEAR, WATCH, AT_RISK, CRITICAL)
ALL_STATUSES = (CLEAR, WATCH, AT_RISK, CRITICAL, NO_DATA, STATUS_ERROR, STATUS_NOT_RUN)

DEFAULT_MAX_LINKS = 100
HARD_MAX_LINKS = 1000
DEFAULT_PAUSE_S = 5.0      # the dialog's pause between links; run_batch() itself does not pause unless asked
# Each link requests 50 to 500 elevation points (about one every 200 m), up to 100 per request. The provider rate-limits (HTTP 429 after a few thousand points in a short time -- seen in the
# Map's parity work); a limit keeps one run well inside that. Raise it deliberately, or pass pause_s.


@dataclass(frozen=True)
class BatchLink:
    """One input link: the record's attributes as the layer carries them (never modified), its two endpoints as (lat, lon) in EPSG:4326 (None if unusable), and the
    QGIS feature id for traceability."""
    attrs: dict
    site_a: Optional[Tuple[float, float]]
    site_b: Optional[Tuple[float, float]]
    fid: Optional[int] = None


COLUMNS = [
    "batch_index", "source_fid", "link_id", "authorization_number", "country", "source",
    "status", "reason", "transient",
    "terrain_class", "near_threshold",
    "distance_km", "bearing_deg", "frequency_ghz", "frequency_origin",
    "site_a_height_m", "site_a_height_origin", "site_b_height_m", "site_b_height_origin",
    "first_fresnel_radius_m", "required_clearance_m", "available_clearance_m", "margin_m", "clearance_ratio", "percent_fresnel_clear",
    "critical_distance_from_a_km", "elevation_samples", "elevation_source",
    "error_type",
    "source_row",      # 2.0.1: the input CSV's row number (header = row 1) when the batch reads Velorona Map's link_template.csv; empty for a layer
    # 2.1.2: what a single-link export says about a US licence record. Appended, so earlier columns keep their positions; empty for other records.
    "licence_expiry_date", "licence_review",
]


@dataclass
class BatchRow:
    batch_index: int
    source_fid: Optional[int]
    link_id: str
    authorization_number: str
    country: Optional[str]
    source: str
    status: str
    reason: str = ""
    transient: bool = False
    terrain_class: Optional[str] = None
    near_threshold: Optional[bool] = None
    distance_km: Optional[float] = None
    bearing_deg: Optional[float] = None
    frequency_ghz: Optional[float] = None
    frequency_origin: Optional[str] = None
    site_a_height_m: Optional[float] = None
    site_a_height_origin: Optional[str] = None
    site_b_height_m: Optional[float] = None
    site_b_height_origin: Optional[str] = None
    first_fresnel_radius_m: Optional[float] = None
    required_clearance_m: Optional[float] = None
    available_clearance_m: Optional[float] = None
    margin_m: Optional[float] = None
    clearance_ratio: Optional[float] = None          # None when unbounded (see clearance_ratio_text)
    clearance_ratio_text: Optional[str] = None
    percent_fresnel_clear: Optional[float] = None
    critical_distance_from_a_km: Optional[float] = None
    elevation_samples: Optional[int] = None
    elevation_source: Optional[str] = None
    error_type: Optional[str] = None
    source_row: Optional[int] = None
    licence_expiry_date: Optional[str] = None
    licence_review: Optional[str] = None

    def as_dict(self) -> dict:
        return {c: getattr(self, c) for c in COLUMNS}


@dataclass
class BatchResult:
    rows: List[BatchRow]
    started_utc: str
    finished_utc: str
    max_links: int
    fallback_frequency_ghz: Optional[float]
    canceled: bool = False
    notes: List[str] = field(default_factory=list)
    input_kind: str = "layer"          # "layer" (Fixed Service records or a line layer) | "csv" (Velorona Map's link_template.csv)

    def counts(self) -> dict:
        out = {s: 0 for s in ALL_STATUSES}
        for r in self.rows:
            out[r.status] = out.get(r.status, 0) + 1
        return out


def _attribute_frequency_ghz(attrs: dict) -> Optional[float]:
    from .engines.terrestrial import attribute_frequency_ghz
    return attribute_frequency_ghz(attrs)


def _id_of(attrs: dict, index: int) -> Tuple[str, str]:
    link_id = attrs.get("id")
    if link_id in (None, ""):
        link_id = attrs.get("link_id")          # Velorona Map's link_template.csv names the identifier link_id
    auth = attrs.get("authorization_number") or link_id
    return (str(link_id) if link_id not in (None, "") else f"row-{index}"), (str(auth) if auth not in (None, "") else f"row-{index}")


def _licence_fields(attrs: dict) -> dict:
    """Same sentences as the single-link export (core/record_review.py), without the closing scope line, which the CSV header states once."""
    lines = record_review.lines(attrs)
    if not lines:
        return {}
    expiry = attrs.get("expiration_date")
    return {"licence_expiry_date": str(expiry) if expiry is not None and str(expiry) not in ("", "NULL") else None,
            "licence_review": " ".join(lines[:-1]) or None}


def _base_row(index: int, link: BatchLink, status: str, reason: str = "", **extra) -> BatchRow:
    link_id, auth = _id_of(link.attrs, index)
    return BatchRow(batch_index=index, source_fid=link.fid, link_id=link_id, authorization_number=auth, country=link.attrs.get("country") or None,
                    source=str(link.attrs.get("source") or ""), status=status, reason=reason, source_row=link.attrs.get("source_row"), **_licence_fields(link.attrs), **extra)


def _row_from_result(index: int, link: BatchLink, res) -> BatchRow:
    r = res.result
    status, reason, _plain = pterrain.terrain_status(r)
    crit = pterrain.critical_point(r)
    ratio = r.clearance_ratio
    unbounded = ratio != ratio or ratio in (float("inf"), float("-inf"))
    height_origins = getattr(res, "height_origins", None) or {}
    freq_origin = getattr(res, "frequency_origin", None)
    return _base_row(
        index, link, status, reason, terrain_class=r.los_status, near_threshold=bool(r.near_threshold),
        distance_km=r.distance_km, bearing_deg=r.bearing_deg, frequency_ghz=r.frequency_ghz,
        frequency_origin=(freq_origin[0] if freq_origin else None),
        site_a_height_m=res.site_a_height_m, site_a_height_origin=(height_origins.get("a") or (None,))[0],
        site_b_height_m=res.site_b_height_m, site_b_height_origin=(height_origins.get("b") or (None,))[0],
        first_fresnel_radius_m=r.first_fresnel_radius_m, required_clearance_m=r.required_clearance_m, available_clearance_m=r.terrain_clearance_m,
        margin_m=r.terrain_clearance_m - r.required_clearance_m, clearance_ratio=None if unbounded else ratio,
        clearance_ratio_text=pterrain.ratio_value(r), percent_fresnel_clear=r.percent_fresnel_clear,
        critical_distance_from_a_km=crit.distance_from_a_km if crit is not None else None,
        elevation_samples=len(r.profile), elevation_source=pterrain.ELEVATION_SOURCE if elevation_source.is_online(r) else elevation_source.source_of(r))


def _defaults(engine=None):
    if engine is None:
        from .engines import terrestrial as engine
    return engine.build_link_params, engine.analyze_link_record


def analyze_one(index: int, link: BatchLink, *, fallback_frequency_ghz: Optional[float] = None, build_params: Callable = None, analyze: Callable = None) -> BatchRow:
    """One link, as the single-link flow would run it. Never raises for a per-link problem (see the module docstring); a library-too-old error propagates."""
    if build_params is None or analyze is None:
        bp, an = _defaults()
        build_params, analyze = build_params or bp, analyze or an
    if link.site_a is None or link.site_b is None:
        return _base_row(index, link, NO_DATA, "The link record has no usable endpoint geometry.")
    try:
        params, record_ghz, note = build_params(link.attrs)
        if record_ghz is None and _attribute_frequency_ghz(link.attrs) is not None:
            pass                     # the user's own layer carries a per-link frequency_ghz (Map link_template.csv column): used, typed Assumed
        elif record_ghz is None:
            if fallback_frequency_ghz is None:
                return _base_row(index, link, NO_DATA, f"The record publishes no usable frequency ({note}) and no fallback frequency was given; none is assumed in a batch.")
            params = {**params, "frequency_ghz": float(fallback_frequency_ghz)}
        res = analyze(link.attrs, link.site_a, link.site_b, params)
        return _row_from_result(index, link, res)
    except LibraryOutOfDateError:
        raise
    except NoDataError as exc:
        return _base_row(index, link, NO_DATA, "; ".join(exc.reasons), transient=bool(exc.transient))
    except Exception as exc:   # an unexpected failure for THIS link: reported with its type, the batch continues
        return _base_row(index, link, STATUS_ERROR, f"{exc}", error_type=type(exc).__name__)


def run_batch(links: Iterable[BatchLink], *, fallback_frequency_ghz: Optional[float] = None, max_links: int = DEFAULT_MAX_LINKS,
              build_params: Callable = None, analyze: Callable = None, progress: Optional[Callable[[int, int, BatchRow], None]] = None,
              is_canceled: Optional[Callable[[], bool]] = None, pause_s: float = 0.0, sleep: Callable[[float], None] = time.sleep,
              elevation_provider=None) -> BatchResult:
    """Runs every link (up to ``max_links``); the rest are reported NOT RUN, never silently dropped. The input links and their attributes are not modified."""
    links = list(links)
    if not isinstance(max_links, int) or isinstance(max_links, bool) or not 1 <= max_links <= HARD_MAX_LINKS:
        raise ValueError(f"max_links must be a whole number from 1 to {HARD_MAX_LINKS}.")
    if fallback_frequency_ghz is not None and not (isinstance(fallback_frequency_ghz, (int, float)) and 0.1 <= fallback_frequency_ghz <= 100):
        raise ValueError("The fallback frequency must be between 0.1 and 100 GHz.")
    if build_params is None or analyze is None:
        bp, an = _defaults()
        build_params, analyze = build_params or bp, analyze or an
    if elevation_provider is not None:          # a local DEM: nothing is asked of the online service
        online = analyze

        def analyze(*args):
            return online(*args, elevation_provider=elevation_provider)
    started = datetime.now(timezone.utc).isoformat()
    rows: List[BatchRow] = []
    canceled = False
    total = len(links)
    for index, link in enumerate(links):
        if canceled or (is_canceled is not None and is_canceled()):
            canceled = True
            rows.append(_base_row(index, link, STATUS_NOT_RUN, "The run was cancelled before this link."))
        elif index >= max_links:
            rows.append(_base_row(index, link, STATUS_NOT_RUN, f"Over the limit of {max_links} links for one run; raise the limit or run the rest separately."))
        else:
            if pause_s and index:
                sleep(pause_s)
            rows.append(analyze_one(index, link, fallback_frequency_ghz=fallback_frequency_ghz, build_params=build_params, analyze=analyze))
        if progress is not None:
            progress(index + 1, total, rows[-1])
    return BatchResult(rows=rows, started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(), max_links=max_links,
                       fallback_frequency_ghz=fallback_frequency_ghz, canceled=canceled)


# ---------------------------------------------------------------------------------------------------------------------------------
# 2.0.1: Velorona Map's link_template.csv as batch input (same file, same columns and units, same per-row rules as the Map's batch).
# ---------------------------------------------------------------------------------------------------------------------------------
CSV_SOURCE = "User-provided (batch input file)"
CSV_USER_WHERE = "batch input file"            # -> "User-provided (batch input file) -- not a sourced observation", Velorona Map's wording
_CSV_INPUT_KEYS = ("site_a_lat", "site_a_lon", "site_a_height_m", "site_b_lat", "site_b_lon", "site_b_height_m", "frequency_ghz")


# The one cause line for the elevation limit; the batch help, README and batch guide quote it (tests/test_batch_warning.py checks they match).
LIMIT_CAUSE = "Elevation service limit reached (Open-Meteo free tier, counted per point). Long links use many points."
LIMIT_ADVICE = "Try again later, or use a local DEM for large batches."
LIMIT_WARNING = f"{LIMIT_CAUSE} {LIMIT_ADVICE}"
_LIMIT = "the elevation service limit was reached"
# (phrase in the row's own reason, what to say, what to do) -- the phrases are the library's and provider_retry's wording
_TRANSIENT_CAUSES = (
    ("daily request limit", _LIMIT),
    ("rate-limiting requests", _LIMIT),
    ("server error", "the elevation service answered a server error"),
    ("could not be reached", "the elevation service could not be reached"),
    ("", "of a temporary elevation service failure"),
)


def is_limit_reason(reason: str) -> bool:
    """True when a NO DATA reason says the online elevation service refused for a rate or daily limit."""
    return next(cause for phrase, cause in _TRANSIENT_CAUSES if phrase in str(reason)) == _LIMIT


def _transient_causes(batch: BatchResult) -> dict:
    counts: dict = {}
    for row in batch.rows:
        if row.status == NO_DATA and row.transient:
            cause = next(c for phrase, c in _TRANSIENT_CAUSES if phrase in row.reason)
            counts[cause] = counts.get(cause, 0) + 1
    return counts


def hit_limit(batch: BatchResult) -> bool:
    return _LIMIT in _transient_causes(batch)


def transient_warning(batch: BatchResult) -> str:
    """The end-of-run warning when links ended NO DATA for a reason that may pass (transient=True); "" when none did."""
    counts = _transient_causes(batch)
    if not counts:
        return ""
    n, total = sum(counts.values()), len(batch.rows)
    head = f"{n} of {total} link{'' if total == 1 else 's'} not analysed"
    if list(counts) == [_LIMIT]:
        return f"{head}. {LIMIT_WARNING}"
    if len(counts) == 1:
        return f"{head}: {next(iter(counts))}. Try again later."
    return f"{head}: " + "; ".join(f"{k} because {c}" for c, k in counts.items()) + ". Try again later."


class CsvInputError(ValueError):
    """A whole-file problem (empty file, no header, a required column missing): nothing is run."""


def links_from_csv(text: str) -> Tuple[List[BatchLink], List[BatchRow]]:
    """(links to analyse, rejected rows) from a link_template.csv text. The columns are the CSV spec of Velorona Map (``link_id, site_a_lat,
    site_a_lon, site_a_height_m, site_b_lat, site_b_lon, site_b_height_m, frequency_ghz``; degrees WGS84, metres above ground, GHz), parsed by the
    shared library's own parser (aei_link_clearance.batch.parse_links_csv, as in the Map). On top of it, the same row checks as the Map's batch
    (web/automation_core.js extraProblems / validateLinks): finite numbers, coordinate range, Site A != Site B, unique link_id. A rejected row is
    reported (NO DATA, with the Map's reason text and its source row), never silently dropped; range checks of heights and frequency happen at the
    analysis boundary, as for every other input (NO DATA with the reason)."""
    from aei_link_clearance.batch import parse_links_csv
    try:
        rows, errors = parse_links_csv(str(text).lstrip("\ufeff"))
    except ValueError as exc:
        raise CsvInputError(str(exc)) from exc
    skipped = {}
    for msg in errors:
        head = msg.split(" ", 2)
        if len(head) > 1 and head[0] == "Row" and head[1].rstrip(":").isdigit():
            skipped[int(head[1].rstrip(":"))] = msg
    numbered = len(skipped) == len(errors)
    kept_numbers, n = [], 2
    while len(kept_numbers) < len(rows):
        if n not in skipped:
            kept_numbers.append(n)
        n += 1
    rejected: List[Tuple[Optional[int], str, str]] = [(num, "", msg) for num, msg in skipped.items()]
    rejected += [(None, "", msg) for msg in errors if not msg.startswith("Row ")]
    links: List[BatchLink] = []
    seen = {}
    for i, row in enumerate(rows):
        source_row = kept_numbers[i] if numbered else None
        problems = []
        bad = [k for k in _CSV_INPUT_KEYS if not isinstance(row.get(k), (int, float)) or row[k] != row[k] or abs(row[k]) == float("inf")]
        if bad:
            problems.append(f"not a finite number: {', '.join(bad)}")
        else:
            if row["site_a_lat"] == row["site_b_lat"] and row["site_a_lon"] == row["site_b_lon"]:
                problems.append("Site A and Site B are the same point")
            for s in ("a", "b"):
                lat, lon = row[f"site_{s}_lat"], row[f"site_{s}_lon"]
                if lat < -90 or lat > 90 or lon < -180 or lon > 180:
                    problems.append(f"coordinate out of range (site {s.upper()}: {lat:g}, {lon:g}); latitude comes before longitude")
        if row["link_id"] in seen:
            problems.append(f"link_id '{row['link_id']}' already used on row {seen[row['link_id']]}; link_ids must be unique so runs can be compared")
        if problems:
            rejected.append((source_row, row["link_id"], f"Row {source_row} ({row['link_id']}): {'; '.join(problems)}. Skipped."))
            continue
        seen[row["link_id"]] = source_row
        attrs = {"link_id": row["link_id"], "source": CSV_SOURCE, "source_row": source_row, **{k: row[k] for k in _CSV_INPUT_KEYS}}
        links.append(BatchLink(attrs=attrs, site_a=(row["site_a_lat"], row["site_a_lon"]), site_b=(row["site_b_lat"], row["site_b_lon"])))
    rejected.sort(key=lambda r: (r[0] is None, r[0] or 0))
    rejected_rows = [BatchRow(batch_index=-1, source_fid=None, link_id=link_id or (f"row-{num}" if num else "file"), authorization_number=link_id or "",
                              country=None, source=CSV_SOURCE, status=NO_DATA, reason=reason, source_row=num)
                     for num, link_id, reason in rejected]
    return links, rejected_rows


def _csv_params(attrs: dict):
    params = {"site_a_height_m": float(attrs["site_a_height_m"]), "site_b_height_m": float(attrs["site_b_height_m"]),
              "frequency_ghz": float(attrs["frequency_ghz"])}
    return params, None, "the frequency is the batch input file's value"


def run_csv_batch(text: str, *, max_links: int = DEFAULT_MAX_LINKS, elevation_provider=None, progress=None, is_canceled=None, pause_s: float = 0.0,
                  sleep: Callable[[float], None] = time.sleep) -> BatchResult:
    """Terrain clearance for every row of a link_template.csv: each row's own coordinates, heights and frequency, all typed Assumed
    (user-provided), its link_id kept. Rows that fail the checks come last, as NO DATA with the reason (as the Map lists rejected rows)."""
    from .engines import terrestrial

    links, rejected = links_from_csv(text)

    def analyze(attrs, a, b, params):
        return terrestrial.analyze_link_record(attrs, a, b, params, elevation_provider=elevation_provider, user_where=CSV_USER_WHERE)

    result = run_batch(links, max_links=max_links, build_params=_csv_params, analyze=analyze, progress=progress, is_canceled=is_canceled,
                       pause_s=pause_s, sleep=sleep)
    for i, row in enumerate(rejected, start=len(result.rows)):
        row.batch_index = i
    result.rows.extend(rejected)
    result.input_kind = "csv"
    return result


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)           # shortest round-trip: precision belongs to whoever produced the number
    return value


def _elevation_line(batch: BatchResult) -> str:
    own = sorted({str(r.elevation_source) for r in batch.rows if r.elevation_source and r.elevation_source != pterrain.ELEVATION_SOURCE})
    what = f"heights from your own raster ({'; '.join(own)})" if own else "a 90 m surface model that may include canopy and rooftops"
    return f"Geometry and DEM only: {what}. Not an outage prediction and not a field measurement."


def batch_to_csv(batch: BatchResult) -> str:
    """The batch as a CSV: a '# ' preamble (product, libraries, convention, what a row means, counts), then one row per link with the columns above."""
    counts = batch.counts()
    if batch.input_kind == "csv":
        inputs = [
            "Input: a link_template.csv file (Velorona Map's batch columns: link_id, site_a_lat, site_a_lon, site_a_height_m, site_b_lat, site_b_lon, site_b_height_m, "
            "frequency_ghz; degrees WGS84, metres above ground, GHz). Heights and frequency are your file's values (Assumed / user-provided), never Observed.",
            "A row that fails the input checks (not a number, coordinate out of range, Site A = Site B, repeated link_id) is NO DATA with its source_row and reason.",
        ]
    else:
        inputs = [
            "Each row is the same calculation as selecting that link and running Terrestrial Path Clearance with the dialog's pre-filled values: the record's own highest published "
            "frequency (Observed) and the record's own antenna heights where it carries them (Observed), otherwise the row is NO DATA (no height is assumed). Heights and a frequency_ghz column on a layer "
            "that is not an ISED or FCC licence record are your data: used, and typed Assumed.",
            ("A link without a published or per-link frequency is NO DATA in a batch" + (f", unless the fallback frequency {batch.fallback_frequency_ghz:g} GHz (Assumed) was given."
                                                                                          if batch.fallback_frequency_ghz is not None else
                                                                                          " (no fallback frequency was given; none is assumed).")),
        ]
    lines = [
        "Velorona QGIS -- Terrain clearance, batch export (one row per link)",
        *inputs,
        "Status: CLEAR/WATCH/AT RISK/CRITICAL = terrain result (WATCH = clearance ratio below a provisional 1.3, not validated); NO DATA = a required input is missing or invalid, "
        "or elevation data was unavailable (reason given; nothing guessed); ERROR = unexpected failure for that link (type and message given); NOT RUN = not attempted (limit or cancel).",
        _elevation_line(batch),
        *([f"licence_expiry_date / licence_review: {record_review.SCOPE}"] if any(r.licence_review for r in batch.rows) else []),
        *identity_lines(decision=True),
        f"Batch: {len(batch.rows)} link(s); " + ", ".join(f"{s} {counts[s]}" for s in ALL_STATUSES if counts[s]) + (" -- run cancelled" if batch.canceled else ""),
        f"Limit per run: {batch.max_links}. Started {batch.started_utc}; finished {batch.finished_utc}.",
    ]
    buf = io.StringIO()
    buf.write("".join(f"# {ln}\n" for ln in lines) + "#\n")
    writer = csvsafe.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for r in batch.rows:
        d = r.as_dict()
        if d["clearance_ratio"] is None and r.clearance_ratio_text == "unbounded":
            d["clearance_ratio"] = "unbounded"
        writer.writerow([_cell(d[c]) for c in COLUMNS])
    return buf.getvalue()
