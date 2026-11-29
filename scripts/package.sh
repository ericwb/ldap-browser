#!/usr/bin/env bash
# Build release artifacts into dist/:
#
#   ldap-browser-chrome-<ver>.zip           Chrome extension, in a folder for "Load unpacked"
#                                           (keeps the manifest "key", so the extension ID
#                                           matches the one the helper installer allows)
#   ldap-browser-chrome-<ver>-webstore.zip  the same without "key", for Chrome Web Store upload
#   ldap-browser-firefox-<ver>.xpi          Firefox add-on (unsigned; the release workflow can
#                                           also sign it on addons.mozilla.org)
#   ldap-browser-helper-<ver>.tar.gz        native helper + installers (macOS/Linux), for both
#   ldap-browser-helper-<ver>.zip           the same, for Windows
#   get-helper.sh / get-helper.ps1          one-command helper install (downloads the
#                                           helper bundle of this same version)
#   *.sha256                                checksums
#
# Usage: scripts/package.sh [VERSION]
#
# Versions come from release tags: the release workflow passes the tag (v1.2.3
# or 1.2.3). Without an argument, the tag on HEAD is used if there is one,
# otherwise 0.0.0 (a development build). The version is stamped into staged
# copies of the manifests and the helper; the source tree is never modified
# and always says 0.0.0.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="${1:-}"
VERSION="${VERSION#v}"
if [[ -z "$VERSION" ]]; then
  VERSION="$(git describe --tags --exact-match 2>/dev/null || echo 0.0.0)"
  VERSION="${VERSION#v}"
fi
# Valid for both browsers: 1-4 dot-separated integers, each 0-65535 with no
# leading zeros (Chrome's rule, which also satisfies Firefox; no pre-release tags).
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
mkdir -p "$STAGE"
rm -f "$DIST"/ldap-browser-* "$DIST"/get-helper.*

# Fixed timestamps and file order make the archives reproducible.
reproducible() { find "$@" -exec touch -t 198001010000 {} +; }
zip_contents() { (cd "$1" && find . -type f ! -name '.*' | LC_ALL=C sort | sed 's|^\./||' | zip -X -q "$2" -@); }

# --- extensions ----------------------------------------------------------------
BUILD_DIR="$STAGE/build" scripts/build.sh "$VERSION" >/dev/null
CHROME="ldap-browser-chrome-$VERSION"
FIREFOX="ldap-browser-firefox-$VERSION"

# Chrome, unpacked: files inside an ldap-browser-chrome-<ver>/ folder to unzip and load.
mkdir -p "$STAGE/unpacked"
cp -R "$STAGE/build/chrome" "$STAGE/unpacked/$CHROME"
reproducible "$STAGE/unpacked"
(cd "$STAGE/unpacked" && find "$CHROME" -type f ! -name '.*' | LC_ALL=C sort | zip -X -q "$DIST/$CHROME.zip" -@)

# Chrome Web Store: manifest.json at the root, and no "key" (the store assigns
# its own ID and rejects a key it didn't issue).
cp -R "$STAGE/build/chrome" "$STAGE/webstore"
python3 - "$STAGE/webstore/manifest.json" <<'PY'
import json, sys
path = sys.argv[1]
manifest = json.load(open(path))
manifest.pop("key", None)
with open(path, "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
reproducible "$STAGE/webstore"
zip_contents "$STAGE/webstore" "$DIST/$CHROME-webstore.zip"

# Firefox: an .xpi is a zip with manifest.json at the root.
reproducible "$STAGE/build/firefox"
zip_contents "$STAGE/build/firefox" "$DIST/$FIREFOX.xpi"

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
reproducible "$B"
tar -C "$STAGE" -czf "$DIST/$NAME.tar.gz" "$NAME"
(cd "$STAGE" && find "$NAME" -type f | LC_ALL=C sort | zip -X -q "$DIST/$NAME.zip" -@)

# --- one-command installers --------------------------------------------------------
for f in get-helper.sh get-helper.ps1; do
  sed "s/@VERSION@/$VERSION/" "scripts/$f" > "$DIST/$f"
  grep -q "\"$VERSION\"" "$DIST/$f" || { echo "error: version not stamped into $f" >&2; exit 1; }
done
chmod 755 "$DIST/get-helper.sh"

# --- checksums -----------------------------------------------------------------
cd "$DIST"
for f in "$CHROME".zip "$CHROME"-webstore.zip "$FIREFOX".xpi "$NAME".tar.gz "$NAME".zip get-helper.sh get-helper.ps1; do
  shasum -a 256 "$f" > "$f.sha256"
done
ls -l "$DIST"/ldap-browser-* "$DIST"/get-helper.*
