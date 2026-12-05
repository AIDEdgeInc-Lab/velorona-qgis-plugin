#!/usr/bin/env python3
"""Runs the plugins.qgis.org security scan locally on the BUILT ZIP (2.0.2). Exit 1 on any Bandit finding.

    python tools/scan_zip.py [dist/velorona-<version>.zip]      (default: the ZIP for metadata.txt's version)

What plugins.qgis.org does (qgis/QGIS-Plugins-Website, qgis-app/plugins/security_scanner.py, read 2026-12-04 at commit 3eae27cd):
  bandit -r <extracted ZIP> -f json --quiet -t <admin-enabled tests>      Bandit ~=1.9 (dockerize/docker/REQUIREMENTS.txt)
  every .py file, _vendor/ and any tests included; no -ll when tests are enabled, so LOW findings count; any finding fails the "Bandit"
  check, whose severity is "critical" (blocks publication). The enabled tests are every Bandit test except B109, B404, B410 and B411
  (bandit_rules.json). Flake8 (--max-line-length=120) is reported as information only.

This script is at least as strict: Bandit's FULL default test set (a superset of the site's list), every severity and confidence, over every
file of the extracted ZIP, and --ignore-nosec so a `# nosec` comment can never hide a finding here even if the site honoured it. Then flake8
with the site's options, printed for information (never fails this script).
"""
from __future__ import annotations

import collections
import json
import os
import shutil
import subprocess  # nosec B404 - runs the bandit and flake8 modules of this interpreter on a local folder
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SITE_BANDIT = "1.9"                       # plugins.qgis.org pins bandit~=1.9
FLAKE8_SITE_CRITICAL = ("E901", "E902", "E999", "F821", "F823", "F831")   # listed as CRITICAL on the site's rules page (the code treats flake8 as info)


def _version() -> str:
    for line in open(os.path.join(PLUGIN, "metadata.txt"), encoding="utf-8"):
        if line.startswith("version="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no version= in metadata.txt")


def _extract(zip_path: str, dest: str) -> int:
    root = os.path.realpath(dest)
    count = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            target = os.path.realpath(os.path.join(dest, info.filename))
            if not (target + os.sep).startswith(root + os.sep):
                raise SystemExit(f"scan_zip: entry escapes the extraction folder: {info.filename}")
            count += info.filename.endswith(".py")
        z.extractall(dest)
    return count


def bandit(folder: str) -> tuple[list[dict], list[dict], str]:
    out = subprocess.run([sys.executable, "-m", "bandit", "-r", folder, "-f", "json", "--quiet", "--ignore-nosec"],   # nosec B603
                         capture_output=True, text=True, timeout=600)
    try:
        report = json.loads(out.stdout)
    except ValueError:
        raise SystemExit(f"scan_zip: bandit gave no JSON report (exit {out.returncode}): {out.stderr[:400]}")
    version = subprocess.run([sys.executable, "-m", "bandit", "--version"], capture_output=True, text=True,   # nosec B603
                             timeout=60).stdout.split()[1:2]
    return report.get("results", []), report.get("errors", []), (version[0] if version else "?")


def flake8(folder: str) -> list[str]:
    out = subprocess.run([sys.executable, "-m", "flake8", "--max-line-length=120", folder], capture_output=True, text=True,   # nosec B603
                         timeout=600)
    if out.returncode not in (0, 1):
        return [f"(flake8 not run: {out.stderr.strip()[:200] or 'not installed'})"]
    return [ln for ln in out.stdout.splitlines() if ln.strip()]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    zip_path = argv[0] if argv else os.path.join(PLUGIN, "dist", f"velorona-{_version()}.zip")
    work = tempfile.mkdtemp(prefix="velorona-scan-")
    try:
        n_py = _extract(zip_path, work)
        results, errors, version = bandit(work)
        print(f"bandit {version} (site: ~={SITE_BANDIT}) on {os.path.basename(zip_path)}: {n_py} .py files, full test set, all severities, "
              f"nosec ignored")
        if not version.startswith(SITE_BANDIT + "."):
            print(f"  NOTE: bandit {version} differs from the site's ~={SITE_BANDIT}; install bandit~={SITE_BANDIT} for an exact match")
        for r in results:
            print(f"  FINDING {r['test_id']} {r['issue_severity']}/{r['issue_confidence']} {os.path.relpath(r['filename'], work)}:{r['line_number']}"
                  f"  {r['issue_text']}")
        for e in errors:
            print(f"  ERROR {os.path.relpath(e.get('filename', ''), work)}: {e.get('reason', '')}")
        lines = flake8(work)
        codes = collections.Counter(ln.split(": ", 1)[1].split()[0] for ln in lines if ": " in ln)
        critical = {c: n for c, n in codes.items() if c in FLAKE8_SITE_CRITICAL}
        print(f"flake8 (information only, not blocking): {sum(codes.values())} messages"
              + (": " + ", ".join(f"{c} x{n}" for c, n in codes.most_common(12)) if codes else "")
              + (f"; site-'critical' codes: {critical}" if critical else "; none of the codes the site lists as critical"))
        if results or errors:
            print(f"ZIP SCAN FAILED: {len(results)} Bandit finding(s), {len(errors)} error(s); plugins.qgis.org would block this ZIP",
                  file=sys.stderr)
            return 1
        print("ZIP scan: 0 Bandit findings")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
