"""Makes the aei_* libraries importable for the unit tests.

2.0.0: when the bundled copies exist (_vendor/, built by tools/vendor_deps.py from tools/vendor.lock) the suite runs against exactly those,
through the same vendor_bootstrap.activate() the plugin uses, so the tests exercise what the ZIP ships (including the pure-Python sgp4).
Set VELORONA_TEST_SYSTEM_LIBS=1 to test the libraries installed in the running Python instead. Without _vendor/ the old behaviour applies:
installed libraries, falling back to the sibling checkouts next to this repo (velorona-repos/aei-*/src).

aei_link_clearance is deliberately NOT in that fallback: the plugin requires the released PyPI package (>=0.2.0,<0.3), and a sibling
directory of that name is the Map repo, not the library. Install it with pip."""
import importlib.util
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

if not os.environ.get("VELORONA_TEST_SYSTEM_LIBS"):
    import vendor_bootstrap  # noqa: E402

    vendor_bootstrap.activate()

_SIBLINGS = {
    "aei_mw_exposure": "aei-microwave-link-exposure",
    "aei_geo_features": "aei-geo-features",
}
for module, repo in _SIBLINGS.items():
    if importlib.util.find_spec(module) is None:
        candidate = os.path.join(os.path.dirname(_ROOT), repo, "src")
        if os.path.isdir(candidate):
            sys.path.append(candidate)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_backoff_sleep(monkeypatch):
    """Provider backoff (core/provider_retry.py) must not make the suite wait; the waits it WOULD have made are recorded for the tests that check them."""
    from core import provider_retry
    waits = []
    monkeypatch.setattr(provider_retry, "_sleep", waits.append)
    return waits


@pytest.fixture(autouse=True)
def fresh_online_elevation_provider():
    """The shared online provider caches heights and keeps a rate-limit cool-down; neither may leak from one test into the next."""
    from core import elevation_source
    elevation_source.reset_online_provider()
    yield
    elevation_source.reset_online_provider()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _frozen_profiles_have_50_points(request, monkeypatch):
    """These modules feed frozen 50-point elevation profiles; the sample-count rule has its own tests (test_height_needed.py)."""
    if request.module.__name__.split(".")[-1] in ("test_height_needed", "test_rc_terrain_rules"):
        return
    try:
        from core import terrain_rules
    except ImportError:       # a module run without the library installed
        return
    monkeypatch.setattr(terrain_rules, "sample_count", lambda km: 50)
