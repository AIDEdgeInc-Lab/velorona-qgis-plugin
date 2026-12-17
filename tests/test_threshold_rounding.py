"""Exposure bands are applied to unrounded values (calculation version 2); displayed numbers never cross a band the stored value does not."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.presentation import bands  # noqa: E402
from core.presentation.model import AT_RISK, CLEAR, CRITICAL, WATCH  # noqa: E402
from core.presentation.weather import weather_status  # noqa: E402


def exposure(att_exact, fade=32.0, severity=None, with_exact=True):
    ratio = att_exact / fade
    sev = severity or ("high" if ratio >= 0.7 else "moderate" if ratio >= 0.3 else "low")
    att = SimpleNamespace(predicted_attenuation_db=round(att_exact, 2))
    if with_exact:
        att.exact_attenuation_db = att_exact
    e = SimpleNamespace(attenuation=att, link=SimpleNamespace(fade_margin_db=fade), exposure_ratio=round(ratio, 3), severity=sev)
    if with_exact:
        e.exposure_ratio_exact = ratio
    return e


@pytest.mark.parametrize("ratio,status", [
    (0.3 - 1e-6, CLEAR), (0.3, WATCH), (0.7 - 1e-6, WATCH), (0.7, AT_RISK), (1 - 1e-6, AT_RISK), (1.0, CRITICAL), (1 + 1e-6, CRITICAL)])
def test_status_at_each_edge(ratio, status):
    assert weather_status(exposure(ratio * 32.0))[0] == status


def test_31_996_dB_of_32_is_not_critical_and_not_shown_as_32():
    e = exposure(31.996)
    assert weather_status(e)[0] == AT_RISK
    assert bands.db_below_text(31.996, 32.0) == "31.996"


def test_22_39_of_32_shows_69_97_percent():
    assert bands.ratio_pct_text(22.39 / 32) == "69.97"
    assert bands.ratio_pct_text(0.7) == "70.0"
    assert float(bands.ratio_pct_text(0.2999999)) < 30.0   # shown below the 30% edge, as it is


@pytest.mark.parametrize("edge", [0.3, 0.7, 1.0])
@pytest.mark.parametrize("d", [1e-3, 1e-5, 1e-8, 0, -1e-8, -1e-5, -1e-3])
def test_display_keeps_the_band(edge, d):
    r = edge + d
    text = bands.ratio_pct_text(r)
    if text[0] in "<>":
        assert text == f"{'<' if r < edge else '>'}{edge * 100:g}" and (r < edge) == (text[0] == "<")
    else:
        assert bands._band(float(text) / 100) == bands._band(r), (r, text)


def test_an_older_library_without_the_exact_fields_behaves_as_before():
    e = exposure(31.996, with_exact=False)
    assert bands.exact_attenuation_db(e) == e.attenuation.predicted_attenuation_db
    assert bands.exact_ratio(e) == e.exposure_ratio
