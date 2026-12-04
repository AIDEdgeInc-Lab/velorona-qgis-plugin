#!/bin/sh
# Runs tests/qgis_app_acceptance.py inside the REAL QGIS application (offscreen), in a profile under PROFILES (never your own profile).
#   tools/acceptance_qgis.sh <mode> <profiles-dir> <out-dir> [zip]
#     mode: install | seed | upgrade | restart          (see tests/qgis_app_acceptance.py; VELORONA_ACCEPT_EXPECT for restart)
# QGIS's Python user site is hidden (PYTHONNOUSERSITE=1), so libraries pip-installed into ~/.local are invisible: a clean install means clean.
# EXTRA_PYTHONPATH (optional) is put on QGIS's Python path, e.g. the 1.x-era libraries a 1.1.12 user had installed (seed/upgrade).
# QGIS_APP defaults to /Applications/QGIS-final-4_2_2.app. Exit 0 when every check in report-<mode>.json passed.
set -u
MODE="$1"; PROFILES="$2"; OUT="$3"; ZIP="${4:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$HERE")"
QGIS_APP="${QGIS_APP:-/Applications/QGIS-final-4_2_2.app}"
mkdir -p "$PROFILES" "$OUT"
# A fresh profile makes QGIS store a random auth master password in the macOS Keychain, which waits for a Keychain prompt that cannot appear
# offscreen. QGIS_AUTH_PASSWORD_FILE is QGIS's headless alternative; Velorona does not use QGIS authentication, so nothing under test changes.
INI="$PROFILES/profiles/acceptance/qgis.org/QGIS4.ini"
if [ ! -f "$INI" ]; then mkdir -p "$(dirname "$INI")"; printf '[authentication]\nuse-password-helper=false\ngenerate-random-password-for-keychain=false\n' > "$INI"; fi
[ -f "$PROFILES/.qgis-auth-password" ] || { umask 077; LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32 > "$PROFILES/.qgis-auth-password"; }
rm -f "$OUT/report-$MODE.json"
env PYTHONNOUSERSITE=1 QT_QPA_PLATFORM=offscreen QGIS_AUTH_PASSWORD_FILE="$PROFILES/.qgis-auth-password" ${EXTRA_PYTHONPATH:+PYTHONPATH="$EXTRA_PYTHONPATH"} \
    VELORONA_ACCEPT_MODE="$MODE" VELORONA_ACCEPT_OUT="$OUT" VELORONA_ACCEPT_ZIP="$ZIP" \
    "${QGIS_BIN:-$QGIS_APP/Contents/MacOS/$(basename "$QGIS_APP" .app)}" --profiles-path "$PROFILES" --profile acceptance --nologo --noversioncheck \
    --code "$ROOT/tests/qgis_app_acceptance.py" >"$OUT/qgis-$MODE.log" 2>&1 &
PID=$!
i=0
while kill -0 $PID 2>/dev/null && [ $i -lt "${ACCEPT_TIMEOUT:-420}" ]; do sleep 1; i=$((i+1)); done
if kill -0 $PID 2>/dev/null; then kill $PID; echo "TIMEOUT after ${i}s (see $OUT/qgis-$MODE.log)"; exit 2; fi
[ -f "$OUT/report-$MODE.json" ] || { echo "no report written (see $OUT/qgis-$MODE.log)"; exit 2; }
python3 - "$OUT/report-$MODE.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
for c in r["checks"]:
    print(f"  [{'PASS' if c['ok'] else 'FAIL'}] {c['name']}" + (f"  -- {c['detail'][:300]}" if c["detail"] and (not c["ok"] or len(c["detail"]) < 160) else ""))
print(f"{r['mode']}: {r['passed']}/{r['total']} passed")
sys.exit(0 if r["passed"] == r["total"] and r["total"] else 1)
PY
