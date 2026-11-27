#!/usr/bin/env bash
# Installs the LDAP Browser native helper for Chrome and other Chromium-based
# browsers (Chromium, Edge, Brave, Vivaldi) on macOS and Linux.
#
#   ./install.sh                                  install / update
#   ./install.sh --extension-id <id> [...]        also allow another extension ID
#                                                 (e.g. the Chrome Web Store build)
#   ./install.sh --uninstall
#
# It creates a private Python virtualenv in host/.venv, installs ldap3 into
# it, and registers host/ldap_browser_host with each installed browser via a
# native messaging manifest in your home directory. No root access is needed.
set -euo pipefail

NAME="ldap_browser_host"
# ID of the unpacked extension, fixed by the "key" in extension/manifest.json.
EXT_IDS=("nafnjcbgakncgbjkadbdonfdpkhcjddf")
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST_DIR="$ROOT/host"
VENV="$HOST_DIR/.venv"
LAUNCHER="$HOST_DIR/$NAME"

UNINSTALL=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --uninstall) UNINSTALL=1 ;;
    --extension-id)
      [[ $# -ge 2 && "$2" =~ ^[a-p]{32}$ ]] || { echo "--extension-id needs a 32-letter Chrome extension ID (a-p)." >&2; exit 1; }
      EXT_IDS+=("$2"); shift ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
  shift
done

# Each Chromium-based browser reads native messaging manifests from its own
# per-user directory: <browser config dir>/NativeMessagingHosts.
case "$(uname -s)" in
  Darwin)
    BASE="$HOME/Library/Application Support"
    BROWSERS=("Google/Chrome" "Google/Chrome Beta" "Google/Chrome Canary" "Chromium"
              "Microsoft Edge" "BraveSoftware/Brave-Browser" "Vivaldi") ;;
  Linux)
    BASE="${XDG_CONFIG_HOME:-$HOME/.config}"
    BROWSERS=("google-chrome" "google-chrome-beta" "google-chrome-unstable" "chromium"
              "microsoft-edge" "BraveSoftware/Brave-Browser" "vivaldi") ;;
  *) echo "Unsupported OS: $(uname -s). On Windows run install.ps1." >&2; exit 1 ;;
esac

if [[ $UNINSTALL == 1 ]]; then
  for b in "${BROWSERS[@]}"; do
    m="$BASE/$b/NativeMessagingHosts/$NAME.json"
    [[ -f "$m" ]] && rm -f "$m" && echo "Removed $m"
  done
  rm -f "$LAUNCHER"
  rm -rf "$VENV"
  echo "Removed the helper's launcher and virtualenv."
  exit 0
fi

# Register with every browser that has a profile directory; if none do yet,
# register with Chrome so it works once Chrome is first run.
TARGETS=()
for b in "${BROWSERS[@]}"; do
  [[ -d "$BASE/$b" ]] && TARGETS+=("$BASE/$b/NativeMessagingHosts")
done
[[ ${#TARGETS[@]} -gt 0 ]] || TARGETS=("$BASE/${BROWSERS[0]}/NativeMessagingHosts")

# Oldest Python release that is still supported upstream (3.10 reached
# end-of-life on 2026-10-01). Bump this as releases age out:
# https://devguide.python.org/versions/
MIN_MINOR=11

supported() {
  "$1" -c "import sys; sys.exit(not (sys.version_info[0] == 3 and sys.version_info[1] >= $MIN_MINOR))" 2>/dev/null
}

PYTHON="${PYTHON:-}"
if [[ -n "$PYTHON" ]]; then
  supported "$PYTHON" || { echo "$PYTHON is older than Python 3.$MIN_MINOR (end-of-life). Install a supported Python." >&2; exit 1; }
else
  # Prefer the newest installed release.
  for p in python3.15 python3.14 python3.13 python3.12 python3.11 python3 python; do
    if command -v "$p" >/dev/null && supported "$p"; then
      PYTHON="$(command -v "$p")"; break
    fi
  done
fi
[[ -n "$PYTHON" ]] || {
  echo "Python 3.$MIN_MINOR or newer is required; older releases are end-of-life." >&2
  echo "Install a current Python (e.g. 'brew install python' or python.org), or set PYTHON=/path/to/python3." >&2
  exit 1
}

echo "Using $("$PYTHON" --version) at $PYTHON"
"$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HOST_DIR/requirements.txt"

# The browser starts the helper with a minimal environment, so the launcher
# uses absolute paths and runs Python isolated from the user's site/env settings.
cat > "$LAUNCHER" <<SH
#!/bin/sh
exec "$VENV/bin/python" -I "$HOST_DIR/ldap_browser_host.py" "\$@"
SH
chmod 755 "$LAUNCHER"

for dir in "${TARGETS[@]}"; do
  mkdir -p "$dir"
  "$VENV/bin/python" - "$dir/$NAME.json" "$LAUNCHER" "${EXT_IDS[@]}" <<'PY'
import json, sys
manifest, launcher, *ids = sys.argv[1:]
with open(manifest, "w") as f:
    json.dump({
        "name": "ldap_browser_host",
        "description": "LDAP Browser native helper",
        "path": launcher,
        "type": "stdio",
        "allowed_origins": ["chrome-extension://%s/" % i for i in dict.fromkeys(ids)],
    }, f, indent=2)
    f.write("\n")
PY
  echo "Registered $dir/$NAME.json"
done

# Smoke test: send a "hello" message through the launcher, passing the
# caller origin as its first argument as Chrome does.
"$VENV/bin/python" - "$LAUNCHER" "chrome-extension://${EXT_IDS[0]}/" <<'PY'
import json, struct, subprocess, sys
msg = json.dumps({"id": 1, "op": "hello"}).encode()
out = subprocess.run(sys.argv[1:], input=struct.pack("@I", len(msg)) + msg,
                     capture_output=True, timeout=30).stdout
(n,) = struct.unpack("@I", out[:4])
reply = json.loads(out[4:4 + n])
assert reply["ok"], reply
print("Helper OK: ldap3 %s on Python %s" % (reply["result"]["ldap3"], reply["result"]["python"]))
PY

echo "Allowed extension IDs: ${EXT_IDS[*]}"
echo
if [[ -f "$ROOT/extension/manifest.json" ]]; then
  echo "Next: load the extension in Chrome:"
  echo "  chrome://extensions → turn on Developer mode → Load unpacked → $ROOT/extension"
else
  echo "Next: unzip ldap-browser-<version>.zip from the same release and load it in Chrome:"
  echo "  chrome://extensions → turn on Developer mode → Load unpacked → the unzipped folder"
fi
