"""2.1.2 freeze: shown numbers on the terrain, weather and history surfaces never contradict the status decided on the unrounded value, are ordinary
roundings (never truncated), and machine-readable values keep their precision."""
import dataclasses

import pytest
from presentation_fixtures import terrain_result, weather_at

from core import batch, export, history_capture as CAP, history_changes, history_view
from core import history_store as H
from core.presentation import terrain as T, workbook
from core.presentation.edges import edge_text, pair_text
from core.presentation.model import AT_RISK, CLEAR, CRITICAL, WATCH

NOW = H.parse_utc("2026-10-07T00:10:00Z")
REQUIRED = 12.0


def at_ratio(ratio):
    """A real terrain result with the clearance set to ``ratio`` x the requirement; class and fraction follow the library's own rules."""
    res = terrain_result()
    share = ratio * 0.6
    cls = "clear" if share >= 0.6 else "marginal" if share >= 0.3 else "obstructed"
    res.result = dataclasses.replace(res.result, required_clearance_m=REQUIRED, terrain_clearance_m=ratio * REQUIRED, clearance_ratio=ratio,
                                     percent_fresnel_clear=share, los_status=cls, near_threshold=False,
                                     first_fresnel_radius_m=REQUIRED / 0.6,
                                     obstruction_distance_km=None if cls == "clear" else 5.0)
    return res


CASES = [(0.4999, CRITICAL), (0.5, AT_RISK), (0.5001, AT_RISK), (0.999, AT_RISK), (0.99999, AT_RISK), (1.0, WATCH), (1.001, WATCH),
         (1.299, WATCH), (1.29999, WATCH), (1.3, CLEAR), (1.3001, CLEAR), (-0.0001, CRITICAL)]


def side(x, edge):
    return x >= edge - 1e-12


@pytest.mark.parametrize("ratio,status", CASES)
def test_terrain_numbers_stay_on_the_status_side(ratio, status):
    res = at_ratio(ratio)
    brief = T.terrain_brief(res)
    assert brief.status == status
    text = T.ratio_value(res.result).rstrip("×")
    for edge in (0.0, 0.5, 1.0, 1.3):
        assert side(float(text), edge) == side(ratio, edge), (ratio, text)
        assert float(text) != edge or ratio == edge
    have, need = (f.value.removesuffix(" m") for f in brief.key_facts[1:3])
    assert (float(have) >= float(need)) == (ratio >= 1.0), (have, need)
    margin = brief.key_facts[3].value.removesuffix(" m")
    assert (float(margin) < 0) == (ratio < 1.0) and (float(margin) == 0) == (ratio == 1.0)
    csv = export.result_to_csv(res)
    assert f"{text}× the required minimum" in csv or ratio == float("inf")
    sheet = workbook._link_analysis(workbook.context_for(res))
    cells = {row[0]: row[1] for row in sheet.rows[2:]}
    for label, raw, edges in (("Clearance ratio", ratio, (0.0, 0.5, 1.0, 1.3)), ("Clearance margin", ratio * REQUIRED - REQUIRED, (0.0,))):
        cell = cells[label]
        assert cell.value == pytest.approx(raw, abs=1e-12)                       # the cell keeps the full value
        places = len(cell.fmt.split(";")[0].partition(".")[2])
        for edge in edges:
            assert side(round(cell.value, places), edge) == side(raw, edge), (label, cell.fmt, raw)


def test_the_reported_terrain_case():
    res = at_ratio(0.999)
    assert T.ratio_value(res.result) == "0.999×"
    assert pair_text(0.999 * REQUIRED, REQUIRED) == ("11.99", "12.00")
    assert T.ratio_value(at_ratio(0.82).result) == "0.82×"                          # ordinary values are unchanged


def test_batch_keeps_raw_numbers_and_truthful_text():
    row = batch._row_from_result(1, batch.BatchLink(fid=1, attrs={"authorization_number": "X"}, site_a=(43.7, -79.4), site_b=(43.8, -79.2)), at_ratio(0.999))
    assert row.clearance_ratio == 0.999 and row.clearance_ratio_text == "0.999×" and row.status == AT_RISK


def test_an_inequality_replaces_digits_that_cannot_tell(): 
    assert edge_text(31.9999999 / 32, (1.0,), 1, scale=32) == "<32"
    assert edge_text(31.996 / 32, (1.0,), 1, scale=32) == "31.996"


@pytest.mark.parametrize("db,status,ratio_shown", [(9.599, CLEAR, "0.29997"), (9.6, WATCH, "0.30"), (22.39, WATCH, "0.6997"),
                                                   (22.4, AT_RISK, "0.70"), (31.996, AT_RISK, "0.9999"), (32.0, CRITICAL, "1.00")])
def test_history_keeps_full_precision_and_shows_the_right_band(tmp_path, db, status, ratio_shown):
    res = weather_at(db)
    res.utc_offsets = {"A": -14400, "B": -14400}
    store = H.HistoryStore(str(tmp_path / "h.sqlite"), clock=lambda: NOW)
    records, _ = CAP.records_from_result(res, store, NOW)
    store.add_many(records)
    kept = {r.metric: r for r in store.records() if r.derived}
    assert kept["exposure_ratio"].value == db / 32 and kept["rain_attenuation_estimate"].value == db
    assert kept["status"].value == status
    html = history_view.timeline_html(store.records(), NOW)
    assert f"<b>{ratio_shown}</b>" in html
    if db == 31.996:
        assert "<b>31.996</b>" in html and "<b>32.0</b>" not in html
    c = history_changes.contract()                                     # the shared contract writes CSV numbers with up to 6 decimals
    assert c.format_number(db / 32) in c.to_csv([r.to_dict() for r in store.records()])


def test_history_change_sentences_use_the_same_text(tmp_path):
    store = H.HistoryStore(str(tmp_path / "h.sqlite"), clock=lambda: NOW)
    for hour, db in (("19", 22.4), ("20", 22.39)):
        res = weather_at(db)
        res.utc_offsets = {"A": -14400, "B": -14400}
        for site in res.representativeness.values():
            object.__setattr__(site.model_observation, "timestamp", f"2026-10-06T{hour}:00")
        store.add_many(CAP.records_from_result(res, store, NOW)[0])
    records = store.records()
    link = next(r.entity_id for r in records if r.metric == "exposure_ratio")
    summary = history_changes.compute_changes(records, link, NOW, 1, entity_label="L")
    text = " ".join(history_changes.sentences(summary, known_margins=history_changes.margins(records)))
    assert "0.6997 ratio now, 0.70 ratio" in text and "22.39 dB now, 22.4 dB" in text
