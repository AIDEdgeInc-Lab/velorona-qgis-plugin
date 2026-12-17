"""2.0.1: Velorona Map's link_template.csv as batch input (core.batch.run_csv_batch). No network: a deterministic terrain provider.

The files in tests/fixtures/csv_batch/ are byte copies of the Map's web/link_template.csv and web/sample_links.csv (Map main fb5636e) plus this
repo's rejections.csv; parity/csv_batch/csv_batch_parity.py runs the same files through the Map's own batch and compares every field."""
import csv
import io
import math
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if "qgis" not in sys.modules:
    try:
        import qgis.core  # noqa: F401
    except ImportError:
        class _P:
            def __init__(self, *a, **k): pass
        _q, _qc = types.ModuleType("qgis"), types.ModuleType("qgis.core")
        for _n in ("QgsCoordinateReferenceSystem", "QgsCoordinateTransform", "QgsProject"):
            setattr(_qc, _n, _P)
        _q.core = _qc
        sys.modules["qgis"], sys.modules["qgis.core"] = _q, _qc

from core import batch as B  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "csv_batch")
USER = "User-provided (batch input file) -- not a sourced observation"


class Terrain:
    source = "test: deterministic terrain"

    def get_elevations(self, points):
        return [120 + 60 * math.sin(la * 7.3) + 45 * math.cos(lo * 5.1) + 25 * math.sin((la + lo) * 17.0) for la, lo in points]


def run(name_or_text):
    text = open(os.path.join(FIX, name_or_text), encoding="utf-8").read() if name_or_text.endswith(".csv") else name_or_text
    return B.run_csv_batch(text, elevation_provider=Terrain())


def test_the_maps_template_runs_with_its_own_link_id_and_frequency():
    rows = run("link_template.csv").rows
    assert len(rows) == 1 and rows[0].link_id == "EXAMPLE-replace-or-delete-this-row" and rows[0].source_row == 2
    assert rows[0].status in B.RESULT_STATUSES and rows[0].frequency_ghz == 6.0
    assert (rows[0].site_a_height_m, rows[0].site_b_height_m) == (30.0, 30.0)


def test_the_maps_sample_links_give_the_known_statuses():
    rows = {r.link_id: r for r in run("sample_links.csv").rows}
    assert list(rows) == ["LAKE-CLEAR", "CN-TOWER-SHORT", "ESCARPMENT-MED", "ESCARPMENT-LOW"]
    assert [r.frequency_ghz for r in rows.values()] == [2.0, 5.8, 5.8, 5.8]           # each row's own frequency, not one fallback for the run
    assert rows["ESCARPMENT-LOW"].status == "CRITICAL"                                 # as the Map's cross-check (same terrain function)
    assert all(rows[k].status == "CLEAR" for k in ("LAKE-CLEAR", "CN-TOWER-SHORT", "ESCARPMENT-MED"))


def test_every_csv_value_is_assumed_user_provided_never_observed():
    for r in run("sample_links.csv").rows:
        assert (r.site_a_height_origin, r.site_b_height_origin, r.frequency_origin) == ("Assumed", "Assumed", "Assumed")


def test_the_source_text_is_the_maps_wording():
    from core.engines import terrestrial
    links, _ = B.links_from_csv(open(os.path.join(FIX, "sample_links.csv"), encoding="utf-8").read())
    res = terrestrial.analyze_link_record(links[0].attrs, links[0].site_a, links[0].site_b, B._csv_params(links[0].attrs)[0],
                                          elevation_provider=Terrain(), user_where=B.CSV_USER_WHERE)
    assert res.height_origins["a"] == ("Assumed", USER) and res.height_origins["b"] == ("Assumed", USER)
    assert res.frequency_origin == ("Assumed", USER)


def test_rejected_rows_are_reported_with_row_number_and_reason_never_dropped():
    rows = run("rejections.csv").rows
    by_row = {r.source_row: r for r in rows}
    assert {r.link_id for r in rows if r.status != B.NO_DATA} == {"OK-1", "OK-2"}
    assert sorted(r.source_row for r in rows if r.status == B.NO_DATA) == [3, 4, 5, 6, 7, 8, 9, 10, 11]
    assert "already used on row 2" in by_row[3].reason
    assert "same point" in by_row[4].reason
    assert "coordinate out of range" in by_row[5].reason and "latitude comes before longitude" in by_row[5].reason
    assert "not a finite number" in by_row[7].reason                                   # 'nan' parses as a float; still refused
    assert "empty link_id" in by_row[8].reason
    assert by_row[9].link_id == "HEIGHT-ZERO" and by_row[10].link_id == "FREQ-HIGH"   # range checks: NO DATA at the analysis boundary
    assert len(rows) == 11                                                               # every data row is in the output


def test_a_file_without_the_required_columns_is_refused_as_a_whole():
    with pytest.raises(B.CsvInputError, match="Missing required column"):
        B.run_csv_batch("link_id,lat,lon\nX,1,2\n")
    with pytest.raises(B.CsvInputError, match="empty"):
        B.run_csv_batch("   \n")


def test_a_utf8_bom_from_excel_is_accepted():
    text = "﻿" + open(os.path.join(FIX, "link_template.csv"), encoding="utf-8").read()
    assert run(text).rows[0].status in B.RESULT_STATUSES


def test_the_csv_export_has_source_row_and_the_csv_preamble():
    out = B.batch_to_csv(run("rejections.csv"))
    assert "Input: a link_template.csv file" in out and "never Observed" in out
    table = list(csv.reader(io.StringIO("\n".join(ln for ln in out.splitlines() if not ln.startswith("#")))))
    assert table[0] == B.COLUMNS and table[0][-3:] == ["source_row", "licence_expiry_date", "licence_review"]
    assert [r[B.COLUMNS.index("source_row")] for r in table[1:]] == ["2", "9", "10", "12", "3", "4", "5", "6", "7", "8", "11"]   # analysed rows in file order, then rejected rows (as the Map lists them)


def test_the_fixture_copies_are_the_maps_files_when_a_map_checkout_is_present():
    web = os.path.join(os.environ.get("MAP_REPO") or os.path.expanduser("~/velorona-repos/aei-link-clearance"), "web")
    if not os.path.exists(os.path.join(web, "sample_links.csv")):
        pytest.skip("no Map checkout")
    for name in ("link_template.csv", "sample_links.csv"):
        assert open(os.path.join(web, name), "rb").read() == open(os.path.join(FIX, name), "rb").read(), name
