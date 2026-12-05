#!/usr/bin/env python3
"""Runs the plugins.qgis.org security scan locally on the BUILT ZIP (2.0.2; flake8 since 2.0.4). Exit 1 on any Bandit or flake8 finding.

    python tools/scan_zip.py [dist/velorona-<version>.zip]      (default: the ZIP for metadata.txt's version)

What plugins.qgis.org does (qgis/QGIS-Plugins-Website, qgis-app/plugins/security_scanner.py, read 2026-12-04 at commit 3eae27cd):
  bandit -r <extracted ZIP> -f json --quiet -t <admin-enabled tests>      Bandit ~=1.9 (dockerize/docker/REQUIREMENTS.txt)
  every .py file, _vendor/ and any tests included; no -ll when tests are enabled, so LOW findings count; any finding fails the "Bandit"
  check, whose severity is "critical" (blocks publication). The enabled tests are every Bandit test except B109, B404, B410 and B411
  (bandit_rules.json).
  flake8 --format=json --max-line-length=120 --select <admin-enabled codes> <every .py file>      flake8 ~=7.3; codes in flake8_rules.json
  (FLAKE8_SITE_SELECT below). The site reports these findings on the version page.

This script is at least as strict: Bandit's FULL default test set (a superset of the site's list), every severity and confidence, over every
file of the extracted ZIP, and --ignore-nosec so a `# nosec` comment can never hide a finding here even if the site honoured it. Then flake8
exactly as the site runs it, and since 2.0.4 any flake8 finding fails too (goal: zero findings on the site's scan). The full default flake8
style count is printed for information only.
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
# The flake8 codes plugins.qgis.org enables (qgis-app/plugins/management/commands/data/flake8_rules.json, "enabled": true, commit 3eae27cd).
# C901 is selected but inactive there too: the site passes no --max-complexity.
FLAKE8_SITE_SELECT = ("C901,E101,E711,E712,E713,E714,E721,E722,E731,E741,E742,E743,E901,E902,E999,F402,F403,F404,F405,F811,F821,F822,"
                      "F823,F831,F901,W605")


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


def flake8(folder: str, select: str = "") -> list[str]:
    """flake8 with the site's options (--max-line-length=120, and --select when given). Raises SystemExit if flake8 cannot run."""
    cmd = [sys.executable, "-m", "flake8", "--max-line-length=120"] + (["--select", select] if select else []) + [folder]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=600)   # nosec B603 - this interpreter's flake8 on a local folder
    if out.returncode not in (0, 1):
        raise SystemExit(f"scan_zip: flake8 did not run (exit {out.returncode}): {out.stderr.strip()[:300] or 'not installed'}")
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
        site = flake8(work, FLAKE8_SITE_SELECT)
        print(f"flake8 with the site's settings (--max-line-length=120 --select <{len(FLAKE8_SITE_SELECT.split(','))} enabled codes>): "
              f"{len(site)} finding(s)")
        for ln in site:
            print("  FINDING " + os.path.relpath(ln, work) if ln.startswith(work) else "  FINDING " + ln)
        style = flake8(work)
        codes = collections.Counter(ln.split(": ", 1)[1].split()[0] for ln in style if ": " in ln)
        print(f"flake8 full default style set (information only, not run by the site): {sum(codes.values())} messages")
        if results or errors or site:
            print(f"ZIP SCAN FAILED: {len(results)} Bandit finding(s), {len(errors)} Bandit error(s), {len(site)} flake8 finding(s)",
                  file=sys.stderr)
            return 1
        print("ZIP scan: 0 Bandit findings, 0 flake8 findings")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
