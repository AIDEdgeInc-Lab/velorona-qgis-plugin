"""2.0.0 bundled dependencies: tools/vendor.lock, tools/vendor_deps.py and vendor_bootstrap.py. No network."""
import hashlib
import json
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
    assert rows["numpy"]["source"] == "qgis" and "pandas" not in rows          # 2.0.3: pandas is not needed and not looked up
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


# ------------------------------------------------------------------ 2.0.2: patches for the plugins.qgis.org Bandit scan

DROPPED = [p for p in vendor_deps.PATCHES if p["kind"] == "drop"]
needs_vendor = pytest.mark.skipif(not os.path.isdir(vendor_bootstrap.VENDOR), reason="needs _vendor/ (tools/vendor_deps.py)")


def _module_name(path):
    name = path[:-3].replace("/", ".")
    return name[: -len(".__init__")] if name.endswith(".__init__") else name


def test_a_patch_that_no_longer_matches_fails_the_build(tmp_path):
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "m.py").write_text("x = 1\n")
    with pytest.raises(vendor_deps.VendorError, match="occurs 0 times"):
        vendor_deps.apply_patches("demo", str(tmp_path), [dict(dist="demo", kind="replace", path="demo/m.py", old="assert y\n", new="", findings="", reason="")])
    with pytest.raises(vendor_deps.VendorError, match="not found"):
        vendor_deps.apply_patches("demo", str(tmp_path), [dict(dist="demo", kind="drop", path="demo/gone.py", findings="", reason="")])


def test_patches_replace_exactly_once_and_drop_files(tmp_path):
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "m.py").write_text("def f(a):\n    assert a == 1\n    return a\n")
    (tmp_path / "demo" / "tests.py").write_text("assert True\n")
    done = vendor_deps.apply_patches("demo", str(tmp_path), [
        dict(dist="demo", kind="drop", path="demo/tests.py", findings="B101", reason="r"),
        dict(dist="demo", kind="replace", path="demo/m.py", old="    assert a == 1\n", new="    if not (a == 1):\n        raise ValueError(a)\n",
             findings="B101", reason="r"),
        dict(dist="other", kind="drop", path="other/x.py", findings="", reason="")])
    assert [d["kind"] for d in done] == ["drop", "replace"] and not (tmp_path / "demo" / "tests.py").exists()
    ns = {}
    exec((tmp_path / "demo" / "m.py").read_text(), ns)  # nosec B102 - test of a patched fixture written above
    assert ns["f"](1) == 1
    with pytest.raises(ValueError):
        ns["f"](2)


def test_every_patch_is_recorded_in_patches_md_and_third_party_licenses():
    patches_md = open(vendor_deps.PATCHES_FILE, encoding="utf-8").read()
    licences = open(vendor_deps.LICENSES_FILE, encoding="utf-8").read()
    for p in vendor_deps.PATCHES:
        assert f"`{p['path']}`" in patches_md and p["path"] in licences


@needs_vendor
def test_the_vendored_copy_has_the_patches_applied_and_the_manifest_records_them():
    for p in DROPPED:
        assert not os.path.exists(os.path.join(vendor_bootstrap.VENDOR, p["path"])), p["path"]
    for p in vendor_deps.PATCHES:
        if p["kind"] == "replace":
            assert p["new"] in open(os.path.join(vendor_bootstrap.VENDOR, p["path"]), encoding="utf-8").read(), p["path"]
    manifest = vendor_bootstrap.manifest()
    recorded = {(d, x["path"]) for d, info in manifest.items() for x in info.get("patches", [])}
    assert recorded == {(p["dist"], p["path"]) for p in vendor_deps.PATCHES}
    assert os.path.isfile(os.path.join(vendor_bootstrap.VENDOR, "PATCHES.md"))


@needs_vendor
def test_no_file_left_in_vendor_or_in_the_plugin_imports_a_dropped_module():
    """Static proof that dropping is safe: no import statement anywhere in _vendor/ or in the plugin's own code names a dropped module."""
    import ast
    dropped = {_module_name(p["path"]) for p in DROPPED}
    offenders = []
    roots = [vendor_bootstrap.VENDOR] + [os.path.join(ROOT, d) for d in ("core", "ui", "widgets") if os.path.isdir(os.path.join(ROOT, d))]
    files = [os.path.join(ROOT, f) for f in os.listdir(ROOT) if f.endswith(".py")]
    for root in roots:
        for dirpath, _, names in os.walk(root):
            files += [os.path.join(dirpath, n) for n in names if n.endswith(".py")]
    for path in files:
        tree = ast.parse(open(path, encoding="utf-8").read(), path)
        rel = os.path.relpath(path, vendor_bootstrap.VENDOR)
        package = rel.split(os.sep)[0] if not rel.startswith("..") else ""
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:                              # relative import inside a vendored package
                    base = package + ("." + base if base else "")
                names = [base] + [f"{base}.{a.name}" for a in node.names]
            offenders += [(path, n) for n in names if n in dropped]
    assert not offenders, offenders


@needs_vendor
def test_every_module_velorona_uses_imports_from_the_patched_copy_without_the_dropped_ones():
    """Runtime proof: import skyfield's public API, the ephemeris and SGP4 paths and Velorona's satellite modules from _vendor/ in a clean
    interpreter; none of the dropped modules gets imported, and the patched OMM path still initializes a satellite from JSON."""
    import subprocess
    code = f"""
import sys, json
sys.path.insert(0, {vendor_bootstrap.VENDOR!r}); sys.path.insert(1, {ROOT!r})
import skyfield.api, skyfield.jpllib, skyfield.sgp4lib, skyfield.planetarylib, jplephem.spk, jplephem.pck, jplephem.daf, sgp4.api, sgp4.omm, sgp4.exporter
from sgp4.api import Satrec
fields = dict(OBJECT_NAME='ISS (ZARYA)', OBJECT_ID='1998-067A', EPOCH='2020-02-12T12:09:20.495232', MEAN_MOTION='15.49175514',
              ECCENTRICITY='.0004925', INCLINATION='51.6449', RA_OF_ASC_NODE='247.6463', ARG_OF_PERICENTER='247.1735', MEAN_ANOMALY='255.5755',
              EPHEMERIS_TYPE='0', CLASSIFICATION_TYPE='U', NORAD_CAT_ID='25544', ELEMENT_SET_NO='999', REV_AT_EPOCH='21410', BSTAR='.40445E-4',
              MEAN_MOTION_DOT='.00002024', MEAN_MOTION_DDOT='0')
sat = Satrec(); sgp4.omm.initialize(sat, fields)
e, r, v = sat.sgp4(2458891.5, 0.5)
assert e == 0 and 6500 < sum(x * x for x in r) ** 0.5 < 7000
try:
    sgp4.omm.parse_xml(None)
    raise SystemExit("parse_xml should be unavailable")
except NotImplementedError:
    pass
print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in ('jplephem', 'sgp4', 'skyfield'))))
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)  # nosec B603 - fixed local interpreter
    assert out.returncode == 0, out.stderr
    loaded = set(json.loads(out.stdout.strip().splitlines()[-1]))
    assert {"skyfield.api", "jplephem.spk", "sgp4.omm"} <= loaded
    assert not loaded & {_module_name(p["path"]) for p in DROPPED}


def test_log_info_falls_back_to_stderr_outside_qgis(capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "qgis", None)               # "import qgis.core" fails as it does outside QGIS
    vendor_bootstrap.log_info("hello")
    assert "Velorona: hello" in capsys.readouterr().err


def test_a_failing_source_report_is_logged_and_never_stops_plugin_load(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("velorona_init_under_test", os.path.join(ROOT, "__init__.py"))
    plugin_init = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin_init)
    logged = []
    fake = type("VB", (), {"log_sources": staticmethod(lambda: (_ for _ in ()).throw(RuntimeError("boom"))),
                           "log_info": staticmethod(logged.append)})
    plugin_init._log_sources(fake)                                # must not raise
    assert logged and "RuntimeError: boom" in logged[0]


def test_unreadable_versions_and_sgp4_are_logged_not_swallowed(monkeypatch):
    logged = []
    monkeypatch.setattr(vendor_bootstrap, "log_info", logged.append)
    monkeypatch.setattr(vendor_bootstrap._metadata, "distributions", lambda path: (_ for _ in ()).throw(OSError("bad folder")))
    assert vendor_bootstrap._system_version("demo", "no_such_module_x", "/nowhere/demo") == "unknown"
    monkeypatch.setitem(sys.modules, "sgp4.api", None)
    monkeypatch.setitem(sys.modules, "sgp4", None)
    lines = vendor_bootstrap.report_lines([])
    assert lines == [] and any("bad folder" in m for m in logged) and any("sgp4 implementation not determined" in m for m in logged)


def _wheel_text(dist, path):
    """The original text of a vendored file, read from the sha256-verified wheel in the build cache (dist/wheels)."""
    entry = {e["dist"]: e for e in vendor_deps.read_lock()}[dist]
    wheel = os.path.join(ROOT, "dist", "wheels", entry["filename"])
    if not os.path.exists(wheel) or hashlib.sha256(open(wheel, "rb").read()).hexdigest() != entry["sha256"]:
        pytest.skip("needs the verified wheel cache (tools/vendor_deps.py)")
    with zipfile.ZipFile(wheel) as z:
        return z.read(path).decode("utf-8")


def test_whitespace_only_patches_leave_the_code_identical():
    """2.0.4 flake8 E101 patches (tab -> spaces): the patched module parses to exactly the same syntax tree as the original."""
    import ast
    patches = [p for p in vendor_deps.PATCHES if "E101" in p["findings"]]
    assert patches
    for path in sorted({p["path"] for p in patches}):
        dist = path.split("/", 1)[0]
        original = _wheel_text(dist, path)
        patched = original
        for p in patches:
            if p["path"] == path:
                patched = patched.replace(p["old"], p["new"])
        assert patched != original and "\t" not in "".join(p["new"] for p in patches if p["path"] == path)
        assert ast.dump(ast.parse(original)) == ast.dump(ast.parse(patched)), path


def test_the_other_flake8_patches_keep_behaviour():
    """E722 patches: the import fallbacks still take the Python 3 branch and import the same names. (The E731 lambda -> def and the E741
    rename are equivalent by construction; the patched files are imported by the pandas-free load check and the satellite suites.)"""
    import importlib
    sys.path.insert(0, vendor_bootstrap.VENDOR)
    try:
        assert importlib.import_module("jplephem.daf").allocate_lock is not None
        assert importlib.import_module("skyfield.functions").BytesIO is io.BytesIO
        iokit = importlib.import_module("skyfield.iokit")
        assert iokit.BytesIO is io.BytesIO and iokit.urlopen.__module__ == "urllib.request"
    finally:
        sys.path.remove(vendor_bootstrap.VENDOR)
