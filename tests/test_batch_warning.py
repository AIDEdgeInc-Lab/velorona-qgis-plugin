"""The end-of-run batch warning: count and cause come from the run's own rows (reasons produced by the real library provider)."""

from pathlib import Path

import requests
from aei_link_clearance import OpenMeteoProvider

from core import batch as B
from core import elevation_source


def reason_for(status, body=b"{}"):
    def fetch(_points):
        response = requests.Response()
        response.status_code, response._content = status, body
        raise requests.exceptions.HTTPError(f"{status} Client Error", response=response)

    try:
        OpenMeteoProvider(fetch=fetch).get_elevations([(49.0, -123.0)])
    except Exception as exc:
        return elevation_source.failure_reason(exc)[0]
    raise AssertionError("the fake service did not fail")


def batch_of(*rows):
    out = [B._base_row(i, B.BatchLink(attrs={"link_id": f"L{i}"}, site_a=None, site_b=None), s, r, transient=t) for i, (s, r, t) in enumerate(rows)]
    return B.BatchResult(rows=out, started_utc="", finished_utc="", max_links=100, fallback_frequency_ghz=None, canceled=False)


OK = ("CLEAR", "", False)


def test_no_warning_without_a_transient_row():
    assert B.transient_warning(batch_of(OK, ("NO DATA", "no usable frequency", False))) == ""


def test_rate_limit_is_counted_and_named():
    limited = ("NO DATA", reason_for(429), True)
    text = B.transient_warning(batch_of(OK, limited, limited, ("NO DATA", "no usable frequency", False)))
    assert text == f"2 of 4 links not analysed. {B.LIMIT_WARNING}"


def test_daily_limit_gets_the_same_message_and_never_says_in_a_minute():
    text = B.transient_warning(batch_of(("NO DATA", reason_for(429, b'{"reason":"Daily API request limit exceeded."}'), True)))
    assert text == f"1 of 1 link not analysed. {B.LIMIT_WARNING}" and "in a minute" not in text


def test_the_limit_wording_is_the_owners_and_only_a_limit_offers_the_dem():
    assert B.LIMIT_WARNING == ("Elevation service limit reached (Open-Meteo free tier, counted per point). Long links use many points. Try again later, or use a local DEM for large batches.")
    assert B.is_limit_reason(reason_for(429)) and not B.is_limit_reason(reason_for(503))
    assert B.hit_limit(batch_of(("NO DATA", reason_for(429), True))) and not B.hit_limit(batch_of(("NO DATA", reason_for(503), True)))


def test_mixed_causes_are_counted_separately():
    text = B.transient_warning(batch_of(("NO DATA", reason_for(429), True), ("NO DATA", reason_for(503), True)))
    assert text.startswith("2 of 2 links not analysed:")
    assert "1 because the elevation service limit was reached" in text
    assert "1 because the elevation service answered a server error" in text


def test_help_readme_and_batch_guide_quote_the_same_warning():
    root = Path(__file__).resolve().parents[1]
    for name in ("README.md", "docs/BATCH_TERRAIN.md"):
        assert B.LIMIT_WARNING in (root / name).read_text(encoding="utf-8"), name
    assert "batchmod.LIMIT_WARNING" in (root / "core/processing/terrain_batch.py").read_text(encoding="utf-8")
