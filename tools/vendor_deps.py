#!/usr/bin/env python3
"""Populates <plugin>/_vendor/ from tools/vendor.lock. Pure stdlib.

    python3 tools/vendor_deps.py                 download (or reuse) every locked wheel, verify sha256, extract into _vendor/
    python3 tools/vendor_deps.py --wheel-dir D   cache wheels in D (default: dist/wheels); a cached wheel is re-verified, never trusted
    python3 tools/vendor_deps.py --check         only check that THIRD_PARTY_LICENSES and PATCHES.md match the lock and PATCHES (no network)
    python3 tools/vendor_deps.py --write-licenses  rewrite THIRD_PARTY_LICENSES and PATCHES.md (no network)

Fails (exit 1) on: a sha256 mismatch, a wheel that is not py3-none-any, any binary file inside a wheel (.so .pyd .dll .dylib .exe), an
archive entry that would land outside _vendor/, a missing licence file, or a patch (PATCHES below) that no longer matches the extracted file
exactly. _vendor/ is build output (.gitignore); the lock and this script are the source of truth.

2.0.2: plugins.qgis.org runs Bandit on every .py file in the ZIP, _vendor/ included, and blocks on any finding. After the sha256-verified
wheels are extracted, PATCHES drops the vendored files Velorona never imports (test suites, command-line tools) and rewrites the few
remaining findings in modules it does import. The wheels themselves are never altered (their hashes still verify against the lock); every
patch is listed in PATCHES.md and THIRD_PARTY_LICENSES, and recorded per package in VENDOR_MANIFEST.json. Layout written:

    _vendor/<package>/ + <dist>.dist-info/        placement "front"    (prepended to sys.path by vendor_bootstrap.py)
    _vendor/_fallback/<package>/ + dist-info      placement "fallback" (appended: QGIS's own copy wins when it has one)
    _vendor/LICENSES/<dist>-<version>/<files>     every licence file the wheel carries
    _vendor/VENDOR_MANIFEST.json                  what was vendored (read at plugin start for the "vendored vs system" log), and the patches
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
LOCK = os.path.join(HERE, "vendor.lock")
VENDOR = os.path.join(PLUGIN, "_vendor")
LICENSES_FILE = os.path.join(PLUGIN, "THIRD_PARTY_LICENSES")
PATCHES_FILE = os.path.join(PLUGIN, "PATCHES.md")
BINARY_SUFFIXES = (".so", ".pyd", ".dll", ".dylib", ".exe")
# Licences that may be combined with this GPL-2.0-or-later plugin. Apache-2.0 is compatible with GPL-3.0 but not GPL-2.0-only: the
# combined ZIP is therefore distributed under GPL-3.0 terms, which the plugin's "or later" licence allows (stated in THIRD_PARTY_LICENSES).
COMPATIBLE = {"MIT", "MPL-2.0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "PSF-2.0", "ISC"}


class VendorError(Exception):
    pass


_PATCH_NOTE = "Velorona patch, see PATCHES.md"
# Applied after extraction, in order. "drop": the file must exist and is removed. "replace": `old` must occur exactly once in the file and is
# replaced by `new` (an upgrade of the wheel that changes the text fails the build, so every patch is re-checked by hand on each lock bump).
# Each "drop" is safe only because no runtime path imports the file: tests/test_vendor.py checks that statically over the whole _vendor/
# and by importing every module Velorona uses. Findings named are Bandit test ids (plugins.qgis.org security scan).
PATCHES = [
    dict(dist="sgp4", kind="drop", path="sgp4/tests.py", findings="B101 x14",
         reason="sgp4's own test suite; never imported at runtime"),
    dict(dist="jplephem", kind="drop", path="jplephem/test.py", findings="none",
         reason="jplephem's own test suite; never imported at runtime"),
    dict(dist="jplephem", kind="drop", path="jplephem/ascii.py", findings="B101 x5",
         reason="reader for JPL ASCII ephemeris files; imported by nothing (Velorona and skyfield read binary SPK files only)"),
    dict(dist="jplephem", kind="drop", path="jplephem/excerpter.py", findings="B101 x3",
         reason="ephemeris-excerpt writer; imported only by jplephem/commandline.py (dropped too)"),
    dict(dist="jplephem", kind="drop", path="jplephem/commandline.py", findings="none",
         reason="the `python -m jplephem` tool; imports excerpter.py, imported only by jplephem/__main__.py (dropped too)"),
    dict(dist="jplephem", kind="drop", path="jplephem/__main__.py", findings="none",
         reason="entry point of `python -m jplephem`; would fail without commandline.py; never imported"),
    dict(dist="jplephem", kind="replace", path="jplephem/daf.py", findings="B101 x1",
         reason="assert -> ValueError with the same condition (daf.py is used: skyfield reads SPK ephemerides through it)",
         old="""            assert skip == 0
""",
         new=f"""            if not (skip == 0):  # {_PATCH_NOTE}: was `assert skip == 0`
                raise ValueError("jplephem: DAF array is not word-aligned (skip == %r)" % (skip,))
"""),
    dict(dist="skyfield", kind="replace", path="skyfield/planetarylib.py", findings="B101 x1",
         reason="assert -> ValueError with the same condition (planetarylib.py is imported by skyfield.api)",
         old="""        assert segment.frame == 1  # base frame should be ITRF/J2000
""",
         new=f"""        if not (segment.frame == 1):  # base frame should be ITRF/J2000 ({_PATCH_NOTE}: was an assert)
            raise ValueError('base frame of this PCK segment is not ITRF/J2000'
                             ' (frame {{0}})'.format(segment.frame))
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/omm.py", findings="B405 x1",
         reason="the XML OMM reader is removed; omm.py itself is needed (skyfield.sgp4lib and Velorona's satellite feed import it for "
                "omm.initialize, fed from JSON) and nothing calls parse_xml",
         old="""import xml.etree.ElementTree as ET
""",
         new=f"""# xml.etree import removed ({_PATCH_NOTE}): Velorona reads OMM records as JSON, never XML.
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/omm.py", findings="B314 x1",
         reason="parse_xml now raises NotImplementedError instead of parsing XML with xml.etree (unused by Velorona and skyfield)",
         old="""def parse_xml(file):
    root = ET.parse(file).getroot()
    for segment in root.findall('.//segment'):
        metadata = segment.find('metadata')
        data = segment.find('data')
        meanElements = data.find('meanElements')
        tleParameters = data.find('tleParameters')
        fields = {}
        for element in metadata, meanElements, tleParameters:
            fields.update((field.tag, field.text) for field in element)
        yield fields
""",
         new=f"""def parse_xml(file):
    # {_PATCH_NOTE}: the XML reader is removed from Velorona's bundled copy of sgp4.
    raise NotImplementedError("sgp4.omm.parse_xml is not available in the copy bundled with Velorona for QGIS; "
                              "use OMM JSON or CSV (sgp4.omm.parse_csv)")
"""),
    # 2.0.4: plugins.qgis.org also runs flake8 on every .py file (--max-line-length=120 --select <its enabled rules>). These fix the 16
    # findings in the vendored code; behaviour is unchanged (import fallbacks catch the same ImportError; whitespace only in comments and
    # inside parentheses; a lambda becomes the equivalent def; a local variable is renamed).
    dict(dist="jplephem", kind="replace", path="jplephem/daf.py", findings="flake8 E722 x1",
         reason="bare except -> except Exception (import fallback for _thread; catches the same ImportError)",
         old="""except:
    from thread import allocate_lock
""",
         new=f"""except Exception:  # {_PATCH_NOTE}: was a bare except
    from thread import allocate_lock
"""),
    dict(dist="jplephem", kind="replace", path="jplephem/pck.py", findings="flake8 E731 x1",
         reason="lambda assigned to a name -> the equivalent def",
         old="""        d = lambda b: b.decode('latin-1')
""",
         new=f"""        def d(b):  # {_PATCH_NOTE}: was `d = lambda b: ...`
            return b.decode('latin-1')
"""),
    dict(dist="jplephem", kind="replace", path="jplephem/spk.py", findings="flake8 E731 x1",
         reason="lambda assigned to a name -> the equivalent def",
         old="""        d = lambda b: b.decode('latin-1')
""",
         new=f"""        def d(b):  # {_PATCH_NOTE}: was `d = lambda b: ...`
            return b.decode('latin-1')
"""),
    dict(dist="skyfield", kind="replace", path="skyfield/functions.py", findings="flake8 E722 x1",
         reason="bare except -> except Exception (import fallback for io.BytesIO; catches the same ImportError)",
         old="""try:
    from io import BytesIO
except:
""",
         new=f"""try:
    from io import BytesIO
except Exception:  # {_PATCH_NOTE}: was a bare except
"""),
    dict(dist="skyfield", kind="replace", path="skyfield/iokit.py", findings="flake8 E722 x1",
         reason="bare except -> except Exception (import fallback for io.BytesIO; catches the same ImportError)",
         old="""try:
    from io import BytesIO
except:
""",
         new=f"""try:
    from io import BytesIO
except Exception:  # {_PATCH_NOTE}: was a bare except
"""),
    dict(dist="skyfield", kind="replace", path="skyfield/iokit.py", findings="flake8 E722 x1",
         reason="bare except -> except Exception (import fallback for urllib; catches the same ImportError)",
         old="""    from urllib.request import urlopen
except:
""",
         new=f"""    from urllib.request import urlopen
except Exception:  # {_PATCH_NOTE}: was a bare except
"""),
    dict(dist="skyfield", kind="replace", path="skyfield/elementslib.py", findings="flake8 E741 x1",
         reason="local variable `l` renamed `longitude` (same value)",
         old="""        l = (Om + w + v)%tau
        return Angle(radians=l)
""",
         new=f"""        longitude = (Om + w + v)%tau  # {_PATCH_NOTE}: variable was named `l`
        return Angle(radians=longitude)
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/functions.py", findings="flake8 E101 x2",
         reason="tab -> spaces in two continuation lines inside parentheses (indentation there has no meaning)",
         old="""\t   + 275 * mon / 9.0 // 1.0
\t   + day
""",
         new="""           + 275 * mon / 9.0 // 1.0
           + day
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/propagation.py", findings="flake8 E101 x2",
         reason="tab -> spaces in two comment lines",
         old="""\t # sgp4fix identify constants and allow alternate values
\t # just xke is used here so pass it in rather than have multiple calls
""",
         new="""         # sgp4fix identify constants and allow alternate values
         # just xke is used here so pass it in rather than have multiple calls
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/propagation.py", findings="flake8 E101 x1",
         reason="tab -> spaces in a comment line",
         old="""\t #  only xke and j2 are used here so pass them in directly
""",
         new="""         #  only xke and j2 are used here so pass them in directly
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/propagation.py", findings="flake8 E101 x1",
         reason="tab -> spaces in a comment line",
         old=""" \t # -------------------------------------------------------------------------
""",
         new="""         # -------------------------------------------------------------------------
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/propagation.py", findings="flake8 E101 x1",
         reason="tab -> spaces in a comment line",
         old="""\t# sgp4fix rename variables to clarify which mean motion is intended
""",
         new="""        # sgp4fix rename variables to clarify which mean motion is intended
"""),
    dict(dist="sgp4", kind="replace", path="sgp4/propagation.py", findings="flake8 E101 x2",
         reason="tab -> spaces in two comment lines",
         old="""\t# sgp4fix identify constants and allow alternate values no longer needed
\t# getgravconst( whichconst, tumin, mu, radiusearthkm, xke, j2, j3, j4, j3oj2 );
""",
         new="""        # sgp4fix identify constants and allow alternate values no longer needed
        # getgravconst( whichconst, tumin, mu, radiusearthkm, xke, j2, j3, j4, j3oj2 );
"""),
]


def apply_patches(dist: str, root: str, patches: list = None) -> list[dict]:
    """Applies the PATCHES of one distribution to its extracted files under `root` (the folder the wheel was extracted into). Returns what
    was done, for VENDOR_MANIFEST.json. Raises VendorError when a patch does not match exactly (a new upstream version changed the file)."""
    done = []
    for p in (PATCHES if patches is None else patches):
        if p["dist"] != dist:
            continue
        path = os.path.join(root, *p["path"].split("/"))
        if not os.path.isfile(path):
            raise VendorError(f"patch for {dist}: {p['path']} not found in the wheel; re-check PATCHES against this version")
        if p["kind"] == "drop":
            os.remove(path)
        elif p["kind"] == "replace":
            text = open(path, encoding="utf-8").read()
            if text.count(p["old"]) != 1:
                raise VendorError(f"patch for {dist}: the text to replace in {p['path']} occurs {text.count(p['old'])} times, expected once; "
                                  "re-check PATCHES against this version")
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text.replace(p["old"], p["new"]))
        else:
            raise VendorError(f"patch for {dist}: unknown kind {p['kind']}")
        done.append(dict(kind=p["kind"], path=p["path"], findings=p["findings"]))
    return done


def read_lock(path: str = LOCK) -> list[dict]:
    entries = []
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 6:
            raise VendorError(f"vendor.lock:{n}: expected 6 fields, got {len(parts)}")
        dist, version, sha, licence, placement, url = parts
        if placement not in ("front", "fallback"):
            raise VendorError(f"vendor.lock:{n}: placement must be front or fallback")
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise VendorError(f"vendor.lock:{n}: sha256 must be 64 lowercase hex digits")
        if not url.startswith("https://files.pythonhosted.org/") or not url.endswith("-py3-none-any.whl"):
            raise VendorError(f"vendor.lock:{n}: only pure-Python wheels from files.pythonhosted.org are allowed: {url}")
        if licence not in COMPATIBLE:
            raise VendorError(f"vendor.lock:{n}: licence {licence} is not on the GPL-compatible list; decide before vendoring")
        entries.append(dict(dist=dist, version=version, sha256=sha, licence=licence, placement=placement, url=url,
                            filename=url.rsplit("/", 1)[1]))
    return entries


def fetch(entry: dict, wheel_dir: str) -> bytes:
    path = os.path.join(wheel_dir, entry["filename"])
    data = None
    if os.path.exists(path):
        data = open(path, "rb").read()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            data = None                                   # stale or tampered cache: download again, then verify that
    if data is None:
        with urllib.request.urlopen(entry["url"], timeout=60) as response:   # nosec B310 - https URL from the lock, verified below
            data = response.read()
        os.makedirs(wheel_dir, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry["sha256"]:
        raise VendorError(f"sha256 mismatch for {entry['filename']}: lock {entry['sha256']}, got {digest}")
    return data


def _is_license(name: str) -> bool:
    base = name.rsplit("/", 1)[-1].upper()
    return base.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))


def extract(entry: dict, data: bytes, vendor: str) -> dict:
    target = vendor if entry["placement"] == "front" else os.path.join(vendor, "_fallback")
    os.makedirs(target, exist_ok=True)
    root = os.path.realpath(target)
    top_level, licences, written = set(), [], 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            name = info.filename
            if name.endswith("/"):
                continue
            if name.lower().endswith(BINARY_SUFFIXES):
                raise VendorError(f"{entry['filename']} contains a binary: {name}")
            first = name.split("/", 1)[0]
            if "/tests/" in "/" + name and not first.endswith(".dist-info"):
                continue                                 # the packages' own test suites do not ship
            if name.endswith((".pyc", ".pyo")):
                continue
            dest = os.path.realpath(os.path.join(target, name))
            if not dest.startswith(root + os.sep):
                raise VendorError(f"{entry['filename']}: entry escapes the vendor folder: {name}")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
            written += 1
            if first.endswith(".dist-info"):
                if _is_license(name):
                    licences.append(name)
            else:
                top_level.add(first[:-3] if first.endswith(".py") else first)
    if not licences:
        raise VendorError(f"{entry['filename']} carries no licence file")
    patches = apply_patches(entry["dist"], target)
    lic_dir = os.path.join(vendor, "LICENSES", f"{entry['dist']}-{entry['version']}")
    os.makedirs(lic_dir, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in licences:
            with open(os.path.join(lic_dir, name.rsplit("/", 1)[-1]), "wb") as out:
                out.write(z.read(name))
    return dict(version=entry["version"], sha256=entry["sha256"], licence=entry["licence"], placement=entry["placement"],
                import_names=sorted(top_level), files=written - sum(1 for p in patches if p["kind"] == "drop"), patches=patches,
                licence_files=[f"LICENSES/{entry['dist']}-{entry['version']}/{n.rsplit('/', 1)[-1]}" for n in licences])


def _patch_rows(patches: list = None) -> str:
    return "\n".join(f"  {p['dist']:<10} {p['kind']:<8} {p['path']}" for p in (PATCHES if patches is None else patches))


def patches_text(entries: list[dict], patches: list = None) -> str:
    versions = {e["dist"]: e["version"] for e in entries}
    rows = "\n".join(f"| {p['dist']} {versions.get(p['dist'], '?')} | `{p['path']}` | {p['kind']} | {p['findings']} | {p['reason']} |"
                     for p in (PATCHES if patches is None else patches))
    return f"""# Patches to the vendored packages

Generated by `tools/vendor_deps.py --write-licenses` from its `PATCHES` list; `tools/vendor_deps.py --check` fails when this file is stale.

Since 2.0.2. plugins.qgis.org runs Bandit on every `.py` file in a plugin ZIP, `_vendor/` included, and blocks publication on any finding.
The wheels in `tools/vendor.lock` are downloaded and verified against their pinned sha256 unchanged; the files below are then removed or
changed in the extracted copy only. A "drop" is a module that no runtime path imports (checked by `tests/test_vendor.py`); a "replace" keeps
the original condition and changes only how a failure is reported. Every licence and copyright notice is kept. The packages' `.dist-info/RECORD`
files still list the original files and hashes; they are not used at runtime (the packages are imported from `_vendor/`, never pip-installed).

| package | file | patch | Bandit findings removed | reason |
|---|---|---|---|---|
{rows}
"""


def licenses_text(entries: list[dict]) -> str:
    patch_rows = _patch_rows()
    rows = "\n".join(f"  {e['dist']:<30} {e['version']:<12} {e['licence']:<11} {e['url'].rsplit('/', 1)[1]}" for e in entries)
    return f"""Third-party software bundled with Velorona for QGIS
=====================================================

Velorona for QGIS's own code is licensed GPL-2.0-or-later (see LICENSE). Since 2.0.0 the plugin ZIP bundles the pure-Python packages below
in _vendor/, so no separate Python installation is needed. The plugin ZIP as a whole is distributed under GPL-3.0-or-later
(LICENSE-GPL-3.0.txt; metadata.txt license=GPL-3.0-or-later), for the reason given at the end of this file. Each package keeps its own licence; the full texts are in
_vendor/LICENSES/<package>-<version>/ and in each package's .dist-info folder. Generated from tools/vendor.lock by tools/vendor_deps.py
(sha256 of every wheel is pinned there).

  package                        version      licence     wheel
{rows}

Not bundled (provided by QGIS's own Python): numpy, requests and its dependencies. pandas is not needed (since 2.0.3).

Licence compatibility with GPL-2.0-or-later:
  - MIT (skyfield, jplephem, sgp4): permissive, compatible with GPL-2.0 and GPL-3.0.
  - MPL-2.0 (certifi): compatible with the GNU GPL through MPL-2.0 section 3.3 (the file carries no "Incompatible With Secondary
    Licenses" notice). certifi's files are bundled unmodified.
  - Apache-2.0 (aei-link-clearance, aei-microwave-link-exposure, aei-geo-features, aei-history-contract): compatible with GPL-3.0, not
    with GPL-2.0-only. Because Velorona is GPL-2.0-OR-LATER, the combined ZIP is distributed under the terms of GPL-3.0-or-later
    (full text: LICENSE-GPL-3.0.txt). The four libraries themselves stay Apache-2.0.
    These four packages are published by AID Edge Inc., the author of this plugin.

Third-party data (a separate licence; it covers the data file only, not the software above)
  data/satnogs_snapshot.json   SatNOGS Network ground stations (https://network.satnogs.org/), a SatNOGS / Libre Space Foundation project.
                               Licence: CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/ (the SatNOGS Network API data are
                               "freely distributed under the CC BY-SA license"). Modified by AID Edge Inc.: fields selected and renamed,
                               e-mail addresses in station name and owner fields removed. Full notice and the list of modifications:
                               data/satnogs_snapshot.LICENSE.txt and the file's own metadata. The modified data stay under CC BY-SA 4.0.

Modified files (since 2.0.2). The plugin site's security scan (Bandit) covers every .py file in the ZIP, so a few vendored files are removed or
changed after the sha256-verified wheels are unpacked. The MIT licences of these packages allow modification; every licence and copyright
notice is kept unchanged. Each changed line is marked "Velorona patch, see PATCHES.md". Details and reasons: PATCHES.md.
{patch_rows}
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--wheel-dir", default=os.path.join(PLUGIN, "dist", "wheels"))
    ap.add_argument("--vendor-dir", default=VENDOR)
    ap.add_argument("--check", action="store_true", help="only check THIRD_PARTY_LICENSES against the lock")
    ap.add_argument("--write-licenses", action="store_true", help="rewrite THIRD_PARTY_LICENSES from the lock")
    args = ap.parse_args(argv)
    try:
        entries = read_lock()
        text, ptext = licenses_text(entries), patches_text(entries)
        if args.write_licenses:
            open(LICENSES_FILE, "w", encoding="utf-8").write(text)
            open(PATCHES_FILE, "w", encoding="utf-8").write(ptext)
            print(f"wrote {LICENSES_FILE} and {PATCHES_FILE}")
            return 0
        for path, want in ((LICENSES_FILE, text), (PATCHES_FILE, ptext)):
            current = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            if current != want:
                raise VendorError(f"{os.path.basename(path)} does not match tools/vendor.lock and PATCHES: run tools/vendor_deps.py "
                                  "--write-licenses and commit it")
        if args.check:
            print("THIRD_PARTY_LICENSES and PATCHES.md match tools/vendor.lock and PATCHES")
            return 0
        if os.path.exists(args.vendor_dir):
            shutil.rmtree(args.vendor_dir)
        os.makedirs(args.vendor_dir)
        manifest = {}
        for entry in entries:
            data = fetch(entry, args.wheel_dir)
            manifest[entry["dist"]] = extract(entry, data, args.vendor_dir)
            m = manifest[entry["dist"]]
            print(f"  {entry['dist']} {entry['version']} sha256 ok, {m['files']} files -> {entry['placement']} {','.join(m['import_names'])}")
        shutil.copyfile(LICENSES_FILE, os.path.join(args.vendor_dir, "THIRD_PARTY_LICENSES"))
        shutil.copyfile(PATCHES_FILE, os.path.join(args.vendor_dir, "PATCHES.md"))
        with open(os.path.join(args.vendor_dir, "VENDOR_MANIFEST.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=1, sort_keys=True)
        for dirpath, _, files in os.walk(args.vendor_dir):
            for fn in files:
                if fn.lower().endswith(BINARY_SUFFIXES):
                    raise VendorError(f"binary in vendor folder: {os.path.join(dirpath, fn)}")
        print(f"vendored {len(entries)} packages into {args.vendor_dir}")
        return 0
    except VendorError as exc:
        print(f"vendor_deps: FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
