"""Evidence standard Stage 1 (as Velorona Map): a weather verdict needs current readings; the result sentences state numbers only."""

import csv
import io
from datetime import datetime, timezone
from types import SimpleNamespace

from core import weather_freshness as F
from core import wording
from core.presentation.model import type_label
from core.presentation.weather import weather_status

NOW = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc).timestamp()


def test_two_current_readings_keep_the_verdict_and_the_older_one_is_shown():
    assert F.endpoint_reading([("2026-12-09T12:00", -18000), ("2026-12-09T16:30", 0)], NOW) == ("2026-12-09T16:30:00Z", None)


def test_a_reading_older_than_two_hours_withholds_and_says_its_age():
    assert F.endpoint_reading([("2026-12-09T14:45", 0), ("2026-12-09T17:45", 0)], NOW)[1] == "Reading 3 h old (14:45 UTC). Weather verdict withheld."
    assert F.endpoint_reading([("2026-12-08T23:00", 0)] * 2, NOW)[1] == "Reading 19 h old (2026-12-08 23:00 UTC). Weather verdict withheld."


def test_exactly_two_hours_is_current():
    assert F.endpoint_reading([("2026-12-09T16:00", 0)] * 2, NOW)[1] is None


def test_no_time_no_offset_or_a_future_time_withholds():
    for readings in ([("", 0), ("2026-12-09T17:00", 0)], [("2026-12-09T17:00", None)] * 2, [("2026-12-09T19:30", 0)] * 2, []):
        assert F.endpoint_reading(readings, NOW) == (None, F.UNDATED)


def test_a_withheld_verdict_is_no_data_even_when_the_numbers_would_be_critical():
    exposure = SimpleNamespace(severity="high", attenuation=SimpleNamespace(predicted_attenuation_db=40.0), link=SimpleNamespace(fade_margin_db=32.0))
    assert weather_status(exposure)[0] == "CRITICAL"
    assert weather_status(exposure, "Reading 3 h old (14:45 UTC). Weather verdict withheld.")[:2] == (
        "NO DATA", "Reading 3 h old (14:45 UTC). Weather verdict withheld.")


def test_obstructed_and_marginal_sentences_have_no_consequence():
    obstructed = SimpleNamespace(near_threshold=False, los_status="obstructed", clearance_ratio=-1.0, obstruction_distance_km=4.2, terrain_clearance_m=-12.4)
    assert wording.terrain_explanation(obstructed) == "Obstructed -- the ground model is 12 m above the line of sight (~4.2 km from Site A)."
    marginal = SimpleNamespace(near_threshold=False, los_status="marginal", clearance_ratio=0.76)
    assert wording.terrain_explanation(marginal) == "Marginal -- 24% below the 60% first Fresnel clearance figure used here."


def test_only_inferred_is_renamed():
    assert type_label("Inferred") == "Rule-based" and type_label("Observed") == "Observed"
