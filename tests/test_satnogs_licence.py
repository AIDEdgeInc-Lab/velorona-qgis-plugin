"""SatNOGS ground-station data in the plugin: CC BY-SA 4.0 attribution, licence link and modification disclosure travel with the data
(data/satnogs_snapshot.json metadata, data/satnogs_snapshot.LICENSE.txt, THIRD_PARTY_LICENSES, README, the layer's metadata). The file is the
Velorona Map's copy, finalized there by scripts/satnogs_snapshot_finalize.py; a refresh that skipped it fails here."""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BYSA = "https://creativecommons.org/licenses/by-sa/4.0/"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
read = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()


def test_dataset_carries_licence_attribution_and_modifications():
    d = json.loads(read("data", "satnogs_snapshot.json"))
    assert d["licence"] == "CC BY-SA 4.0" and d["licence_url"] == BYSA
    assert d["source_project"] == "SatNOGS / Libre Space Foundation" and d["source_site"] == "https://network.satnogs.org/"
    assert BYSA in d["attribution"] and "does not apply to the Velorona software" in d["licence_scope"]
    for part in ("only these station fields are kept", "renamed", "[email removed]", "No coordinate"):
        assert part in d["modifications"], part
    assert not any(EMAIL.search(str(s.get(k) or "")) for s in d["stations"] for k in ("name", "owner"))
    assert sum("[email removed]" in str(s.get(k) or "") for s in d["stations"] for k in ("name", "owner")) == 7


def test_the_notice_ships_with_the_data_and_is_listed():
    lic = read("data", "satnogs_snapshot.LICENSE.txt")
    assert BYSA in lic and "Libre Space Foundation" in lic and "Modifications:" in lic and "legalcode" in lic
    tpl = read("THIRD_PARTY_LICENSES")
    assert "Third-party data" in tpl and "satnogs_snapshot.json" in tpl and BYSA in tpl
    assert BYSA in read("README.md") and "data/satnogs_snapshot.LICENSE.txt" in read("README.md")
    assert '"velorona/data/satnogs_snapshot.LICENSE.txt"' in read("tools", "verify_package.py")


def test_layer_metadata_states_the_licence():
    src = read("plugin.py")
    assert "layer_helpers.set_data_licence(layer_helpers.build_point_layer(" in src and "gs_stats.get('attribution')" in src
    assert "metadata.setLicenses([licence])" in read("core", "layers.py")


def test_same_file_as_the_map_when_a_map_checkout_is_present():
    m = os.path.join(os.environ.get("MAP_REPO") or os.path.expanduser("~/velorona-repos/aei-link-clearance"), "web", "satnogs_snapshot.json")
    if os.path.exists(m) and '"licence":' in open(m, encoding="utf-8").read():
        assert open(m, "rb").read() == open(os.path.join(ROOT, "data", "satnogs_snapshot.json"), "rb").read()
