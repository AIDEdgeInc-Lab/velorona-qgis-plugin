"""The end-of-run batch warning: count and cause come from the run's own rows (reasons produced by the real library provider)."""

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
    assert text.startswith("2 of 4 links not analysed: the elevation service is rate-limiting (HTTP 429). Re-run in a minute.")
    assert "cached while QGIS stays open" in text


def test_daily_limit_does_not_say_in_a_minute():
    text = B.transient_warning(batch_of(("NO DATA", reason_for(429, b'{"reason":"Daily API request limit exceeded."}'), True)))
    assert "daily request limit is used up (HTTP 429). Re-run after 00:00 UTC." in text and "in a minute" not in text


def test_mixed_causes_are_counted_separately():
    text = B.transient_warning(batch_of(("NO DATA", reason_for(429), True), ("NO DATA", reason_for(503), True)))
    assert text.startswith("2 of 2 links not analysed:")
    assert "1 because the elevation service is rate-limiting (HTTP 429)" in text
    assert "1 because the elevation service answered a server error (HTTP 503)" in text
