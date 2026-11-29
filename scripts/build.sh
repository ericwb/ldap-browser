#!/usr/bin/env bash
# Assemble the loadable extensions from the shared code in extension/ and the
# per-browser files in platforms/<browser>/:
#
#   build/chrome/    load with chrome://extensions -> Developer mode -> Load unpacked
#   build/firefox/   load with about:debugging -> This Firefox -> Load Temporary Add-on
#                    (pick build/firefox/manifest.json)
#
# Usage: scripts/build.sh [VERSION]
#
# VERSION is stamped into both manifests (default: leave the source's 0.0.0,
# which marks a development build). Set BUILD_DIR to build somewhere else.
# Re-run after editing anything under extension/ or platforms/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${BUILD_DIR:-$ROOT/build}"
VERSION="${1:-}"

for browser in chrome firefox; do
  dest="$OUT/$browser"
  rm -rf "$dest"
  mkdir -p "$dest"
  cp -R "$ROOT/extension/." "$dest/"
  cp -R "$ROOT/platforms/$browser/." "$dest/"
  cp "$ROOT/LICENSE" "$dest/"
  if [[ -n "$VERSION" ]]; then
    python3 - "$dest/manifest.json" "$VERSION" <<'PY'
import json, sys
path, version = sys.argv[1:]
manifest = json.load(open(path))
manifest["version"] = version
with open(path, "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
  fi
done
echo "Built $OUT/chrome and $OUT/firefox${VERSION:+ (version $VERSION)}"
