"""Results/Evidence dock: single-feature drawers (site/link/satellite/
ground-station) and analysis-result drawers (terrestrial/microwave/
satellite-earth-space), all through one shared section-based layout --
same information architecture as aei-link-clearance/web/app.js's
renderDrawerRecord()/openDrawer(), reused verbatim (labels, section
names, provenance sentences), not reinvented. QGIS's generic Attribute
Table is never shown for these kinds.

Every section is labeled Observed / Calculated / Inferred consistently
across analysis kinds (terrestrial and microwave both, not just
microwave -- see docs/EVIDENCE_EXPORT_AUDIT.md item 2 in the source repository). Fields a source
genuinely tracks but doesn't have a value for on this record render
"Not determined", never a silent gap (item 4); fields a source doesn't
track at all for that record's kind stay omitted (that's not a gap, it's
irrelevant for that kind)."""

from __future__ import annotations

import html
import os

from qgis.PyQt.QtCore import QUrl, Qt
from qgis.PyQt.QtGui import QTextDocument
from qgis.PyQt.QtWidgets import (
    QCompleter,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core.terrain_rules import near_site_text
from ..core import attribution, eccc_coverage, elevation_source, messages, record_review
from ..core.evidence_record import RAIN_METHOD
from ..core.export import NotExportable, result_to_csv, result_to_xlsx
from ..core.presentation import ask as ask_module
from ..core.export import _precip_note
from ..core import weather_freshness
from ..core.presentation.bands import db_below_text, exact_attenuation_db, exact_ratio, ratio_pct_text
from ..core.presentation.edges import pair_text
from ..core.presentation.model import exact
from ..core.record_source import is_fcc
from ..core.presentation import freshness
from ..core.presentation.terrain import frequency_origin_text, heights_by_user, ratio_meaning, ratio_value, terrain_explanation
from ..core.presentation.workbook import context_for
from . import charts, operational_view, theme
from .records_table import VeloronaRecordsTable

NOT_DETERMINED = "Not determined"


EMPTY_STATE = "<p class='caveat'>Select a Velorona feature to inspect its evidence.</p>"

DEFAULT_APPEARANCE = "dark"


class VeloronaResultsDock(QDockWidget):
    """One Velorona dock with two surfaces: Records (a curated table over the
    loaded Velorona layers) and Results / Evidence (the selected-feature
    investigation). The evidence drawer is unchanged -- Records is an
    additional way in, not a replacement."""

    def __init__(self, parent=None):
        super().__init__("Velorona", parent)
        # A stable object name is what lets QGIS list the panel under
        # View > Panels and restore it across sessions after the user closes it.
        self.setObjectName("VeloronaDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self._result = None
        self._dark = True
        self.elevation_profile_requested = None  # callable, set by plugin.py
        self.map_appearance_changed = None       # callable, set by plugin.py
        self.history_requested = None            # callable(), set by plugin.py: opens the History window
        self.history_block = None                # callable(result) -> html, set by plugin.py: the 'What changed' block for a weather result
        self.path_record_chosen = None           # callable(feature id), set by plugin.py: another record on the same path was picked

        evidence = QWidget(self)
        layout = QVBoxLayout(evidence)
        layout.setContentsMargins(6, 6, 6, 6)
        self.browser = QTextBrowser(evidence)
        self.browser.setOpenExternalLinks(True)          # message IDs link to the user guide (map.velorona.ai/guide#ID)
        button_row = QHBoxLayout()
        self.export_button = QPushButton("Export as CSV...", evidence)
        self.export_button.clicked.connect(self._on_export_clicked)
        self.export_button.hide()
        self.excel_button = QPushButton("Export as Excel...", evidence)
        self.excel_button.clicked.connect(self._on_excel_clicked)
        self.excel_button.hide()
        self.elevation_button = QPushButton("Open Elevation Profile", evidence)
        self.elevation_button.clicked.connect(self._on_elevation_clicked)
        self.elevation_button.hide()
        self.history_button = QPushButton("History...", evidence)
        self.history_button.setToolTip("Values this computer has stored from your weather analyses: timeline, what changed, CSV, clear. Nothing is uploaded.")
        self.history_button.clicked.connect(lambda: self.history_requested() if self.history_requested else None)
        self.history_button.hide()
        button_row.addWidget(self.excel_button)
        button_row.addWidget(self.export_button)
        button_row.addWidget(self.elevation_button)
        button_row.addWidget(self.history_button)

        # One result, three depths: Summary (seconds), Details (planner), Evidence
        # (the full Observed / Calculated / Rule-based record).
        self.view_combo = QComboBox(evidence)
        self.view_combo.setObjectName("veloronaView")
        for label, key in (("Summary", "summary"), ("Details", "details"), ("Evidence", "evidence")):
            self.view_combo.addItem(label, key)
        self.view_combo.setToolTip("Summary: the answer. Details: values with their context. "
                                   "Evidence: the full engineering record.")
        self.view_combo.currentIndexChanged.connect(lambda _i: self._rerender())
        self.view_combo.hide()

        # Questions are answered from this result's own data, never generated.
        self.ask_row = QWidget(evidence)
        ask_layout = QHBoxLayout(self.ask_row)
        ask_layout.setContentsMargins(0, 0, 0, 0)
        self.ask_input = QLineEdit(self.ask_row)
        self.ask_input.setObjectName("veloronaAsk")
        self.ask_input.setPlaceholderText("Ask about this result, e.g. Is this link clear?")
        self.ask_button = QPushButton("Ask", self.ask_row)
        self.ask_input.returnPressed.connect(self._on_ask)
        self.ask_button.clicked.connect(self._on_ask)
        ask_layout.addWidget(self.ask_input)
        ask_layout.addWidget(self.ask_button)
        self.ask_answer = QTextBrowser(evidence)
        self.ask_answer.setObjectName("veloronaAnswer")
        self.ask_answer.setMaximumHeight(150)
        self.ask_answer.hide()
        self.ask_row.hide()

        # Records that draw on the same line: a map click reaches only the top one, this lists all of them.
        self.path_combo = QComboBox(evidence)
        self.path_combo.setObjectName("veloronaSamePath")
        self.path_combo.setToolTip("Records with the same two ends. Each is a separate record; choose one to see its evidence. "
                                   "A\u2192B is the record's own end order, not a transmit direction.")
        self.path_combo.currentIndexChanged.connect(lambda i: self.path_record_chosen(self.path_combo.itemData(i))
                                                    if self.path_record_chosen and i >= 0 else None)
        self.path_combo.hide()

        layout.addWidget(self.path_combo)
        layout.addWidget(self.view_combo)
        layout.addWidget(self.browser)
        layout.addWidget(self.ask_row)
        layout.addWidget(self.ask_answer)
        layout.addLayout(button_row)

        self.records = VeloronaRecordsTable(self)
        self.tabs = QTabWidget(self)
        self.tabs.addTab(self.records, "Records")
        self.tabs.addTab(evidence, "Results / Evidence")
        self._evidence_tab_index = 1

        # A single compact control, not a settings system: the map appearance
        # is Velorona's own, because this QGIS build offers no UI theme choice.
        header = QWidget(self)
        header.setObjectName("veloronaHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 6, 8, 0)
        map_label = QLabel("Map", header)
        map_label.setObjectName("veloronaHeaderLabel")
        self.appearance_combo = QComboBox(header)
        self.appearance_combo.setObjectName("veloronaAppearance")
        self.appearance_combo.addItem("Dark", "dark")
        self.appearance_combo.addItem("Light", "light")
        self.appearance_combo.setToolTip(
            "Velorona basemap appearance. Changes only this map, never QGIS's own theme.")
        self.appearance_combo.currentIndexChanged.connect(self._on_appearance_changed)
        header_layout.addWidget(map_label)
        header_layout.addWidget(self.appearance_combo)
        header_layout.addStretch(1)

        root = QWidget(self)
        root.setObjectName("veloronaRoot")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(header)
        root_layout.addWidget(self.tabs)
        self._root = root
        self.setWidget(root)
        # Panel and map share one appearance, chosen in the header control --
        # never split between a light panel and a dark map.
        self.set_map_appearance(DEFAULT_APPEARANCE)

    def set_map_appearance(self, appearance: str) -> None:
        """Reflect the plugin's current appearance in the control without
        re-emitting a change back to it."""
        index = self.appearance_combo.findData(appearance)
        if index < 0:
            return
        self.appearance_combo.blockSignals(True)
        self.appearance_combo.setCurrentIndex(index)
        self.appearance_combo.blockSignals(False)
        self._dark = appearance == "dark"
        self._root.setStyleSheet(theme.widget_stylesheet(self._dark))
        self._rerender()

    def _on_appearance_changed(self, _index):
        appearance = self.appearance_combo.currentData()
        self._dark = appearance == "dark"
        self._root.setStyleSheet(theme.widget_stylesheet(self._dark))
        self._rerender()
        if self.map_appearance_changed is not None:
            self.map_appearance_changed(appearance)

    def _context(self):
        """The Briefs for the current result, or None for kinds that only have
        an Evidence view (single records, selections, satellite geometry)."""
        return None if self._result is None else context_for(self._result)

    def _render_current(self) -> None:
        if self._result is None:
            self.browser.setHtml(report_style(self._dark) + EMPTY_STATE)
            return
        ctx = self._context()
        view = self.view_combo.currentData() if ctx is not None else "evidence"
        if ctx is None or view == "evidence" or getattr(self._result, "weather_pending", False):
            # A link whose weather is still loading shows its record with a 'Loading weather' note; Summary/Details would otherwise call it NO DATA.
            self.browser.setHtml(_with_review(self._result, report_style(self._dark), _render_html(self._result, self._dark))
                                 + _rain_method(self._result) + attribution.html(attribution.credit_parts(self._result)))
            return
        brief = (ctx.terrain or ctx.weather)
        render = operational_view.render_summary if view == "summary" else operational_view.render_details
        body, names = render(brief)
        if self.history_block is not None and ctx.weather is not None:
            body += self.history_block(self._result)       # UI_AUDIT order: What changed follows the values, before the evidence
        document = self.browser.document()
        for name, image in charts.images_for(names, brief, self._dark).items():
            document.addResource(QTextDocument.ResourceType.ImageResource,
                                 QUrl(operational_view.CHART_PREFIX + name), image)
        # Charts are drawn 400 px wide; in a narrower dock scale them to fit instead of forcing a
        # horizontal scrollbar. The width is read at render time.
        avail = self.browser.viewport().width() - 24
        if 120 < avail < charts.WIDTH:
            body = body.replace("<img src=", f"<img width='{avail}' src=")
        self.browser.setHtml(_with_review(self._result, report_style(self._dark), report_style(self._dark) + body)
                             + _rain_method(self._result) + attribution.html(attribution.credit_parts(self._result)))

    def _rerender(self) -> None:
        self._render_current()

    def _sync_controls(self) -> None:
        ctx = self._context()
        has_brief = ctx is not None
        self.view_combo.setVisible(has_brief)
        self.ask_row.setVisible(has_brief)
        self.ask_answer.hide()
        self.ask_answer.clear()
        self.ask_input.clear()
        if has_brief:
            completer = QCompleter(ask_module.suggested_questions(ctx), self.ask_input)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            self.ask_input.setCompleter(completer)
        kind = getattr(self._result, "kind", None)
        self.excel_button.setVisible(has_brief)
        self.history_button.setVisible(kind in ("microwave-exposure", "link-investigation"))
        self.export_button.setVisible(kind not in (None, "satellite-earth-space"))

    def show_result(self, result) -> None:
        self._result = result
        # A new result starts at the answer, not wherever the last one was left.
        self.view_combo.blockSignals(True)
        self.view_combo.setCurrentIndex(0)
        self.view_combo.blockSignals(False)
        self._sync_controls()
        self._render_current()
        self.elevation_button.setVisible(result.kind == "terrestrial")
        self.tabs.setCurrentIndex(self._evidence_tab_index)

    def set_path_records(self, records, current=None) -> None:
        """``records`` = [(feature id, label)] sharing the selected link's path; fewer than two hides the list."""
        combo = self.path_combo
        combo.blockSignals(True)
        combo.clear()
        if len(records) > 1:
            for fid, label in records:
                combo.addItem(f"{len(records)} records on this path: {label}", fid)
            combo.setCurrentIndex(combo.findData(current))
        combo.blockSignals(False)
        combo.setVisible(len(records) > 1)

    def show_empty_state(self) -> None:
        self.set_path_records([])
        self._result = None
        self._sync_controls()
        self.browser.setHtml(report_style(getattr(self, "_dark", True)) + EMPTY_STATE)
        self.export_button.hide()
        self.excel_button.hide()
        self.elevation_button.hide()
        self.history_button.hide()

    def _on_ask(self) -> None:
        ctx = self._context()
        if ctx is None:
            return
        answer = ask_module.ask(self.ask_input.text(), ctx)
        self.ask_answer.setHtml(report_style(self._dark) + "<p>"
                                + operational_view.render_answer(answer.as_text()) + "</p>")
        self.ask_answer.show()

    def _on_excel_clicked(self):
        if self._result is None:
            return
        try:
            data = result_to_xlsx(self._result)
        except NotExportable as exc:
            QMessageBox.information(self, "Velorona", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Excel", "velorona_export.xlsx", "Excel workbooks (*.xlsx)")
        if not path:
            return
        with open(path, "wb") as f:
            f.write(data)
        QMessageBox.information(self, "Velorona", messages.text("I-EXPORT-DONE", file=os.path.basename(path)))

    def _on_export_clicked(self):
        if self._result is None:
            return
        try:
            csv_text = result_to_csv(self._result)
        except NotExportable as exc:
            QMessageBox.information(self, "Velorona", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "velorona_export.csv", "CSV files (*.csv)")
        if not path:
            return
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(csv_text)
        QMessageBox.information(self, "Velorona", messages.text("I-EXPORT-DONE", file=os.path.basename(path)))

    def _on_elevation_clicked(self):
        if self.elevation_profile_requested:
            self.elevation_profile_requested()


def _rain_method(result) -> str:
    """Under every weather result, in every view: where the rain was read."""
    weather = getattr(result, "kind", "") == "microwave-exposure" or getattr(result, "exposure", None) is not None
    return f"<p class='caveat'>{_esc(RAIN_METHOD)}</p>" if weather else ""


def _with_review(result, style: str, html_body: str) -> str:
    """Adds the "FCC record review" block, in every view: first when something needs attention (passed expiry, a flag), otherwise last."""
    entry = getattr(result, "entry", None)
    record = entry.data if entry is not None else getattr(result, "record", None) or (
        result.data if getattr(result, "kind", "") == "link" else None)
    lines = record_review.lines(record)
    if not lines:
        return html_body
    block = "<div class='sec'>FCC record review</div>" + "".join(f"<p>{_esc(line)}</p>" for line in lines)
    if record_review.needs_attention(record):
        marker = "</style>"
        head, found, tail = html_body.partition(marker)
        return head + found + block + tail if found else style + block + html_body
    return html_body + block


def _esc(value) -> str:
    return html.escape(str(value)) if value is not None else ""


def _field_row(label: str, value, note: str = None) -> str:
    """One label/value row. `note` is a short qualifier (for example the
    provenance of a parameter) rendered as muted text -- passed separately and
    escaped here, never concatenated into `value` as markup, which would be
    escaped and shown to the user as literal HTML."""
    if value is None or value == "":
        return ""
    note_html = f" <span class='note'>{_esc(note)}</span>" if note else ""
    return f"<tr><td class='fk' width='132'>{_esc(label)}</td><td>{_esc(value)}{note_html}</td></tr>"


def _field_row_checked(d: dict, key: str, label: str, formatter=None) -> str:
    """Distinguishes 'this source doesn't track this concept for this kind
    of record' (the key is absent from this record's own attribute schema
    -- correctly omitted, not a gap) from 'this source tracks it but has
    no value for this specific record' (key present, value empty --
    rendered as Not determined, never silently dropped)."""
    if key not in d:
        return ""
    value = d.get(key)
    if value is None or value == "":
        return f"<tr><td class='fk' width='132'>{_esc(label)}</td><td class='nd'>{NOT_DETERMINED}</td></tr>"
    return _field_row(label, formatter(value) if formatter else value)


def _sub_section(label: str, rows: str) -> str:
    if not rows.strip():
        return ""
    return f"<div class='sub'>{_esc(label)}</div><table cellpadding='2'>{rows}</table>"


def _section_html(label: str, rows: str) -> str:
    if not rows.strip():
        return ""
    return f"<div class='sec'>{_esc(label)}</div><table cellpadding='3'>{rows}</table>"





def report_style(dark: bool = True) -> str:
    return theme.report_stylesheet(dark)


def _render_html(result, dark: bool = True) -> str:
    renderers = {
        "site": _render_site_feature,
        "link": _render_link_feature,
        "link-investigation": _render_link_investigation,
        "selection-summary": _render_selection_summary,
        "satellite": _render_satellite_feature,
        "ground-station": _render_ground_station_feature,
        "terrestrial": _render_terrestrial,
        "microwave-exposure": _render_microwave,
        "satellite-earth-space": _render_satellite_analysis,
    }
    renderer = renderers.get(result.kind)
    if renderer is None:
        return report_style(dark) + f"<p>Unknown result kind: {_esc(result.kind)}</p>"
    return report_style(dark) + renderer(result)


# ---------------------------------------------------------------------
# Single-feature drawers -- mirrors app.js's openDrawer() site/link
# branches and space.js's satellite/ground-station DrawerRenderers.
# ---------------------------------------------------------------------

def _render_site_feature(entry) -> str:
    d = entry.data
    kicker = (d.get("feature_type") or "Site").upper()
    title = d.get("name") or d.get("licensee") or "Site"
    identity = (
        _field_row_checked(d, "record_id", "Record ID") + _field_row_checked(d, "licensee", "Licensee")
        + _field_row_checked(d, "authorizations", "Authorizations")
        + (_field_row_checked(d, "call_signs", "Call sign(s)") or _field_row_checked(d, "radio_call_sign", "Call sign(s)"))
    )
    technical = (
        _field_row_checked(d, "frequencies_mhz", "Frequencies (MHz)") + _field_row_checked(d, "purpose", "Purpose")
        + _field_row_checked(d, "service_bands", "Service band(s)")
        + _field_row_checked(d, "channel_count", "Channel count at this site")
        + _field_row_checked(d, "height_above_ground_m", "Structure height (m)")
    )
    location = (
        _field_row_checked(d, "province", "Province")
        + _field_row("Latitude", f"{entry.latitude:.5f}°" if entry.latitude is not None else None)
        + _field_row("Longitude", f"{entry.longitude:.5f}°" if entry.longitude is not None else None)
    )
    provenance = (
        _field_row("Source", d.get("source"))
        + _field_row("Effective/updated", d.get("effective_datetime") or d.get("geometry_update_datetime") or d.get("business_effective_date") or d.get("source_file_updated"))
        + _field_row("Retrieved", d.get("retrieved_at"))
        + _field_row("Coverage", d.get("coverage"))
    )
    return (
        f"<div class='kicker'>{_esc(kicker)}</div><h3>{_esc(title)}</h3>"
        + _section_html("Identity", identity) + _section_html("Technical", technical)
        + _section_html("Location", location) + _section_html("Provenance", provenance)
    )


def _pairing_text(d) -> str:
    """How the two endpoints were paired, in the register's own terms (never inferred from proximity)."""
    if is_fcc(d):
        return ("Both endpoints are named as the transmit and receive locations of the same FCC ULS licence path record(s) -- "
                "not inferred from proximity or frequency. Site A / Site B is the data pack's ordering, not a transmit / receive role.")
    return ("Both sites share this authorization number in ISED's Fixed Service extract and "
            "resolve to exactly two distinct coordinates -- not inferred from proximity or frequency.")


def _data_source_text(d):
    """The attribution that must travel with a US record: the pack's own text, the dates, and what kind of data it is."""
    if not is_fcc(d) or not d.get("attribution"):
        return None
    return (f"{d['attribution']} Source file dated {d.get('source_file_updated') or 'unknown'}; "
            f"pack built {d.get('pack_generated') or 'unknown'}. Licensee-reported record data from a public register; "
            "not a field measurement and not a coverage or performance guarantee.")


def _render_link_feature(entry) -> str:
    d = entry.data
    kicker = "FIXED SERVICE LINK"
    title = d.get("authorization_number") or d.get("licensee") or "Fixed Service link"
    identity = _field_row_checked(d, "authorization_number", "Authorization number") + _field_row_checked(d, "licensee", "Licensee")
    technical = _field_row_checked(d, "frequencies_mhz", "Frequencies (MHz)") + _field_row_checked(d, "in_service_date", "In-service date")
    a_lat, a_lon = entry.site_a_point or (None, None)
    b_lat, b_lon = entry.site_b_point or (None, None)
    endpoints = (
        _field_row("Site A location", f"{a_lat:.5f}°, {a_lon:.5f}°" if a_lat is not None else None)
        + _field_row("Site B location", f"{b_lat:.5f}°, {b_lon:.5f}°" if b_lat is not None else None)
    )
    provenance = (
        _field_row("Source", d.get("source"))
        + _field_row("Pairing", _pairing_text(d))
        + _field_row("Coverage", d.get("coverage"))
        + _field_row("Data source", _data_source_text(d))
    )
    return (
        f"<div class='kicker'>{_esc(kicker)}</div><h3>{_esc(title)}</h3>"
        + _section_html("Identity", identity) + _section_html("Technical", technical)
        + _section_html("Endpoints", endpoints) + _section_html("Provenance", provenance)
    )


def _render_satellite_feature(entry) -> str:
    d = entry.data
    kicker = (d.get("feature_type") or "Satellite").upper()
    title = d.get("name") or "Satellite"
    identity = _field_row_checked(d, "norad_cat_id", "NORAD catalog number") + _field_row_checked(d, "object_id", "Object ID (COSPAR)")
    technical = _field_row_checked(d, "orbit_category", "Orbit category") + _field_row(
        "Orbital period", f"{d['period_minutes']:.1f} min" if d.get("period_minutes") is not None else None)
    position = (
        _field_row("Latitude", f"{entry.latitude:.4f}°" if entry.latitude is not None else None)
        + _field_row("Longitude", f"{entry.longitude:.4f}°" if entry.longitude is not None else None)
        + _field_row("Altitude", f"{d['altitude_km']:.1f} km" if d.get("altitude_km") is not None else None)
    )
    provenance = (
        _field_row("Source", d.get("source"))
        + _field_row("TLE epoch", f"{d.get('tle_epoch')} -- position accuracy degrades with time since this epoch")
        + _field_row("Coverage", d.get("coverage"))
    )
    return (
        f"<div class='kicker'>{_esc(kicker)}</div><h3>{_esc(title)}</h3>"
        + _section_html("Identity", identity) + _section_html("Technical", technical)
        + _section_html("Position (now)", position) + _section_html("Provenance", provenance)
    )


def _render_ground_station_feature(entry) -> str:
    d = entry.data
    kicker = (d.get("feature_type") or "Ground/Earth Station").upper()
    title = d.get("name") or "Ground/Earth Station"
    identity = (
        _field_row_checked(d, "record_id", "Record ID") + _field_row_checked(d, "licensee", "Operator/owner")
        + _field_row_checked(d, "status", "Status")
    )
    success_rate_row = ""
    if "success_rate" in d:
        sr = d.get("success_rate")
        success_rate_row = _field_row("Success rate (SatNOGS)", f"{sr}%") if isinstance(sr, (int, float)) else \
            f"<tr><td class='fk' width='132'>Success rate (SatNOGS)</td><td class='nd'>{NOT_DETERMINED}</td></tr>"
    technical = (
        _field_row_checked(d, "frequencies_mhz", "Antenna frequencies") + _field_row("Antenna count", d.get("antenna_count"))
        + _field_row_checked(d, "observations", "Observations (SatNOGS)")
        + success_rate_row
        + _field_row_checked(d, "min_horizon_deg", "Station's declared min. horizon", formatter=lambda v: f"{v}°")
    )
    location = (
        _field_row_checked(d, "qthlocator", "Grid locator") + _field_row_checked(d, "altitude_m", "Altitude (m)")
        + _field_row("Latitude", f"{entry.latitude:.4f}°" if entry.latitude is not None else None)
        + _field_row("Longitude", f"{entry.longitude:.4f}°" if entry.longitude is not None else None)
    )
    provenance = (
        _field_row("Source", d.get("source")) + _field_row("Snapshot retrieved", f"{d.get('retrieved_at') or 'date not recorded'} (static snapshot, not a live feed)")
        + _field_row("Coverage", d.get("coverage"))
    )
    return (
        f"<div class='kicker'>{_esc(kicker)}</div><h3>{_esc(title)}</h3>"
        + _section_html("Identity", identity) + _section_html("Technical", technical)
        + _section_html("Location", location) + _section_html("Provenance", provenance)
    )


# ---------------------------------------------------------------------
# Terrestrial Path Clearance result -- Observed/Calculated/Inferred
# sections, same vocabulary as the microwave renderer below (previously
# labeled "Path"/"Result"/"Terrain-Elevation" with no O/C/I type at all --
# see docs/EVIDENCE_EXPORT_AUDIT.md item 2 in the source repository).
# ---------------------------------------------------------------------

def _render_terrestrial(result) -> str:
    r = result.result
    status_color = {"clear": theme.CLEAR, "marginal": theme.MARGINAL,
                    "obstructed": theme.OBSTRUCTED}[r.los_status]
    badge = f"<b style='color:{status_color}'>{_esc((r.near_threshold and 'NEAR THRESHOLD') or r.los_status.upper())}</b>"
    if near_site_text(r):
        badge += f"<p><b>{_esc(near_site_text(r))}</b></p>"
    if heights_by_user(result):
        badge += " (your antenna heights)"

    height_a_note = "from feature attribute" if result.site_a_height_from_feature else "entered by you in the analysis dialog"
    height_b_note = "from feature attribute" if result.site_b_height_from_feature else "entered by you in the analysis dialog"
    source_note = (
        f"<p class='src'>Site A: {_esc(result.site_a_source)}. Site B: {_esc(result.site_b_source)}. "
        f"Height A: {exact(result.site_a_height_m)} m ({height_a_note}). "
        f"Height B: {exact(result.site_b_height_m)} m ({height_b_note}). "
        f"Frequency: {exact(r.frequency_ghz)} GHz ({_esc(frequency_origin_text(result))}).</p>"
    )

    observed = (
        _field_row("Distance (km)", f"{r.distance_km:.2f}") + _field_row("Bearing", f"{r.bearing_deg:.1f}°")
    )
    # Frequency is listed under what it is: Observed only when it is the licence record's own value.
    frequency_row = _field_row("Frequency (GHz)", exact(r.frequency_ghz), frequency_origin_text(result))
    from_record = (getattr(result, "frequency_origin", None) or ("Assumed",))[0] == "Observed"
    if from_record:
        observed += frequency_row
    # Elevation is a reference dataset (the online Copernicus DEM or the raster the user chose), never typed Observed.
    reference = _field_row("Elevation samples", f"{len(r.profile)} points along path ({'Open-Meteo Elevation API, Copernicus DEM GLO-90' if elevation_source.is_online(result) else elevation_source.source_of(result)})")
    calculated = (
        _field_row("First Fresnel radius (critical point)", f"{r.first_fresnel_radius_m:.1f} m")
        + _field_row("Required clearance", f"{pair_text(r.terrain_clearance_m, r.required_clearance_m)[1]} m")
        + _field_row("Terrain clearance", f"{pair_text(r.terrain_clearance_m, r.required_clearance_m)[0]} m")
        + _field_row("Obstruction distance", f"{r.obstruction_distance_km:.1f} km" if r.obstruction_distance_km is not None else None)
        + _field_row("Clearance ratio", ratio_value(r), ratio_meaning(r))
    )
    inferred = _field_row("Status", (r.near_threshold and "NEAR THRESHOLD") or r.los_status.upper()) + _field_row("Explanation", terrain_explanation(r))

    return (
        f"<div class='kicker'>{'SELECTED-FEATURE ANALYSIS'}</div>"
        f"<h3>{_esc(r.link_id)} {badge}</h3>"
        + source_note
        + _section_html("Observed", observed)
        + ("" if from_record else _section_html("Assumed", frequency_row))
        + _section_html("Reference data (DEM)", reference)
        + _section_html("Calculated", calculated)
        + _section_html("Rule-based", inferred)
        + "<p class='caveat'>Calculated via aei_link_clearance (ITU-R P.530 Fresnel-zone / earth-curvature terrain "
          "clearance), unmodified.</p>"
        + "<p class='caveat'>Open the Elevation Profile button below for the full sampled-path chart "
          "(distance vs. ground elevation, Fresnel zone, line of sight).</p>"
    )


# ---------------------------------------------------------------------
# Microwave Weather Exposure result -- Observed/Calculated/Inferred +
# full per-site Weather Evidence, reusing aei-microwave-link-exposure's
# own app.py inspector-panel structure verbatim (field-for-field), with
# the DEMO/SYNTHETIC caveat corrected to this plugin's actual provenance
# (USER_PROVIDED link params, not a demo network).
# ---------------------------------------------------------------------

def _render_weather_evidence_site(rep, precipitation=None) -> str:
    station = rep.nearest_station
    observed = ""
    calculated = ""
    model_rows = ""
    if station is not None:
        precip = f"{station.rain_rate_mm_h:.1f} mm/h" if rep.station_reports_precipitation else "not published by this station"
        observed += _field_row("Nearest ECCC weather station", f"{station.source} (see Weather Evidence layer)")
        observed += _field_row("Station time", station.timestamp)
        observed += _field_row("Station precipitation", precip)
        calculated += _field_row("Station distance", f"{rep.station_distance_km:.1f} km")
    if rep.model_observation is not None:
        model_rows += _field_row("Model precipitation", f"{rep.model_observation.rain_rate_mm_h:.1f} mm/h ({rep.model_observation.source}, weather model, not a station measurement)")
        model_rows += _field_row("Model time", rep.model_observation.timestamp)
        model_rows += _field_row("Precipitation basis", _precip_note((precipitation or {}).get(rep.site.id)))
    else:
        model_rows += _field_row("Model precipitation", "unavailable")
    if rep.radar_observation is not None:
        observed += _field_row("Radar rate", f"{rep.radar_observation.rain_rate_mm_h:.1f} mm/h (estimated, {rep.radar_observation.timestamp})")
    elif not eccc_coverage.covers(rep.site.latitude, rep.site.longitude):
        observed += _field_row("Radar", eccc_coverage.NOT_COVERED)
    elif station is not None:
        observed += _field_row("Radar", "not available for this location/time")
    if rep.precipitation_difference_mm_h is not None:
        calculated += _field_row("Station vs. model difference", f"{rep.precipitation_difference_mm_h:.1f} mm/h")
    elif station is not None:
        calculated += _field_row("Difference", "not calculable (see note)")

    level_color = theme.REPRESENTATIVENESS_COLORS[rep.level]
    level_label = rep.level.replace("_", " ").title()
    interpreted = f"<p><b style='color:{level_color}'>{_esc(level_label)}</b></p><p>{_esc(rep.note)}</p>"
    if rep.level == "insufficient_evidence":
        interpreted += "<p class='caveat'>This is an honest, expected result when nearby evidence is thin -- not an error and not a low-risk result.</p>"

    if station is None:
        body = (
            "<p class='caveat'>No nearby ECCC observing station was available for this location -- no station "
            "reported in the last 90 minutes within the search radius used here, so there is no independent "
            "evidence to compare. The site itself remains available above.</p>"
        )
    else:
        body = (
            _section_html("OBSERVED", observed) + _section_html("MODEL-DERIVED", model_rows)
            + _section_html("CALCULATED", calculated)
            + f"<div class='sec'>INTERPRETED</div>{interpreted}"
        )
    return f"<p><b>{_esc(rep.site.name)}</b></p>{body}"


def _render_endpoint_weather(label, rep, point, precipitation=None) -> str:
    """One link endpoint: what was observed there, the independent evidence
    that corroborates or contradicts it, and how representative it is.

    Every field the previous layout carried is still here -- this groups them
    instead of dropping them, and the endpoint is named once."""
    lat, lon = point or (None, None)
    coords = f"{lat:.5f}, {lon:.5f}" if lat is not None else NOT_DETERMINED
    head = f"<div class='site'>{_esc(label)}<span class='coord'> &nbsp;&middot;&nbsp; {_esc(coords)}</span></div>"
    if rep is None:
        return head + f"<p class='caveat'>{NOT_DETERMINED} &mdash; no weather evidence retrieved for this endpoint.</p>"

    model = rep.model_observation
    observed = ""
    if model is not None:
        observed += _field_row("Temperature", f"{model.temperature_c:.1f} °C" if model.temperature_c is not None else NOT_DETERMINED)
        observed += _field_row("Precipitation", f"{model.rain_rate_mm_h:.1f} mm/h" if model.rain_rate_mm_h is not None else NOT_DETERMINED)
        observed += _field_row("Wind", f"{model.wind_speed_kmh:.1f} km/h" if model.wind_speed_kmh is not None else NOT_DETERMINED)
        observed += _field_row("Model time", model.timestamp)
        observed += _field_row("Source", f"{model.source} (weather model, not a station measurement)")
        observed += _field_row("Precipitation basis", _precip_note((precipitation or {}).get(rep.site.id)))
    else:
        observed += _field_row("Model observation", NOT_DETERMINED, "provider unavailable")
    # Not carried by the providers wired into this analysis -- stated so the
    # absence is explicit rather than looking like an omission.
    observed += _field_row("Humidity", NOT_DETERMINED, "not published by this source")
    observed += _field_row("Pressure", NOT_DETERMINED, "not published by this source")

    station = rep.nearest_station
    independent = ""
    if station is not None:
        independent += _field_row("Nearest ECCC station", station.source)
        independent += _field_row("Station distance", f"{rep.station_distance_km:.1f} km")
        independent += _field_row("Station time", station.timestamp)
        independent += _field_row(
            "Station precipitation",
            f"{station.rain_rate_mm_h:.1f} mm/h" if rep.station_reports_precipitation else NOT_DETERMINED,
            None if rep.station_reports_precipitation else "not published by this station")
    else:
        independent += _field_row("Nearest ECCC station", NOT_DETERMINED,
                                  "none reported in the last 90 minutes within the search radius")
    if rep.model_observation is not None:
        independent += _field_row("Model precipitation (model-derived)",
                                  f"{rep.model_observation.rain_rate_mm_h:.1f} mm/h", rep.model_observation.source)
    if rep.radar_observation is not None:
        independent += _field_row("Radar precipitation", f"{rep.radar_observation.rain_rate_mm_h:.1f} mm/h",
                                  f"estimated, {rep.radar_observation.timestamp}")
    elif not eccc_coverage.covers(rep.site.latitude, rep.site.longitude):
        independent += _field_row("Radar precipitation", NOT_DETERMINED, eccc_coverage.NOT_COVERED)
    elif station is not None:
        independent += _field_row("Radar precipitation", NOT_DETERMINED, "not available for this location/time")
    if rep.precipitation_difference_mm_h is not None:
        independent += _field_row("Station vs. model", f"{rep.precipitation_difference_mm_h:.1f} mm/h")
    elif station is not None:
        independent += _field_row("Station vs. model", NOT_DETERMINED, "not calculable -- see note")

    level_color = theme.REPRESENTATIVENESS_COLORS[rep.level]
    level_label = rep.level.replace("_", " ").title()
    assessment = (
        f"<p><span class='pill' style='color:{level_color}'>{_esc(level_label)}</span></p>"
        f"<p class='note'>{_esc(rep.note)}</p>"
    )
    if rep.level == "insufficient_evidence":
        assessment += ("<p class='caveat'>An honest, expected result when nearby evidence is thin "
                       "-- not an error and not a low-risk result.</p>")

    return (head
            + _sub_section("Model-derived (Open-Meteo)", observed)
            + _sub_section("Independent evidence", independent)
            + "<div class='sub'>Representativeness</div>" + assessment)


def _render_selection_summary(result) -> str:
    """Several features selected: what can be said about the group from the
    records themselves, and a compact listing while the selection is small
    enough to be worth listing. No weather, no per-link analysis."""
    overview = _field_row(f"{result.kind_label} selected", f"{result.count:,}")
    if result.licensees:
        shown = ", ".join(result.licensees[:6])
        more = f" +{len(result.licensees) - 6} more" if len(result.licensees) > 6 else ""
        overview += _field_row("Unique licensees", f"{len(result.licensees):,}", shown + more)
    if result.frequency_range:
        low, high = result.frequency_range
        overview += _field_row("Published frequency range",
                               f"{low:,.1f} - {high:,.1f} MHz" if low != high else f"{low:,.1f} MHz")
    if result.extent_wgs84:
        x0, y0, x1, y1 = result.extent_wgs84
        overview += _field_row("Geographic extent",
                               f"{y0:.3f} to {y1:.3f} lat, {x0:.3f} to {x1:.3f} lon")
    if result.scanned < result.count:
        overview += _field_row("Figures based on", f"the first {result.scanned:,} selected records",
                               "selection capped for responsiveness")

    parts = [
        f"<div class='kicker'>{_esc(result.kind_label.upper())}</div>",
        f"<h3>{result.count:,} selected</h3>",
        _section_html("Overview", overview),
    ]

    if result.count > result.table_limit:
        parts.append(
            "<div class='sec'>Endpoint evidence</div>"
            f"<p>This selection is too large for endpoint-level weather analysis.</p>"
            "<p class='caveat'>Use Records to narrow the selection, or select a single link for the "
            "full investigation. Nothing was fetched for this selection.</p>")
    else:
        parts.append(
            "<div class='sec'>Endpoint evidence</div>"
            "<p>Endpoint-level weather evidence is available when a single link is selected.</p>")
        if result.rows:
            header = "".join(f"<th>{_esc(label)}</th>" for label in result.columns)
            body = "".join(
                "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>"
                for row in result.rows)
            parts.append(f"<div class='sec'>Selected {_esc(result.kind_label.lower())}</div>"
                         f"<table class='grid'><tr>{header}</tr>{body}</table>")

    parts.append("<p class='caveat'>Group figures are read from the selected public records only. "
                 "No weather observation is attributed to a group of links, and no group-level "
                 "condition is inferred.</p>")
    return "".join(parts)


def _render_link_investigation(result) -> str:
    """Fixed Service link identity, the weather evidence at both endpoints, the
    engineering calculation, and what it supports -- in that order."""
    entry = result.entry
    d = entry.data
    exposure = result.exposure
    origins = result.param_origins or {}
    title = d.get("authorization_number") or d.get("licensee") or "Fixed Service link"

    def note_for(key):
        found = origins.get(key)
        return found[0] if found else None

    identity = (_field_row("Authorization", d.get("authorization_number") or NOT_DETERMINED)
                + _field_row("Licensee", d.get("licensee") or NOT_DETERMINED))
    technical = (
        _field_row("Frequency", f"{d.get('frequencies_mhz')} MHz" if d.get("frequencies_mhz") else NOT_DETERMINED,
                   note_for("frequency_ghz"))
        + _field_row("In-service date", d.get("in_service_date") or NOT_DETERMINED)
    )
    a_lat, a_lon = entry.site_a_point or (None, None)
    b_lat, b_lon = entry.site_b_point or (None, None)
    endpoints = (
        _field_row("Site A", f"{a_lat:.5f}, {a_lon:.5f}" if a_lat is not None else NOT_DETERMINED)
        + _field_row("Site B", f"{b_lat:.5f}, {b_lon:.5f}" if b_lat is not None else NOT_DETERMINED)
    )

    parts = [
        "<div class='kicker'>FIXED SERVICE LINK</div>",
        f"<h3>{_esc(title)}</h3>",
        _section_html("Identity", identity),
        _section_html("Technical", technical),
        _section_html("Endpoints", endpoints),
        "<div class='sec'>Weather evidence</div>",
    ]

    if exposure is None and getattr(result, "weather_pending", False):
        parts.append(f"<p><b>{messages.text('I-WEATHER-FETCHING')}</b> This panel updates by itself when it arrives. "
                     "The rest of the record above is complete.</p>")
    elif exposure is None:
        parts.append(f"<p>{NOT_DETERMINED} &mdash; live weather evidence could not be retrieved for this link.</p>"
                     f"<p class='caveat'>{_esc(result.weather_error or 'Weather provider unavailable.')}</p>")
    else:
        reps = list(exposure.representativeness.values())
        parts.append(_render_endpoint_weather("Site A", reps[0] if reps else None, entry.site_a_point, exposure.precipitation))
        parts.append(_render_endpoint_weather("Site B", reps[1] if len(reps) > 1 else None, entry.site_b_point, exposure.precipitation))

        exp = exposure.exposure
        att = exp.attenuation
        withheld = getattr(exposure, "withheld", None)
        calculated = (
            _field_row("Rain rate used", f"{exp.rain_rate_mm_h:.1f} mm/h", f"driver: {exp.source_site_id}")
            + _field_row("Frequency used", f"{att.freq_ghz:.3f} GHz", note_for("frequency_ghz"))
            + _field_row("Polarization", att.polarization, note_for("polarization"))
            + _field_row("Fade margin", f"{exact(exp.link.fade_margin_db)} dB", note_for("fade_margin_db"))
            + _field_row("Path length", f"{att.path_length_km:.2f} km")
            + _field_row("Specific attenuation", f"{att.specific_attenuation_db_km:.4f} dB/km")
            + _field_row("Estimated rain attenuation", f"{db_below_text(exact_attenuation_db(exp), exp.link.fade_margin_db)} dB")
            + _field_row("Exposure ratio", f"{ratio_pct_text(exact_ratio(exp))}% of the fade margin")
            + _field_row("Method", att.method)
        )
        parts.append(_section_html("Calculated exposure", calculated))
        parts.append("<div class='sec'>Assessment</div>")
        parts.append(_assessment_html(exposure))
        parts.append("<table cellpadding='3'>"
                     + _field_row("Hardware condition", NOT_DETERMINED,
                                  "no hardware telemetry input to this analysis")
                     + "</table>")
        if exposure.weather_errors:
            notices = "".join(_field_row(key, message) for key, message in exposure.weather_errors.items())
            parts.append(_section_html("Notices", notices))

    connected_total = (result.connected_site_a or 0) + (result.connected_site_b or 0)
    if connected_total:
        shared = []
        if result.connected_site_a:
            shared.append(f"Site A ({result.connected_site_a})")
        if result.connected_site_b:
            shared.append(f"Site B ({result.connected_site_b})")
        context_rows = (
            _field_row("Connected links", f"{connected_total}")
            + _field_row("Shared endpoint", " · ".join(shared))
        )
        parts.append(_section_html("Network context", context_rows))
        parts.append("<p class='caveat'>Links terminating at this link's own endpoints in the same "
                     "public record, shown on the map for spatial context only. Confirmed shared "
                     "endpoints, never proximity. No fault propagation is inferred and no weather "
                     "was retrieved for them.</p>")
    else:
        parts.append(_section_html("Network context",
                                   _field_row("Connected links", "0",
                                              "no other link in the record shares an endpoint")))

    assumptions = "".join(
        _field_row(key.replace("_", " ").title(), kind_, note)
        for key, (kind_, note) in origins.items()
    )
    provenance = (
        _field_row("Source", d.get("source"))
        + _field_row("Coverage", d.get("coverage"))
        + _field_row("Pairing", "Shared authorization number, two distinct coordinates",
                     "not inferred from proximity or frequency")
        + assumptions
    )
    parts.append(_section_html("Provenance and limitations", provenance))
    parts.append("<p class='caveat'>Weather evidence supports or weakens weather as a plausible contributor. "
                 "It does not determine hardware condition, and it is not an outage prediction.</p>")
    return "".join(parts)


def _assessment_html(result) -> str:
    """The verdict block of a weather result: the severity and Map's observation-only note, or NO DATA with why the verdict is withheld; then the
    reading time it rests on."""
    exp = result.exposure
    withheld = getattr(result, "withheld", None)
    if withheld:
        verdict = (f"<p><span class='pill'>NO DATA</span></p><p>{_esc(withheld)} {weather_freshness.NOT_CURRENT}</p>")
    else:
        verdict = (f"<p><span class='pill' style='color:{theme.SEVERITY_COLORS[exp.severity]}'>{_esc(exp.severity.title())}</span></p>"
                   f"<p>{_esc(exp.operational_note)}</p>")
    reading = weather_freshness.reading_shown(getattr(result, "reading_utc", None))
    return verdict + f"<p class='note'>Weather reading: {_esc(reading)} (the older of the two endpoints).</p>"


def _render_microwave(result) -> str:
    exp = result.exposure
    link = exp.link

    observed = (
        f"<p>{_esc(exp.rain_rate_assumption)}</p>"
        f"<p>Rain rate used: <b>{exp.rain_rate_mm_h:.1f} mm/h</b></p>"
        f"<p class='note'>{_esc(freshness.for_site(result.representativeness, exp.source_site_id))}</p>"
        + (f"<p class='note'>{_esc(_precip_note(result.precipitation.get(exp.source_site_id)))}</p>"
           if result.precipitation.get(exp.source_site_id) else "")
    )
    calculated = (
        f"<p>Method: {_esc(exp.attenuation.method)}</p>"
        f"<pre class='assumption'>{_esc(exp.attenuation.assumption)}</pre>"
        f"<p>Estimated rain attenuation: <b>{db_below_text(exact_attenuation_db(exp), link.fade_margin_db)} dB</b></p>"
        f"<p>Fade margin (link spec): {exact(link.fade_margin_db)} dB</p>"
        f"<p>Exposure ratio: {ratio_pct_text(exact_ratio(exp))}% of the fade margin</p>"
    )
    inferred = (
        _assessment_html(result) +
        f"<p class='caveat'>This link's geometry/frequency/fade margin were entered by the user via the analysis "
        f"dialog ({_esc(link.provenance.value)}), not sourced from license data. The weather driving this "
        f"calculation is a live weather-model value (Open-Meteo, model-derived), not a station measurement.</p>"
    )
    # Rendered as a real Evidence row, not a prose disclaimer -- the engine
    # never determines this for any input, so it stays "Not determined"
    # rather than being upgraded to an inferred value (item 5).
    evidence_status = _field_row("Hardware condition", NOT_DETERMINED + " -- no hardware telemetry input to this analysis")

    parts = [
        "<div class='kicker'>MICROWAVE WEATHER EXPOSURE</div>",
        f"<h3>{_esc(link.site_a.name)} &harr; {_esc(link.site_b.name)}</h3>",
        "<div class='sec'>Model-derived weather (LIVE, Open-Meteo weather model)</div>", observed,
        "<div class='sec'>Calculated exposure (DERIVED)</div>", calculated,
        "<div class='sec'>Rule-based implication</div>", inferred,
        "<div class='sec'>Evidence status</div>", f"<table cellpadding='3'>{evidence_status}</table>",
        "<div class='sec'>Weather Evidence</div>",
    ]
    for rep in result.representativeness.values():
        parts.append(_render_weather_evidence_site(rep, result.precipitation))

    if result.weather_errors:
        parts.append("<div class='sec'>Notices</div><ul>")
        for key, message in result.weather_errors.items():
            parts.append(f"<li>{_esc(key)}: {_esc(message)}</li>")
        parts.append("</ul>")

    parts.append(
        "<p class='caveat'>Weather evidence supports or weakens weather as a plausible contributor. "
        "It is not an outage prediction.</p>"
    )
    return "".join(parts)


# ---------------------------------------------------------------------
# Satellite / Earth-Space Analysis result
# ---------------------------------------------------------------------

def _render_satellite_analysis(result) -> str:
    badge_color = theme.CLEAR if result.visible else theme.OBSTRUCTED
    geometry = (
        _field_row("Elevation angle", f"{result.elevation_deg:.2f}°")
        + _field_row("Azimuth", f"{result.azimuth_deg:.2f}°")
        + _field_row("Slant range", f"{result.slant_range_km:.1f} km")
    )
    return (
        "<div class='kicker'>SATELLITE / EARTH-SPACE ANALYSIS</div>"
        f"<h3>{_esc(result.station_name)} &harr; {_esc(result.satellite_name)} "
        f"<b style='color:{badge_color}'>{'VISIBLE' if result.visible else 'NOT VISIBLE'}</b></h3>"
        + _section_html("Geometry", geometry)
        + f"<p class='caveat'>Method: Geometry only (elevation, slant range, azimuth, visibility) -- SGP4 "
          f"propagation + observer-relative look angles (skyfield). No propagation loss, no link budget, "
          f"no weather exposure -- out of scope for this phase.</p>"
        + f"<p class='caveat'>Minimum elevation mask: {result.min_elevation_mask_deg}° (standard practice "
          f"range is 5-10°; the more conservative end was used since Phase 1 has no per-site "
          f"horizon-obstruction survey).</p>"
        + f"<p class='caveat'>Satellite TLE epoch: {_esc(result.tle_epoch)} -- position accuracy degrades with "
          f"time since this epoch.</p>"
        + "<p class='caveat'>Not exportable: a computed geometry snapshot at this instant, not a raw record.</p>"
    )
