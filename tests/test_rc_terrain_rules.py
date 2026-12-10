"""The decided point, the near-antenna note and the status-line qualifiers. SYNTHETIC ground; no network, no QGIS."""
import types

import pytest

aei = pytest.importorskip("aei_link_clearance")

from core.presentation.terrain import critical_point, outcome_note, terrain_explanation, terrain_status  # noqa: E402
from core.terrain_rules import apply_near_site_rule, near_site_text  # noqa: E402

TYPED = ("Assumed", "User-provided (entered by you in the analysis dialog)")
RECORD = ("Observed", "FCC ULS AN 'Height to Center RAAT'")
LAYER = ("Assumed", "User-provided (your data) -- not a sourced observation")


class Ground:
    source = "test"

    def __init__(self, bumps):
        self.bumps = bumps          # {sample index (negative counts from Site B): ground height}

    def get_elevations(self, points):
        out = [100.0] * len(points)
        for i, height in self.bumps.items():
            out[i] = height
        return out


def run(bumps, km=10.0):
    return apply_near_site_rule(aei.analyze_link("t", 44.0, -79.0, 60.0, 44.0 + km / 111.195, -79.0, 60.0, 11.0, n_samples=101,
                                                 elevation_provider=Ground(bumps)))


def wrapped(r, a=RECORD, b=RECORD):
    return types.SimpleNamespace(result=r, height_origins={"a": a, "b": b}, site_a_height_from_feature=False, site_b_height_from_feature=False)


@pytest.mark.parametrize("index", [1, -2])
def test_the_critical_point_is_the_one_that_decided_not_the_near_antenna_one(index):
    r = run({index: 200.0})
    point = critical_point(r)
    assert point.clearance_m == pytest.approx(r.terrain_clearance_m) and point.percent_fresnel_clear == pytest.approx(r.percent_fresnel_clear)
    assert 0.2 < point.distance_from_a_km < r.distance_km - 0.2
    assert terrain_status(r)[0] == "WATCH"


def test_the_near_antenna_note_stays_on_an_orange_verdict():
    r = run({1: 200.0, 50: 155.0})
    got = terrain_status(r)
    assert got[0] == "AT RISK" and near_site_text(r)
    assert got[1].startswith(near_site_text(r) + " Rest of the path: ")
    assert terrain_explanation(r).startswith(near_site_text(r))
    assert critical_point(r).distance_from_a_km == pytest.approx(r.distance_km / 2)


def test_a_red_verdict_has_no_near_antenna_note_like_the_map():
    # The note is given only when the near-antenna ground is WORSE than what decided; nothing is worse than obstructed.
    r = run({1: 200.0, 50: 170.0})
    assert terrain_status(r)[0] == "CRITICAL" and near_site_text(r) == ""
    assert critical_point(r).distance_from_a_km == pytest.approx(r.distance_km / 2)


def test_the_status_line_says_whose_heights_were_used():
    r = run({})
    assert outcome_note(wrapped(r)) == ""
    assert outcome_note(wrapped(r, TYPED, RECORD)) == "(your antenna heights)"
    assert outcome_note(wrapped(r, RECORD, ("Assumed", "User override via analysis dialog: the record's own value is 30 m"))) == "(your antenna heights)"
    assert outcome_note(wrapped(r, LAYER, LAYER)) == ""           # a column of the user's own layer is not typed here (the Map's CSV runs)
    two_sites = types.SimpleNamespace(result=r, site_a_height_from_feature=False, site_b_height_from_feature=False)
    assert outcome_note(two_sites) == "(your antenna heights)"


def test_qualifiers_come_in_the_maps_order():
    r = run({1: 200.0})
    assert outcome_note(wrapped(r, TYPED, TYPED)).endswith("(check near-site obstruction) (your antenna heights)")
