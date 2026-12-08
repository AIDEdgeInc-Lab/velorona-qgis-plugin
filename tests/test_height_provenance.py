"""2.0.1: the evidence label of each antenna-height (and frequency) source, locked. Shared rule with Velorona Map: a value is Observed only when it
comes from a licence record (ISED Fixed Service / FCC ULS) that carries it; a value from the user's own data, or a default, is Assumed.

Before 2.0.1 a layer of the user's own with site_a_height_m / site_b_height_m columns (e.g. Velorona Map's link_template.csv turned into lines)
was labelled Observed in the batch and the single-link flow. No network: a flat elevation provider is passed in."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if "qgis" not in sys.modules:                      # same stub as test_frequency_origin.py: the engine imports QGIS names it does not use here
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
from core import record_source as RS  # noqa: E402
from core.engines import terrestrial as TR  # noqa: E402
from core.validation import NoDataError  # noqa: E402

A, Bpt = (43.29, -79.88), (43.42, -79.88)
ISED_HEIGHT_SOURCE = "ISED Fixed Service record -- ISED SMS Authorization extract column 29; licensee-submitted record value, not a field measurement"
FCC_HEIGHT_SOURCE = "antenna height to centre (FCC field 'Height to Center RAAT'), licensee-reported record value, metres, interpreted as above ground"
ISED = {"id": "ised-fixed-link-1", "authorization_number": "1", "source": "ISED Fixed Service record", "frequencies_mhz": "6175, 6404"}
FCC = {"id": "WQX1-1", "authorization_number": "WQX1-1", "country": "US", "frequencies_mhz": "11245",
       "source": "FCC ULS public access database: Microwave (l_micro), U.S. Federal Communications Commission"}
USER_LAYER = {"link_id": "LAKE-CLEAR", "site_a_lat": 43.29, "site_a_lon": -79.88, "site_b_lat": 43.42, "site_b_lon": -79.88}


class Flat:
    """Elevation provider: flat 100 m terrain, no network."""
    source = "test: flat 100 m terrain"

    def get_elevations(self, points):
        return [100.0] * len(points)


def run(attrs, **override):
    params, _, _ = TR.build_link_params(attrs)
    params.update(override)
    return TR.analyze_link_record(attrs, A, Bpt, params, elevation_provider=Flat())


def labels(res):
    return res.height_origins["a"], res.height_origins["b"]


def test_heights_from_an_ised_licence_record_are_observed_with_the_record_source():
    a, b = labels(run({**ISED, "site_a_height_m": 45.0, "site_b_height_m": 60.0, "height_source": ISED_HEIGHT_SOURCE}))
    assert a == ("Observed", ISED_HEIGHT_SOURCE) and b == ("Observed", ISED_HEIGHT_SOURCE)


def test_heights_from_an_fcc_licence_record_are_observed():
    a, b = labels(run({**FCC, "site_a_height_m": 32.5, "site_b_height_m": 45.0, "height_source": FCC_HEIGHT_SOURCE}))
    assert a[0] == b[0] == "Observed" and a[1] == FCC_HEIGHT_SOURCE


def test_heights_from_a_users_own_layer_are_assumed_user_provided():
    res = run({**USER_LAYER, "site_a_height_m": 40.0, "site_b_height_m": 25.0})
    a, b = labels(res)
    assert a == ("Assumed", "User-provided (layer attribute 'site_a_height_m') -- not a sourced observation")
    assert b == ("Assumed", "User-provided (layer attribute 'site_b_height_m') -- not a sourced observation")
    assert (res.site_a_height_m, res.site_b_height_m) == (40.0, 25.0)        # the user's values are still the ones analysed


def test_a_height_source_column_on_a_non_licence_layer_does_not_make_it_observed():
    a, b = labels(run({**USER_LAYER, "site_a_height_m": 40.0, "site_b_height_m": 25.0, "height_source": ISED_HEIGHT_SOURCE}))
    assert a[0] == b[0] == "Assumed"


def test_a_licence_source_without_a_stated_height_source_is_not_observed():
    """Only Velorona's own loaders write height_source next to a record height; heights without it on an ISED-named row are not the record's."""
    a, b = labels(run({**ISED, "site_a_height_m": 45.0, "site_b_height_m": 60.0}))
    assert a[0] == b[0] == "Assumed" and "User-provided" in a[1]


def test_a_licence_record_without_heights_gives_no_verdict():
    with pytest.raises(NoDataError, match="Antenna height needed at Site A"):
        run(dict(ISED))


def test_heights_the_user_enters_for_a_record_without_them_are_assumed():
    res = run(dict(ISED), site_a_height_m=30.0, site_b_height_m=30.0)
    a, b = labels(res)
    assert a == b == ("Assumed", "User-provided (entered by you in the analysis dialog)")


def test_a_record_height_overridden_by_the_user_is_assumed_and_names_the_record_value():
    a, _ = labels(run({**ISED, "site_a_height_m": 45.0, "site_b_height_m": 60.0, "height_source": ISED_HEIGHT_SOURCE}, site_a_height_m=50.0))
    assert a[0] == "Assumed" and "record's own value is 45 m" in a[1]


def test_frequency_ghz_on_a_users_layer_is_used_per_link_and_assumed():
    res = run({**USER_LAYER, "frequency_ghz": 2.0}, site_a_height_m=30.0, site_b_height_m=30.0)
    assert res.result.frequency_ghz == 2.0
    assert res.frequency_origin == ("Assumed", "User-provided (layer attribute 'frequency_ghz') -- not a sourced observation")


def test_a_licence_record_uses_its_published_frequency_not_a_frequency_ghz_column():
    res = run({**ISED, "frequency_ghz": 2.0}, site_a_height_m=30.0, site_b_height_m=30.0)
    assert res.result.frequency_ghz == pytest.approx(6.404) and res.frequency_origin[0] == "Observed"


def test_is_licence_record():
    assert RS.is_licence_record(ISED) and RS.is_licence_record(FCC)
    assert not RS.is_licence_record(USER_LAYER) and not RS.is_licence_record({"source": "my planning layer"})


# ------------------------------------------------------------------ the batch (Processing) path, a line layer as input

def _batch(attrs, **kw):
    link = B.BatchLink(attrs=attrs, site_a=A, site_b=Bpt, fid=7)
    analyze = lambda at, a, b, p: TR.analyze_link_record(at, a, b, p, elevation_provider=Flat())   # noqa: E731
    return B.run_batch([link], analyze=analyze, build_params=TR.build_link_params, **kw).rows[0]


def test_batch_row_from_a_users_layer_is_assumed_uses_link_id_and_its_own_frequency():
    row = _batch({**USER_LAYER, "site_a_height_m": 40.0, "site_b_height_m": 25.0, "frequency_ghz": 5.8})
    assert row.status != B.NO_DATA, row.reason
    assert (row.site_a_height_origin, row.site_b_height_origin, row.frequency_origin) == ("Assumed", "Assumed", "Assumed")
    assert row.link_id == "LAKE-CLEAR" and row.frequency_ghz == 5.8


def test_batch_row_from_a_licence_record_keeps_observed():
    row = _batch({**ISED, "site_a_height_m": 45.0, "site_b_height_m": 60.0, "height_source": ISED_HEIGHT_SOURCE})
    assert (row.site_a_height_origin, row.site_b_height_origin, row.frequency_origin) == ("Observed", "Observed", "Observed")
    assert row.link_id == "ised-fixed-link-1"


def test_batch_row_from_a_users_layer_without_any_frequency_is_still_no_data():
    row = _batch({**USER_LAYER, "site_a_height_m": 40.0, "site_b_height_m": 25.0})
    assert row.status == B.NO_DATA and "no fallback frequency" in row.reason
