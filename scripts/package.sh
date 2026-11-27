#!/usr/bin/env bash
# Build release artifacts into dist/:
#
#   ldap-browser-<ver>.zip              the extension, in a folder for "Load unpacked"
#                                       (keeps the manifest "key", so the extension ID
#                                       matches the one the helper installer allows)
#   ldap-browser-<ver>-webstore.zip     the same without "key", for Chrome Web Store upload
#   ldap-browser-helper-<ver>.tar.gz    native helper + installers (macOS/Linux)
#   ldap-browser-helper-<ver>.zip       the same, for Windows
#   *.sha256                            checksums
#
# Usage: scripts/package.sh [VERSION]
#
# Versions come from release tags: the release workflow passes the tag (v1.2.3
# or 1.2.3). Without an argument, the tag on HEAD is used if there is one,
# otherwise 0.0.0 (a development build). The version is stamped into staged
# copies of the extension manifest and the helper; the source tree is never
# modified and always says 0.0.0.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="${1:-}"
VERSION="${VERSION#v}"
if [[ -z "$VERSION" ]]; then
  VERSION="$(git describe --tags --exact-match 2>/dev/null || echo 0.0.0)"
  VERSION="${VERSION#v}"
fi
# Chrome extension versions are 1-4 dot-separated integers, each 0-65535
# with no leading zeros (no pre-release tags).
if ! python3 -c '
import re, sys
v = sys.argv[1]
ok = re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){0,3}", v)
sys.exit(not (ok and all(int(p) <= 65535 for p in v.split("."))))
' "$VERSION"; then
  echo "error: '$VERSION' is not a valid extension version (e.g. 1.2.3)" >&2
  exit 1
fi

DIST="${DIST:-$ROOT/dist}"
STAGE="$DIST/stage"
rm -rf "$STAGE"
mkdir -p "$STAGE/extension" "$STAGE/webstore" "$STAGE/unpacked"
rm -f "$DIST"/ldap-browser-*

# --- extension ---------------------------------------------------------------
EXT_NAME="ldap-browser-$VERSION"
cp -R extension/. "$STAGE/extension/"
cp LICENSE "$STAGE/extension/"
python3 - "$STAGE/extension/manifest.json" "$VERSION" <<'PY'
import json, sys
path, version = sys.argv[1:]
manifest = json.load(open(path))
manifest["version"] = version
with open(path, "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
# The Chrome Web Store assigns its own ID and rejects a "key" it didn't issue.
cp -R "$STAGE/extension/." "$STAGE/webstore/"
python3 - "$STAGE/webstore/manifest.json" <<'PY'
import json, sys
path = sys.argv[1]
manifest = json.load(open(path))
manifest.pop("key", None)
with open(path, "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
cp -R "$STAGE/extension" "$STAGE/unpacked/$EXT_NAME"
# Fixed timestamps and file order make the archives reproducible.
find "$STAGE/extension" "$STAGE/webstore" "$STAGE/unpacked" -exec touch -t 198001010000 {} +
# Unpacked build: files inside an ldap-browser-<ver>/ folder to unzip and load.
(cd "$STAGE/unpacked" && find "$EXT_NAME" -type f ! -name '.*' | LC_ALL=C sort | zip -X -q "$DIST/$EXT_NAME.zip" -@)
# Web Store build: manifest.json at the root of the zip.
(cd "$STAGE/webstore" && find . -type f ! -name '.*' | LC_ALL=C sort | sed 's|^\./||' | zip -X -q "$DIST/$EXT_NAME-webstore.zip" -@)

# --- helper bundle -----------------------------------------------------------
NAME="ldap-browser-helper-$VERSION"
B="$STAGE/$NAME"
mkdir -p "$B/host"
cp install.sh install.ps1 README.md "$B/"
cp host/ldap_browser_host.py host/requirements.txt "$B/host/"
python3 - "$B/host/ldap_browser_host.py" "$VERSION" <<'PY'
import re, sys
path, version = sys.argv[1:]
src = open(path).read()
src, n = re.subn(r'^__version__ = ".*"$', '__version__ = "%s"' % version, src, count=1, flags=re.M)
assert n == 1, "__version__ not found in helper"
open(path, "w").write(src)
PY
cp LICENSE "$B/"
chmod 755 "$B/install.sh"
find "$B" -exec touch -t 198001010000 {} +
tar -C "$STAGE" -czf "$DIST/$NAME.tar.gz" "$NAME"
(cd "$STAGE" && find "$NAME" -type f | LC_ALL=C sort | zip -X -q "$DIST/$NAME.zip" -@)

# --- checksums -----------------------------------------------------------------
cd "$DIST"
for f in "$EXT_NAME".zip "$EXT_NAME"-webstore.zip "$NAME".tar.gz "$NAME".zip; do
  shasum -a 256 "$f" > "$f.sha256"
done
ls -l "$DIST"/ldap-browser-*
