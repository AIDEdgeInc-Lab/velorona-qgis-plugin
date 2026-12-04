"""2.0.0 bundled dependencies: tools/vendor.lock, tools/vendor_deps.py and vendor_bootstrap.py. No network."""
import hashlib
import io
import os
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import vendor_deps  # noqa: E402
import vendor_bootstrap  # noqa: E402
from core import dependencies  # noqa: E402


def _version(text):
    return tuple(int(x) for x in text.split(".")[:3])


def test_the_lock_pins_every_required_package_inside_its_declared_range():
    lock = {e["dist"]: e for e in vendor_deps.read_lock()}
    for _, requirement in dependencies.REQUIREMENTS + dependencies.OPTIONAL_REQUIREMENTS:
        name = requirement.split(">")[0].split("<")[0].split("=")[0]
        assert name in lock, f"{name} is required but not vendored"
    for dist, low, below, _, _ in dependencies.RANGES:
        v = _version(lock[dist]["version"])
        assert low <= v and v[:2] < below, (dist, v)
    assert _version(lock["aei-history-contract"]["version"])[:2] == (0, 2)
    for transitive in ("jplephem", "sgp4", "certifi"):            # skyfield's pure-Python dependencies
        assert transitive in lock


def test_compiled_packages_are_never_vendored():
    lock = vendor_deps.read_lock()
    assert not {"numpy", "pandas"} & {e["dist"] for e in lock}
    assert all(e["url"].endswith("-py3-none-any.whl") for e in lock)
    assert {e["dist"]: e["placement"] for e in lock}["certifi"] == "fallback"   # QGIS's own CA bundle is never replaced


def test_third_party_licenses_file_matches_the_lock():
    assert vendor_deps.main(["--check"]) == 0


def test_every_vendored_licence_is_on_the_gpl_compatible_list():
    assert all(e["licence"] in vendor_deps.COMPATIBLE for e in vendor_deps.read_lock())


def _wheel(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _entry(data, placement="front"):
    return dict(dist="demo", version="1.0", sha256=hashlib.sha256(data).hexdigest(), licence="MIT", placement=placement,
                url="https://files.pythonhosted.org/x/demo-1.0-py3-none-any.whl", filename="demo-1.0-py3-none-any.whl")


def test_a_hash_mismatch_fails(tmp_path, monkeypatch):
    data = _wheel({"demo/__init__.py": "", "demo-1.0.dist-info/LICENSE": "MIT"})
    entry = _entry(data)
    entry["sha256"] = "0" * 64
    (tmp_path / entry["filename"]).write_bytes(data)
    monkeypatch.setattr(vendor_deps.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(data))   # a "download" returning the same bytes
    with pytest.raises(vendor_deps.VendorError, match="sha256 mismatch"):
        vendor_deps.fetch(entry, str(tmp_path))


@pytest.mark.parametrize("binary", ["demo/_speed.so", "demo/x.pyd", "demo/y.dll", "demo/z.dylib", "demo/w.exe"])
def test_a_wheel_with_a_binary_fails(tmp_path, binary):
    data = _wheel({"demo/__init__.py": "", binary: b"\x7fELF", "demo-1.0.dist-info/LICENSE": "MIT"})
    with pytest.raises(vendor_deps.VendorError, match="binary"):
        vendor_deps.extract(_entry(data), data, str(tmp_path))


def test_an_entry_escaping_the_vendor_folder_fails(tmp_path):
    data = _wheel({"../evil.py": "", "demo-1.0.dist-info/LICENSE": "MIT"})
    with pytest.raises(vendor_deps.VendorError, match="escapes"):
        vendor_deps.extract(_entry(data), data, str(tmp_path / "v"))


def test_a_wheel_without_a_licence_fails(tmp_path):
    data = _wheel({"demo/__init__.py": ""})
    with pytest.raises(vendor_deps.VendorError, match="licence"):
        vendor_deps.extract(_entry(data), data, str(tmp_path))


def test_extract_skips_tests_copies_licences_and_reports_import_names(tmp_path):
    data = _wheel({"demo/__init__.py": "", "demo/tests/test_x.py": "", "demo-1.0.dist-info/licenses/LICENSE": "MIT text"})
    info = vendor_deps.extract(_entry(data, "fallback"), data, str(tmp_path))
    assert info["import_names"] == ["demo"] and info["placement"] == "fallback"
    assert (tmp_path / "_fallback" / "demo" / "__init__.py").exists()
    assert not (tmp_path / "_fallback" / "demo" / "tests").exists()
    assert (tmp_path / "LICENSES" / "demo-1.0" / "LICENSE").read_text() == "MIT text"


def test_activate_prepends_once_and_appends_the_fallback(tmp_path, monkeypatch):
    (tmp_path / "_fallback").mkdir()
    monkeypatch.setattr(sys, "path", ["/a", "/b"])
    assert vendor_bootstrap.activate(str(tmp_path)) is True
    assert vendor_bootstrap.activate(str(tmp_path)) is True
    assert sys.path == [str(tmp_path), "/a", "/b", str(tmp_path / "_fallback")]


def test_activate_without_a_vendor_folder_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", ["/a"])
    assert vendor_bootstrap.activate(str(tmp_path / "missing")) is False
    assert sys.path == ["/a"]


@pytest.mark.skipif(not os.path.isdir(vendor_bootstrap.VENDOR) or os.environ.get("VELORONA_TEST_SYSTEM_LIBS"),
                    reason="needs _vendor/ (tools/vendor_deps.py) and the suite running against it")
def test_the_suite_runs_against_the_bundled_copies_and_pure_python_sgp4():
    import aei_link_clearance
    import skyfield
    import sgp4.api
    rows = {r["dist"]: r for r in vendor_bootstrap.source_report()}
    for dist in ("aei-link-clearance", "aei-microwave-link-exposure", "aei-geo-features", "aei-history-contract", "skyfield", "jplephem", "sgp4"):
        assert rows[dist]["source"] == "vendored", rows[dist]
    assert rows["numpy"]["source"] == "qgis" and rows["pandas"]["source"] == "qgis"
    assert sgp4.api.accelerated is False
    assert aei_link_clearance.__file__.startswith(vendor_bootstrap.VENDOR) and skyfield.__file__.startswith(vendor_bootstrap.VENDOR)
    assert any(line == "sgp4 implementation: pure Python" for line in vendor_bootstrap.report_lines())


def test_the_build_binary_scan_catches_suffixes_and_renamed_binaries(tmp_path):
    import build_plugin
    path = tmp_path / "p.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("velorona/ok.py", "x = 1\n")
        z.writestr("velorona/_vendor/sgp4/_wrapper.cpython-312-darwin.so", b"\xcf\xfa\xed\xfe....")
        z.writestr("velorona/_vendor/x/renamed.py", b"\x7fELF\x02\x01")
        z.writestr("velorona/a.DLL", b"MZ..")
    found = build_plugin.binary_entries(str(path))
    assert len(found) == 3 and not any("ok.py" in f for f in found)
