#!/usr/bin/env python3
"""Populates <plugin>/_vendor/ from tools/vendor.lock. Pure stdlib.

    python3 tools/vendor_deps.py                 download (or reuse) every locked wheel, verify sha256, extract into _vendor/
    python3 tools/vendor_deps.py --wheel-dir D   cache wheels in D (default: dist/wheels); a cached wheel is re-verified, never trusted
    python3 tools/vendor_deps.py --check         only check that THIRD_PARTY_LICENSES matches the lock (no network)
    python3 tools/vendor_deps.py --write-licenses  rewrite THIRD_PARTY_LICENSES from the lock (no network)

Fails (exit 1) on: a sha256 mismatch, a wheel that is not py3-none-any, any binary file inside a wheel (.so .pyd .dll .dylib .exe), an
archive entry that would land outside _vendor/, or a missing licence file. _vendor/ is build output (.gitignore); the lock and this script
are the source of truth. Layout written:

    _vendor/<package>/ + <dist>.dist-info/        placement "front"    (prepended to sys.path by vendor_bootstrap.py)
    _vendor/_fallback/<package>/ + dist-info      placement "fallback" (appended: QGIS's own copy wins when it has one)
    _vendor/LICENSES/<dist>-<version>/<files>     every licence file the wheel carries
    _vendor/VENDOR_MANIFEST.json                  what was vendored (read at plugin start for the "vendored vs system" log)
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
BINARY_SUFFIXES = (".so", ".pyd", ".dll", ".dylib", ".exe")
# Licences that may be combined with this GPL-2.0-or-later plugin. Apache-2.0 is compatible with GPL-3.0 but not GPL-2.0-only: the
# combined ZIP is therefore distributed under GPL-3.0 terms, which the plugin's "or later" licence allows (stated in THIRD_PARTY_LICENSES).
COMPATIBLE = {"MIT", "MPL-2.0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "PSF-2.0", "ISC"}


class VendorError(Exception):
    pass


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
    lic_dir = os.path.join(vendor, "LICENSES", f"{entry['dist']}-{entry['version']}")
    os.makedirs(lic_dir, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in licences:
            with open(os.path.join(lic_dir, name.rsplit("/", 1)[-1]), "wb") as out:
                out.write(z.read(name))
    return dict(version=entry["version"], sha256=entry["sha256"], licence=entry["licence"], placement=entry["placement"],
                import_names=sorted(top_level), files=written,
                licence_files=[f"LICENSES/{entry['dist']}-{entry['version']}/{n.rsplit('/', 1)[-1]}" for n in licences])


def licenses_text(entries: list[dict]) -> str:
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

Not bundled (provided by QGIS's own Python): numpy, pandas, requests and its dependencies.

Licence compatibility with GPL-2.0-or-later:
  - MIT (skyfield, jplephem, sgp4): permissive, compatible with GPL-2.0 and GPL-3.0.
  - MPL-2.0 (certifi): compatible with the GNU GPL through MPL-2.0 section 3.3 (the file carries no "Incompatible With Secondary
    Licenses" notice). certifi's files are bundled unmodified.
  - Apache-2.0 (aei-link-clearance, aei-microwave-link-exposure, aei-geo-features, aei-history-contract): compatible with GPL-3.0, not
    with GPL-2.0-only. Because Velorona is GPL-2.0-OR-LATER, the combined ZIP is distributed under the terms of GPL-3.0-or-later
    (full text: LICENSE-GPL-3.0.txt). The four libraries themselves stay Apache-2.0.
    These four packages are published by AID Edge Inc., the author of this plugin.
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
        text = licenses_text(entries)
        if args.write_licenses:
            open(LICENSES_FILE, "w", encoding="utf-8").write(text)
            print(f"wrote {LICENSES_FILE}")
            return 0
        current = open(LICENSES_FILE, encoding="utf-8").read() if os.path.exists(LICENSES_FILE) else ""
        if current != text:
            raise VendorError("THIRD_PARTY_LICENSES does not match tools/vendor.lock: run tools/vendor_deps.py --write-licenses and commit it")
        if args.check:
            print("THIRD_PARTY_LICENSES matches tools/vendor.lock")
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
