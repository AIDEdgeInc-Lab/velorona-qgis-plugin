#!/bin/sh
# Builds the installable QGIS plugin ZIP.
#
# QGIS expects the archive to contain exactly one top-level directory whose
# name is the plugin's Python package (here: velorona), so that extracting it
# into the profile's python/plugins/ yields python/plugins/velorona/.
#
#   ./tools/package.sh          -> dist/velorona-<version>.zip
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
PLUGIN="$(dirname "$HERE")"
NAME="velorona"
VERSION="$(sed -n 's/^version=//p' "$PLUGIN/metadata.txt" | tr -d '[:space:]')"

if [ -z "$VERSION" ]; then
    echo "could not read version= from metadata.txt" >&2
    exit 1
fi

DIST="$PLUGIN/dist"
STAGE="$DIST/stage"
ZIP="$DIST/${NAME}-${VERSION}.zip"

rm -rf "$STAGE" "$ZIP"
mkdir -p "$STAGE/$NAME"

# Runtime content only. tests/, examples/ (a made-up two-site sample CSV: sample data does not ship), tools/, parity/ (the Map/QGIS parity harness and fixtures), the internal SESSION_HANDOFF.md and the
# GitHub community files (.github/, CONTRIBUTING.md) are development-only; caches and
# build output never ship: every dotted cache folder (.ruff_cache, .mypy_cache, .pytest_cache, ...), virtualenvs and env files.
tar -C "$PLUGIN" -cf - \
    --exclude='.git' \
    --exclude='.gitignore' \
    --exclude='__pycache__' \
    --exclude='*.py[cod]' \
    --exclude='.pytest_cache' \
    --exclude='.*_cache' \
    --exclude='.cache' \
    --exclude='.hypothesis' \
    --exclude='.tox' \
    --exclude='.venv' \
    --exclude='.env' \
    --exclude='.env.*' \
    --exclude='.DS_Store' \
    --exclude='dist' \
    --exclude='tests' \
    --exclude='examples' \
    --exclude='docs/acceptance' \
    --exclude='docs/FINALIZATION_STATUS.md' \
    --exclude='docs/UI_INTEGRATION_AUDIT.md' \
    --exclude='tools' \
    --exclude='parity' \
    --exclude='SESSION_HANDOFF.md' \
    --exclude='.github' \
    --exclude='CONTRIBUTING.md' \
    --exclude='CLAUDE.md' \
    --exclude='AGENTS.md' \
    --exclude='requirements-dev.txt' \
    --exclude='docs/QUALITY.md' \
    --exclude='docs/EVIDENCE_EXPORT_AUDIT.md' \
    . | tar -C "$STAGE/$NAME" -xf -

(cd "$STAGE" && zip -qr9 "$ZIP" "$NAME")
rm -rf "$STAGE"

echo "built: $ZIP"
ls -lh "$ZIP" | awk '{print "size:", $5}'
