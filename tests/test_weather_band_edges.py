"""2.1.2: a number shown beside a weather status never contradicts it. The unrounded value decides the status (unchanged); display only takes as many
decimals as it needs to stay on the same side of 30 %, 70 % and the whole fade margin. Brief, evidence CSV and Excel are checked together."""
import math

import pytest
from presentation_fixtures import weather_at
from xlsx_reader import read_workbook

from core import export
from core.presentation import weather as W
from core.presentation.bands import db_below_text, fade_left_text, ratio_pct_text
from core.presentation.model import AT_RISK, CLEAR, CRITICAL, WATCH

M = 32.0
EDGES = [(9.59, CLEAR), (9.599, CLEAR), (9.6, WATCH), (9.601, WATCH), (22.39, WATCH), (22.3996, WATCH), (22.4, AT_RISK), (22.401, AT_RISK),
         (31.996, AT_RISK), (31.99999, AT_RISK), (32.0, CRITICAL), (32.0001, CRITICAL), (32.004, CRITICAL), (40.0, CRITICAL)]


def band(x):
    return sum(x >= e for e in (0.3, 0.7, 1.0))


def shown_band(text, margin):
    """The band a shown dB text puts a reader in: a number, or "<x" / ">x" meaning just under / over x."""
    if text[0] == "<":
        return band((float(text[1:]) - 1e-9) / margin)
    if text[0] == ">":
        return band((float(text[1:]) + 1e-9) / margin)
    return band(float(text) / margin)


def _surfaces(db, margin=M):
    res = weather_at(db, margin)
    brief = W.exposure_brief(res)
    csv = export.result_to_csv(res)
    return brief, csv, str(read_workbook(export.result_to_xlsx(res)))


@pytest.mark.parametrize("db,status", EDGES)
def test_every_shown_value_stays_in_the_band_of_the_status(db, status):
    brief, csv, book = _surfaces(db)
    assert brief.status == status
    shown = brief.key_facts[1].value.removesuffix(" dB")
    assert shown_band(shown, M) == band(db / M), shown
    assert f"({shown} dB)" in brief.reason
    left = brief.key_facts[2].value.removesuffix(" dB")
    if shown[0] not in "<>":
        assert (float(left) > 0) == (db < M) or (db > M and float(left) == 0)          # a remainder below the margin never reads 0.0
        assert float(left) == pytest.approx(M - float(shown), abs=1e-6)
    csv_db = db_below_text(db, M)
    assert f"{csv_db} dB" in csv and shown_band(csv_db, M) == band(db / M)
    assert f"{ratio_pct_text(db / M)}% of the fade margin" in csv
    assert shown_band(ratio_pct_text(db / M), 100.0) == band(db / M)
    for body in (csv, book):
        assert status in body and f"{csv_db} dB" in body
        assert "larger than the fade margin" not in body


def test_the_reported_cases_read_correctly():
    under, equal = W.exposure_brief(weather_at(31.996)), W.exposure_brief(weather_at(32.0))
    assert (under.status, under.key_facts[1].value, under.key_facts[2].value) == (AT_RISK, "31.996 dB", "+0.004 dB")
    assert (equal.status, equal.key_facts[1].value, equal.key_facts[2].value) == (CRITICAL, "32.0 dB", "0.0 dB")
    assert "meets or exceeds the fade margin (32 dB)" in equal.reason
    assert W.exposure_brief(weather_at(22.39)).key_facts[1].value == "22.39 dB"
    assert ratio_pct_text(22.39 / 32) == "69.97" and ratio_pct_text(math.nextafter(0.7, 0)) == "<70"


@pytest.mark.parametrize("margin", [32.0, 32.5, 32.004, 17.3, 1.0])
def test_values_next_to_every_edge_for_other_margins(margin):
    for edge in (0.3, 0.7, 1.0):
        for delta in (-1e-3, -1e-6, -1e-9, 0.0, 1e-9, 1e-6, 1e-3):
            db = edge * margin + delta
            for d in (1, 2):
                text = db_below_text(db, margin, d)
                assert shown_band(text, margin) == band(db / margin), (db, margin, d, text)
                if text[0] in "<>":
                    continue
                assert float(text) == round(db, len(text.partition(".")[2]))     # an ordinary rounding, never a truncation
                if abs(delta) > 1e-6:
                    assert float(text) / margin != pytest.approx(edge, abs=1e-12)     # a value off an edge never reads as the edge
                left = float(fade_left_text(text, margin))
                assert left == pytest.approx(margin - float(text), abs=5e-6)
    assert f"{margin:g}" in W.exposure_brief(weather_at(margin / 2, margin)).reason


def test_ordinary_values_keep_their_usual_precision():
    b = W.exposure_brief(weather_at(12.3456))
    assert (b.key_facts[1].value, b.key_facts[2].value) == ("12.3 dB", "+19.7 dB")
    assert db_below_text(12.345678, M) == "12.35"
