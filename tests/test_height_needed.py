"""No terrain verdict on an antenna height nobody gave: no default, tower structure height not used, FCC record heights read."""
import gzip
import json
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

from core import validation as V  # noqa: E402
from core.countries import usa  # noqa: E402
from core.presentation.terrain import terrain_status  # noqa: E402
from core.engines import terrestrial as TR  # noqa: E402
from core.validation import NoDataError  # noqa: E402
import usa_pack_builder  # noqa: E402


def test_no_height_is_pre_filled():
    assert [p["default"] for p in TR.PARAM_SPEC if p["key"].endswith("_height_m")] == [None, None]
    params, _, _ = TR.build_link_params({"id": "x", "frequencies_mhz": "11000"})
    assert params["site_a_height_m"] is None and params["site_b_height_m"] is None


def test_missing_height_gives_no_verdict():
    reasons = V.terrain_input_reasons(44, -79, 45, -80, None, 30, 11)
    assert len(reasons) == 1 and reasons[0].startswith("Antenna height needed at Site A")
    with pytest.raises(NoDataError):
        TR.analyze_endpoints(44, -79, 45, -80, {"site_a_height_m": None, "site_b_height_m": None, "frequency_ghz": 11}, "x")


@pytest.mark.parametrize("heights_block, expected", [({"field": "FCC AN height to centre"}, (48.8, None)), (None, (None, None))])
def test_us_pack_record_heights_are_read(tmp_path, heights_block, expected):
    index = {"pack": "us-fcc-uls-micro", "schema": "velorona.us-fcc-uls-micro/1", "tile_degrees": 1, "attribution": "FCC", "source_file_updated": "2026-09-27",
             "generated_date": "2026-12-07", "source": {}, "counts": {"links": 1}, "tiles": {"43_-80": [2, 1]}}
    if heights_block:
        index["heights"] = heights_block
    tile = {"sites": [{"i": "s1", "la": 43.1, "lo": -79.5, "c": [], "l": []}, {"i": "s2", "la": 43.2, "lo": -79.4, "c": [], "l": []}],
            "links": [{"i": "l1", "c": "WX", "k": 1, "a": 0, "b": 1, "f": [11000.0], "ha": 48.8}]}
    (tmp_path / "tiles").mkdir()
    (tmp_path / "index.json").write_text(json.dumps(index))
    (tmp_path / "tiles" / "43_-80.json.gz").write_bytes(gzip.compress(json.dumps(tile).encode()))
    link = usa.make_provider(str(tmp_path)).load_bbox((-79.9, 43.05, -79.1, 43.9)).links[0]
    assert (link["site_a_height_m"], link["site_b_height_m"]) == expected
    assert bool(link["height_source"]) == bool(heights_block)


class Ground:
    source = "test"

    def __init__(self, block=()):
        self.block, self.asked = set(block), 0

    def get_elevations(self, points):
        self.asked = len(points)
        return [160.0 if i in self.block else 100.0 for i in range(len(points))]


def terrain(km, block=()):
    ground = Ground(block)
    params = {"site_a_height_m": 20.0, "site_b_height_m": 20.0, "frequency_ghz": 11.0}
    return TR.analyze_endpoints(44.0, -79.0, 44.0 + km / 111.195, -79.0, params, "t", ground), ground


@pytest.mark.parametrize("km, n", [(5, 50), (20, 101), (93, 466), (150, 500)])
def test_samples_about_every_200_m(km, n):
    assert abs(terrain(km)[1].asked - n) <= 1


def test_near_antenna_ground_alone_gives_watch_not_red():
    result, _ = terrain(10, block=[1])
    status, reason, _ = terrain_status(result)
    assert status == "WATCH" and reason.startswith("Check near-site obstruction")
    assert terrain_status(terrain(10, block=[5])[0])[0] == "CRITICAL"


@pytest.mark.parametrize("extra, varies", [({"hv": 1}, True), ({}, False)])
def test_us_pack_says_when_a_licence_files_several_heights(tmp_path, extra, varies):
    pack = usa_pack_builder.tiles()
    pack["40_-106"]["links"][0].update(ha=48.8, hb=30.0, **extra)
    idx = usa_pack_builder.index(pack, heights={"field": "FCC AN height to centre"})
    link = usa.UsaPackProvider(usa_pack_builder.write_pack(tmp_path, pack, idx)).load_bbox((-106.0, 40.0, -105.0, 40.9)).links[0]
    assert ("more than one antenna height" in link["height_source"]) is varies
