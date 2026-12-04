#!/usr/bin/env python3
"""Builds the release ZIP locally (no GitHub Actions needed). Pure stdlib.

    python3 tools/build_plugin.py [--wheel-dir DIR] [--skip-vendor]

Steps, each fatal on failure:
  1. tools/vendor_deps.py   -> _vendor/ from tools/vendor.lock (sha256-verified, pure-Python only)
  2. tools/package.sh       -> dist/velorona-<version>.zip
  3. binary scan            -> the ZIP must contain no .so .pyd .dll .dylib .exe (plugins.qgis.org rejects binaries); also checks file
                               headers (ELF, Mach-O, PE) so a renamed binary is caught too
  4. tools/verify_package.py (structure, metadata, no development/private files, bundled packages present)
Prints the ZIP size and flags it when over 20 MB.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BINARY_SUFFIXES = (".so", ".pyd", ".dll", ".dylib", ".exe")
BINARY_MAGIC = (b"\x7fELF", b"MZ", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")
SIZE_FLAG_BYTES = 20 * 1024 * 1024


def binary_entries(zip_path: str) -> list[str]:
    found = []
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name.lower().endswith(BINARY_SUFFIXES):
                found.append(name)
                continue
            with z.open(info) as f:
                head = f.read(4)
            if any(head.startswith(m) for m in BINARY_MAGIC) and not name.endswith((".png", ".jpg", ".svg", ".qm", ".json", ".txt")):
                found.append(f"{name} (binary header)")
    return found


def version() -> str:
    for line in open(os.path.join(PLUGIN, "metadata.txt"), encoding="utf-8"):
        if line.startswith("version="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no version= in metadata.txt")


def main(argv=None) -> int:
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--wheel-dir", help="wheel cache passed to vendor_deps.py (cached wheels are re-verified)")
    ap.add_argument("--skip-vendor", action="store_true", help="reuse the existing _vendor/ (still verified by the checks below)")
    args = ap.parse_args(argv)
    py = sys.executable
    if not args.skip_vendor:
        cmd = [py, os.path.join(HERE, "vendor_deps.py")] + (["--wheel-dir", args.wheel_dir] if args.wheel_dir else [])
        if subprocess.call(cmd) != 0:
            print("BUILD FAILED: vendor_deps.py", file=sys.stderr)
            return 1
    if not os.path.isdir(os.path.join(PLUGIN, "_vendor")):
        print("BUILD FAILED: no _vendor/ (run without --skip-vendor)", file=sys.stderr)
        return 1
    if subprocess.call(["sh", os.path.join(HERE, "package.sh")]) != 0:   # nosec B603 B607 - fixed local script
        print("BUILD FAILED: package.sh", file=sys.stderr)
        return 1
    v = version()
    zip_path = os.path.join(PLUGIN, "dist", f"velorona-{v}.zip")
    binaries = binary_entries(zip_path)
    if binaries:
        for b in binaries:
            print(f"  BINARY {b}", file=sys.stderr)
        print(f"BUILD FAILED: {len(binaries)} binary file(s) in {zip_path}; plugins.qgis.org rejects binaries", file=sys.stderr)
        os.remove(zip_path)
        return 1
    print("binary scan: 0 binaries (.so .pyd .dll .dylib .exe, ELF/Mach-O/PE headers)")
    if subprocess.call([py, os.path.join(HERE, "verify_package.py"), zip_path, v]) != 0:   # nosec B603 - fixed local script
        print("BUILD FAILED: verify_package.py", file=sys.stderr)
        return 1
    size = os.path.getsize(zip_path)
    flag = "  (OVER 20 MB: flag before uploading)" if size > SIZE_FLAG_BYTES else ""
    print(f"built {zip_path}: {size} bytes ({size / 1e6:.2f} MB){flag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
