#!/usr/bin/env python3
"""Verifies a built plugin zip (tools/package.sh) WITHOUT installing it. Pure stdlib. Exit 1 on any failed check.

    python3 tools/verify_package.py dist/velorona-<version>.zip [expected-version]

Checks: exactly one top-level folder named velorona; metadata.txt version (and the expected one, if given); the files QGIS needs; the runtime
modules the USA support adds; NOTHING development-only (tests, parity, tools, .git, any dotted or *_cache folder, private-looking names); NO USA data of any kind (no tile folders, no FCC/US
fixtures or extracts, no file named like a pack index, nothing over 20 MB); the Canadian snapshot present and unchanged in size class.
2.0.0: the bundled packages (_vendor/, VENDOR_MANIFEST.json) and their licences are present; NO binary of any kind; no token, private key,
local home path or private/preview URL in any shipped text file.
2.0.2: PATCHES.md shipped; every vendored file the build dropped (VENDOR_MANIFEST.json "patches") is absent, every changed one present.
"""
import json
import re
import os
import sys
import zipfile

REQUIRED = ["velorona/__init__.py", "velorona/metadata.txt", "velorona/plugin.py", "velorona/requirements.txt", "velorona/LICENSE",
            "velorona/data/fixed_service_snapshot.json", "velorona/core/countries/usa.py", "velorona/core/countries/base.py",
            "velorona/core/countries/canada.py", "velorona/core/countries/usa_fields.py", "velorona/core/record_source.py",
            "velorona/core/evidence_record.py", "velorona/core/validation.py", "velorona/core/engines/terrestrial.py",
            "velorona/core/batch.py", "velorona/core/processing/provider.py", "velorona/core/processing/terrain_batch.py",
            "velorona/vendor_bootstrap.py", "velorona/THIRD_PARTY_LICENSES", "velorona/LICENSE-GPL-3.0.txt", "velorona/_vendor/VENDOR_MANIFEST.json", "velorona/_vendor/THIRD_PARTY_LICENSES",
            "velorona/PATCHES.md", "velorona/_vendor/PATCHES.md",
            "velorona/data/satnogs_snapshot.json", "velorona/data/satnogs_snapshot.LICENSE.txt"]   # 2.1.1: the CC BY-SA notice travels with the data
BINARY_SUFFIXES = (".so", ".pyd", ".dll", ".dylib", ".exe")
ALLOWED_PRIVATE_LOOKING = {"velorona/_vendor/_fallback/certifi/cacert.pem"}      # public CA bundle (certifi), not a key
SECRET_PATTERNS = [re.compile(p) for p in (r"ghp_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}", r"gh[osu]_[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}",
                                           r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"xox[baprs]-[A-Za-z0-9-]{10,}", r"sk-[A-Za-z0-9]{32,}")]
# Plugin's own files only (vendored packages are third-party code and legitimately mention e.g. localhost in docstrings).
LOCAL_PATTERNS = [re.compile(p) for p in (r"_private/", r"/Users/[A-Za-z]", r"/home/[a-z]", r"[A-Za-z]:\\Users\\", r"/private/tmp/", r"\.pages\.dev",
                                          r"trycloudflare\.com", r"localhost:\d", r"127\.0\.0\.1:\d", r"velorona-repos")]
FORBIDDEN_PREFIX = ["velorona/tests/", "velorona/parity/", "velorona/tools/", "velorona/examples/", "velorona/docs/acceptance/", "velorona/docs/FINALIZATION_STATUS.md", "velorona/docs/UI_INTEGRATION_AUDIT.md", "velorona/.git", "velorona/dist/", "velorona/docs/_"]
MAX_FILE_BYTES = 20 * 1024 * 1024
# 2.1.1 hygiene: agent/development files and internal engineering documents never ship (they stay in the public repository).
DEV_FILES = {"velorona/CLAUDE.md", "velorona/AGENTS.md", "velorona/SESSION_HANDOFF.md", "velorona/requirements-dev.txt",
             "velorona/docs/QUALITY.md", "velorona/docs/EVIDENCE_EXPORT_AUDIT.md"}
ENV_SUFFIXES = (".env", ".dev.vars", ".envrc", ".netrc", ".npmrc", ".pypirc")
# Contact data in the plugin's own files: only the company contact may appear; any other address (a personal mailbox, or one copied from a
# third-party dataset such as the SatNOGS stations list) is a finding. Vendored packages keep their authors' published addresses.
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
ALLOWED_EMAILS = {"map@velorona.ai"}


def main(path, expected=None):
    problems, notes = [], []
    z = zipfile.ZipFile(path)
    infos = [i for i in z.infolist() if not i.is_dir()]
    names = [i.filename for i in infos]
    tops = {n.split("/", 1)[0] for n in names}
    if tops != {"velorona"}:
        problems.append(f"top-level entries are {sorted(tops)}, expected exactly ['velorona']")
    for r in REQUIRED:
        if r not in names:
            problems.append(f"missing {r}")
    for i in z.infolist():                       # directories too: an empty cache folder is still a cache folder
        parts = i.filename.rstrip("/").split("/")[1:]
        if any(p.startswith(".") or p.endswith("_cache") or p in ("__pycache__", "node_modules") for p in parts):
            problems.append(f"hidden, cache or environment entry shipped: {i.filename}")
        low_parts = [p.lower() for p in parts]
        if i.filename not in ALLOWED_PRIVATE_LOOKING and any(p in ("_private", "private", "secrets", "audit", "backup") or p.endswith((".pem", ".key", ".p12")) or p.startswith(("id_rsa", ".env")) for p in low_parts):
            problems.append(f"possibly private entry shipped: {i.filename}")
    for n in names:
        if n in DEV_FILES:
            problems.append(f"development or internal document shipped: {n}")
        if n.rsplit("/", 1)[-1].lower().endswith(ENV_SUFFIXES):
            problems.append(f"environment or credential file shipped: {n}")
        if any(n.startswith(p) for p in FORBIDDEN_PREFIX) or "__pycache__" in n or n.endswith((".pyc", ".DS_Store")):
            problems.append(f"development-only file shipped: {n}")
        low = n.lower()
        if "/tiles/" in low or low.endswith(("usa_extract_wny.json", "/us-overview.json")) or "/us-" in low or "fcc" in low.rsplit("/", 1)[-1]:
            problems.append(f"possible USA data shipped: {n}")
    for i in infos:
        if i.file_size > MAX_FILE_BYTES:
            problems.append(f"{i.filename} is {i.file_size} bytes (> {MAX_FILE_BYTES})")
    for n in names:
        if n.lower().endswith(BINARY_SUFFIXES):
            problems.append(f"binary shipped (plugins.qgis.org rejects binaries): {n}")
    for i in infos:
        if i.file_size > 5 * 1024 * 1024 or not i.filename.endswith((".py", ".txt", ".md", ".json", ".cfg", ".csv", ".ui", ".qml", ".html", ".svg", "LICENSE", "LICENSES", "METADATA", "RECORD")):
            continue
        text = z.read(i.filename).decode("utf-8", "replace")
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                problems.append(f"possible token or private key in {i.filename} ({pat.pattern})")
        if not i.filename.startswith("velorona/_vendor/"):
            for addr in sorted({m.group(0) for m in EMAIL.finditer(text)} - ALLOWED_EMAILS):
                problems.append(f"e-mail address in {i.filename}: {addr[:2]}***@{addr.split('@', 1)[1]} (only {sorted(ALLOWED_EMAILS)} may ship)")
            for pat in LOCAL_PATTERNS:
                m = pat.search(text)
                if m:
                    problems.append(f"local path or private URL in {i.filename}: {text[max(0, m.start() - 30):m.end() + 30]!r}")
    if "velorona/_vendor/VENDOR_MANIFEST.json" in names:
        manifest = json.loads(z.read("velorona/_vendor/VENDOR_MANIFEST.json"))
        for dist, info in sorted(manifest.items()):
            base = "velorona/_vendor/" + ("_fallback/" if info["placement"] == "fallback" else "")
            for imp in info["import_names"]:
                if f"{base}{imp}/__init__.py" not in names and f"{base}{imp}.py" not in names:
                    problems.append(f"bundled package {dist} has no {base}{imp}")
            for lic in info["licence_files"]:
                if f"velorona/_vendor/{lic}" not in names:
                    problems.append(f"bundled package {dist}: licence file {lic} missing")
            for patch in info.get("patches", []):           # 2.0.2: a dropped vendored file must not be in the ZIP; a changed one must be
                shipped = f"{base}{patch['path']}" in names
                if shipped != (patch["kind"] != "drop"):
                    problems.append(f"bundled package {dist}: patched file {patch['path']} is {'shipped' if shipped else 'missing'}")
            notes.append(f"bundled: {dist} {info['version']} ({info['licence']}, {info['placement']}, {len(info.get('patches', []))} patches)")
    meta = dict(line.split("=", 1) for line in z.read("velorona/metadata.txt").decode().splitlines() if "=" in line and not line.startswith(" "))
    version = meta.get("version", "").strip()
    notes.append(f"metadata.txt: name={meta.get('name')} version={version} qgisMinimumVersion={meta.get('qgisMinimumVersion')}")
    if expected and version != expected:
        problems.append(f"metadata.txt version {version!r} != expected {expected!r}")
    # The QGIS plugin repository reads metadata.txt with Python's configparser (interpolation on): a lone '%' is rejected.
    import configparser
    parser = configparser.ConfigParser()
    try:
        parser.read_string(z.read("velorona/metadata.txt").decode("utf-8"))
        for key in parser["general"]:
            parser["general"][key]
        notes.append("metadata.txt parses with configparser interpolation (as the plugin repository does)")
    except (configparser.Error, KeyError) as exc:
        problems.append(f"metadata.txt is rejected by the plugin repository's parser: {str(exc)[:160]}")
    # The licence of the combined ZIP must be stated the same way everywhere (bundled Apache-2.0 libraries -> GPL-3.0-or-later).
    if meta.get("license", "").strip() != "GPL-3.0-or-later":
        problems.append(f"metadata.txt license={meta.get('license')!r}; the ZIP bundles Apache-2.0 code, so it must be GPL-3.0-or-later")
    if "velorona/THIRD_PARTY_LICENSES" in names and "GPL-3.0-or-later" not in z.read("velorona/THIRD_PARTY_LICENSES").decode("utf-8", "replace"):
        problems.append("THIRD_PARTY_LICENSES does not state GPL-3.0-or-later for the combined ZIP")
    if "velorona/LICENSE-GPL-3.0.txt" in names and "Version 3, 29 June 2007" not in z.read("velorona/LICENSE-GPL-3.0.txt").decode("utf-8", "replace"):
        problems.append("LICENSE-GPL-3.0.txt is not the GNU GPL version 3 text")
    req = z.read("velorona/requirements.txt").decode()
    notes.append("requirements.txt: " + "; ".join(ln for ln in req.splitlines() if ln and not ln.startswith("#")))
    total = sum(i.file_size for i in infos)
    notes.append(f"{len(names)} files, {total / 1e6:.1f} MB uncompressed, zip {os.path.getsize(path) / 1e6:.1f} MB")
    for n in notes:
        print("  " + n)
    for p in problems:
        print("  PROBLEM", p)
    print("PASS" if not problems else "FAIL")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
