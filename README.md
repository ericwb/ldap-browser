# LDAP Browser

A browser extension for browsing Active Directory and other LDAP directories
(OpenLDAP, 389 DS, FreeIPA, and so on) in a browser tab. It works in
**Firefox** and in **Chrome** and other Chromium-based browsers (Chromium,
Microsoft Edge, Brave, Vivaldi).

- **Tree view** of the directory. Children load as you expand, and large
  containers page in 500 at a time ("Load more…").
- **Entry view** lists every attribute. DN-valued attributes (`member`,
  `memberOf`, `manager`, …) are links. Binary values have hex and base64 views,
  and `jpegPhoto`/`thumbnailPhoto` are shown as images.
- **Active Directory decoding**: `objectSid`, `objectGUID`, FILETIME timestamps
  (`pwdLastSet`, `lastLogonTimestamp`, `accountExpires`, …), password-policy
  intervals, `userAccountControl`/`groupType` flags and `sAMAccountType`.
- **Search** with any LDAP filter, scope, attribute list and limit. It has
  presets for common AD queries (disabled or locked accounts, SPNs, delegation,
  nested group membership, …) and exports to CSV or LDIF.
- **Server tab** shows the Root DSE (vendor, functional levels, SASL
  mechanisms, naming contexts) and the server's TLS certificate. The **Schema
  tab** lets you browse object classes and attribute types.
- **Untrusted certificates** are shown to you, like a browser does, and you can
  choose to trust them (see [Certificates](#certificates)).
- Connections can be **saved** in the extension's storage. Passwords are never
  stored.
- The extension is **read-only** and never modifies the directory.

This repository was formed from `ldap-browser-firefox` and `ldap-browser-chrome`,
whose histories it contains.

## How it works

Browser extensions can't open raw TCP connections, so they can't speak LDAP on
ports 389/636 themselves. The extension uses native messaging
([Firefox](https://developer.mozilla.org/docs/Mozilla/Add-ons/WebExtensions/Native_messaging),
[Chrome](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging))
to talk to a small local Python helper (`host/ldap_browser_host.py`, built on
[ldap3](https://github.com/cannatag/ldap3)), which makes the LDAP connection:

```
browser.html ──JSON over stdio──▶ ldap_browser_host.py ──LDAP/LDAPS──▶ directory server
```

Each LDAP Browser tab starts its own helper process, so each tab has its own
connection. The helper is registered only for LDAP Browser's own extension
IDs, and the browser refuses to start it for any other extension.

## Install

1. **Add the extension.**
   - **Firefox:** install LDAP Browser from
     [addons.mozilla.org](https://addons.mozilla.org/firefox/addon/ldap-browser@ericwb.github.io/).
     (Until the listing is live, open `ldap-browser-firefox-<ver>-signed.xpi`
     from the [latest release](https://github.com/ericwb/ldap-browser/releases/latest)
     in Firefox.)
   - **Chrome** (or Edge, Brave, …): unzip `ldap-browser-chrome-<ver>.zip` from
     the [latest release](https://github.com/ericwb/ldap-browser/releases/latest)
     somewhere permanent, open `chrome://extensions`, turn on **Developer mode**,
     click **Load unpacked**, and select the unzipped folder.

2. **Install the helper with one command.** LDAP Browser opens after you add
   it and shows this command for your system, with a **Copy** button. Paste it
   into Terminal (macOS/Linux) or PowerShell (Windows); the page notices by
   itself when the helper is ready.

   ```sh
   curl -fsSL https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.sh | sh
   ```
   ```powershell
   irm https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.ps1 | iex
   ```

   The command downloads the helper from the release that matches your
   extension, checks its SHA-256, installs it into your user folder
   (`~/Library/Application Support/LDAP Browser`, `~/.local/share/ldap-browser`
   or `%LOCALAPPDATA%\LDAP Browser`) and registers it with Firefox, Chrome
   and other Chromium-based browsers. No admin rights are needed. It uses
   your Python 3.11 or newer if you have one (and your pip settings, such as
   a company package mirror); otherwise it installs a private Python for the
   helper with a pinned, checksum-verified [uv](https://github.com/astral-sh/uv),
   without touching the rest of the system.

   When you update the extension, LDAP Browser shows the same command again
   if the helper needs updating too.

To uninstall the helper:

```sh
curl -fsSL https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.sh | sh -s -- --uninstall
```
```powershell
$env:LDAP_BROWSER_UNINSTALL = "1"; irm https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.ps1 | iex
```

### By hand

Each release also has the helper bundles the command installs:
`ldap-browser-helper-<ver>.tar.gz` (macOS/Linux) and `.zip` (Windows). Unpack
one somewhere permanent and run its `install.sh` (or
`powershell -ExecutionPolicy Bypass -File install.ps1`). This needs Python 3.11
or newer. You don't need the `-webstore.zip` (for the Chrome Web Store) or the
`.sha256` files (checksums).

### From source

```sh
./install.sh          # the helper (install.ps1 on Windows)
scripts/build.sh      # assembles build/chrome and build/firefox
```

Then load `build/chrome` with **Load unpacked**, or `build/firefox/manifest.json`
from `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on…**.
Re-run `scripts/build.sh` after changing the code, then reload the extension.
Source builds say version 0.0.0, which marks a development build.

### Extension IDs

The helper only answers these extensions:

- **Firefox:** `ldap-browser@ericwb.github.io`
- **Chrome:** `nafnjcbgakncgbjkadbdonfdpkhcjddf`, fixed by the public `key` in
  the Chrome manifest, so unpacked installs always get it.

If you install the Chrome extension under another ID (for example from the
Chrome Web Store, which assigns its own), re-run the installer with that ID:

```sh
./install.sh --extension-id <id>                                       # macOS / Linux
powershell -ExecutionPolicy Bypass -File install.ps1 -ExtensionId <id> # Windows
```

If the helper is registered for the wrong ID, the connect page says so and
shows the command to run.

## Use

- Click the toolbar button to open a new LDAP Browser tab, or
- type `ldap`, then a space (or Tab in Chrome), in the address bar, then a
  server, for example `dc01.corp.example` or
  `ldaps://dc01.corp.example:636/DC=corp,DC=example`. The server, port,
  security and base DN are filled in from the URL.

### Opening servers from links (Firefox)

The Firefox add-on registers the `ext+ldap` and `ext+ldaps` URL schemes. Typing
`ext+ldaps://dc01.corp.example:636/DC=corp,DC=example` in the address bar, or
clicking a link like it, opens LDAP Browser with that server, port and base DN
filled in. The first time, Firefox asks which application should handle the
link; choose **LDAP Browser** and tick "Always use".

Plain `ldap://` and `ldaps://` links can't be claimed by an extension in either
browser, and Chrome extensions can't register URL schemes at all. In Chrome,
paste the URL after the `ldap` keyword instead.

### Connecting to Active Directory

| Setting        | Typical value |
|----------------|---------------|
| Server         | a domain controller, e.g. `dc01.corp.example` (port 3268/3269 for the Global Catalog) |
| Security       | **LDAPS** (636) or **StartTLS** (389). Use your corporate root CA file if Python doesn't trust it |
| Authentication | **Simple bind** as `user@corp.example`, or **NTLM** as `CORP\user` |

AD often refuses simple binds over unencrypted connections ("strongerAuthRequired"),
so use LDAPS/StartTLS, or NTLM, which signs the session.

### Certificates

With **Verify the server certificate** turned on, the helper uses Python's
default trust store plus any CA file you give it.

If the server's certificate fails verification (self-signed, issued by an
unknown CA, expired, or for a different name), LDAP Browser shows the
certificate, the way a browser does: who it was issued to and by, the names
it's valid for, its validity dates, and its SHA-256 and SHA-1 fingerprints.
You can then:

- **Cancel**. Nothing is sent to the server.
- **Save certificate…** as a `.pem` file. If it's your organization's CA (or a
  self-signed server certificate), give that file under **CA certificate
  file** and the server verifies normally from then on.
- **Trust and continue**, after checking the fingerprint with the server's
  administrator. Tick **Always trust this certificate for host:port** to keep
  the exception; otherwise it lasts until the tab is closed.

An exception trusts that one certificate, not the server: the helper connects,
checks that the server presents exactly the certificate you accepted (by its
SHA-256 fingerprint), and only then sends your credentials. If the certificate
changes, LDAP Browser asks again and points out that it differs from the one
you trusted before. The status bar and the **Server** tab show when a
connection relies on an exception, and the connect form shows a saved
exception for the server you've entered, with a **Forget** link.

Turning verification off entirely still encrypts the connection, but accepts
any certificate without asking. Only do that on networks you trust.

## Development

```sh
python3 -m venv .venv-dev && .venv-dev/bin/pip install -r host/requirements.txt pytest playwright flake8
.venv-dev/bin/playwright install chromium firefox   # only for the UI and end-to-end tests
.venv-dev/bin/pytest                                # host unit + integration + UI + Chrome E2E tests
node --test tests/*.test.mjs                        # DN / LDIF / CSV helpers
scripts/build.sh && npx web-ext lint --source-dir build/firefox   # lint the Firefox add-on
```

The integration tests start a throwaway `slapd` (bundled on macOS at
`/usr/libexec/slapd`; `apt install slapd` on Linux) seeded with 1,200 entries
to exercise paging. Apple's slapd can't load PEM certificates, so LDAPS is
tested through a small Python TLS proxy, and the StartTLS tests are skipped
there.

There are two browser test suites:

- `tests/test_ui.py` serves `extension/` over HTTP with a WebExtension API shim
  that relays native messages to the real helper, then drives the page in both
  Playwright Chromium (shim as `chrome`) and Firefox (shim as `browser`). It
  covers the UI in detail.
- `tests/test_chrome_e2e.py` builds the Chrome extension, loads it into a real
  Chromium with a throwaway profile, registers the helper in that profile's
  `NativeMessagingHosts`, and connects to slapd through Chrome's own native
  messaging. It checks the manifest, the fixed extension ID, the service
  worker, `chrome.storage`, and the `allowed_origins` check. It runs on macOS
  and Linux. Set `E2E_HEADED=1` to watch it. (Playwright can't load extensions
  into Firefox, so the Firefox build is checked with `web-ext lint` instead.)

Set `UI_SHOTS=/some/dir` to save screenshots, and `UI_SCHEME=dark` to test
dark mode.

### Browser differences

Almost all of the code in `extension/` is shared. It reaches the WebExtension
API through `extension/api.js` (`browser` in Firefox, `chrome` in Chrome; both
return promises in Manifest V3). What differs lives in `platforms/<browser>/`
or is handled in place:

| | Firefox | Chrome |
|---|---|---|
| Background | event page (`background.scripts`) | service worker (`background.service_worker`) |
| Extension ID | `browser_specific_settings.gecko.id` | derived from the manifest `key` |
| Helper manifest | `allowed_extensions: [id]` | `allowed_origins: ["chrome-extension://id/"]` |
| Helper registration | `~/Library/Application Support/Mozilla/NativeMessagingHosts`, `~/.mozilla/native-messaging-hosts`, `HKCU\Software\Mozilla\…` | one directory (or registry key) per Chromium browser |
| Why a native port closed | `port.error` | `runtime.lastError` |
| URL schemes | `ext+ldap://`, `ext+ldaps://` via `protocol_handlers` | not available to extensions |
| Distribution | `.xpi`, signed on AMO | unpacked zip, or Chrome Web Store |

### CI and releases

- **CI** (`.github/workflows/ci.yml`) runs on pushes to `main`, pull requests,
  and manual dispatch:
  - flake8, the JS unit tests, both manifests, and `web-ext lint` on the
    Firefox build.
  - pytest on Python 3.11–3.15 on Ubuntu, macOS and Windows, plus one run with
    the oldest supported dependency versions. The slapd integration tests run
    on Ubuntu (including StartTLS) and macOS, and are skipped on Windows.
  - The Playwright UI tests in Chromium and Firefox and the real-Chromium
    end-to-end tests, with screenshots kept as an artifact.
  - The installers on all three OSes (on Windows, under Windows PowerShell 5.1),
    and the one-command installers (`curl | sh`, `irm | iex`) against a
    release built from the commit, with both an existing and a private Python.
- **Releases** (`.github/workflows/release.yml`): publish a GitHub release with
  a tag such as `v1.2.0`. The workflow stamps that version into both
  extensions and the helper, runs the tests, builds everything with
  `scripts/package.sh`, writes SHA-256 files, attests build provenance, and
  uploads it all to the release. Run it by hand with a tag to rebuild that
  release, or with no tag for a dry run.
- **addons.mozilla.org:** with the repository variable `AMO_CHANNEL=listed`,
  each release is submitted to the public listing (see
  [`docs/amo/README.md`](docs/amo/README.md) for the one-time setup, the
  listing text and the screenshots). Without it, the add-on is signed as
  unlisted, as below.
- **Signed Firefox add-on (optional):** add the repository secrets
  `AMO_JWT_ISSUER` and `AMO_JWT_SECRET` (an API key from
  [addons.mozilla.org](https://addons.mozilla.org/developers/addon/api/key/)).
  Releases then also get `ldap-browser-firefox-<ver>-signed.xpi`, signed as an
  unlisted add-on, which release Firefox can install permanently. AMO signs
  each version only once.
- **Dependency review** checks the dependencies added or changed in each pull
  request and blocks strong-copyleft licenses (GPL, AGPL, SSPL).

A release contains:

| File | What it is |
|---|---|
| `ldap-browser-firefox-<ver>.xpi` | the Firefox add-on (unsigned) |
| `ldap-browser-firefox-<ver>-signed.xpi` | the same, signed by Mozilla (when the AMO secrets are set) |
| `ldap-browser-chrome-<ver>.zip` | the Chrome extension in an `ldap-browser-chrome-<ver>/` folder: unzip, then **Load unpacked**. Keeps the manifest `key`, so its ID matches the helper installer. |
| `ldap-browser-chrome-<ver>-webstore.zip` | the same without `key`, ready to upload to the Chrome Web Store dashboard |
| `ldap-browser-helper-<ver>.tar.gz` / `.zip` | the helper and its installers, for both browsers |
| `get-helper.sh` / `get-helper.ps1` | the one-command helper install for this release (what the extension shows) |

Chrome only installs `.crx` packages from the Chrome Web Store (or through
enterprise policy), so releases don't include one. If you publish to the store,
add the store's ID to the helper with `--extension-id`.

`scripts/package.sh [version]` builds the same artifacts locally into `dist/`.

### Versioning

The release tag is the only place a version is set. To release, create a GitHub
release with a tag like `v1.2.0` (`gh release create v1.2.0 --generate-notes`).
The release workflow stamps that version into both manifests and into the
helper (`__version__`), and names the artifacts after it.

- Tags must be `vMAJOR.MINOR.PATCH` (or the same without the `v`). Extension
  versions are up to four integers of 0–65535 and don't accept pre-release
  suffixes such as `-rc1`.
- In the source tree, the manifests and the helper always say `0.0.0`, which
  marks a development build. Don't edit them by hand.
- The Server tab shows the extension's and the helper's versions. If a released
  extension finds a helper from a different release, the connect page tells you
  to install the matching helper bundle. Development builds are exempt.

### Layout

```
extension/              shared by both browsers
  api.js                the WebExtension namespace (browser / chrome)
  browser.html/.css/.js the browser UI
  native.js             promise client for the native port (reassembles >1 MB replies)
  ldap-util.js          DN parsing, ldap:// URLs, LDIF and CSV export
  icons/                PNG icons (rendered from assets/icon.svg)
platforms/
  chrome/               manifest.json (service worker, key) + background.js
  firefox/              manifest.json (gecko ID, ext+ldap handlers) + background.js
assets/icon.svg         icon source
docs/amo/               addons.mozilla.org listing text, metadata and screenshots
PRIVACY.md              privacy policy
host/
  ldap_browser_host.py  the native helper (ldap3)
  requirements.txt
install.sh / install.ps1  register the helper (run from a source checkout or a bundle)
scripts/get-helper.sh / .ps1  one-command install: fetch a release's helper bundle, then install it
scripts/build.sh        assemble build/chrome and build/firefox
scripts/package.sh      release artifacts
.github/workflows/      CI, release, dependency review
tests/
```

To re-render the icons after editing `assets/icon.svg`:

```sh
for s in 16 32 48 128; do rsvg-convert -w $s -h $s assets/icon.svg -o extension/icons/icon-$s.png; done
```

### Helper protocol

The extension sends requests as `{"id": n, "op": "...", ...}` and gets back
`{"id": n, "ok": true, "result": ...}` or `{"id": n, "ok": false, "error": "..."}`.
Some errors add a `code` and more fields: a certificate that fails verification
returns `"code": "untrusted_cert"` with `endpoint`, `reason` and `certificate`
(`subject`, `issuer`, `altNames`, `notBefore`, `notAfter`, `serial`, `sha256`,
`sha1`, `pem`, …), which the helper reads from the server without binding.
Replies over ~768 KB are split into `{"id", "chunk", "of", "data"}` frames,
because both browsers limit messages from a native host to 1 MB.

| op           | params |
|--------------|--------|
| `hello`      | none |
| `connect`    | `host, port, security (none/ldaps/starttls), verifyCert, caFile, trustCert (SHA-256 fingerprint of an accepted certificate), auth (simple/ntlm/anonymous), user, password, timeout`. The result's `certificate` describes the server's TLS certificate, with `trust`: `verified`, `exception` or `unverified`. |
| `children`   | `dn, pageSize, cookie` |
| `entry`      | `dn` |
| `search`     | `base, filter, scope (base/one/sub), attributes[], limit` |
| `rootdse`, `schema`, `disconnect` | none |

## License

LDAP Browser is licensed under the [Apache License 2.0](LICENSE) (`Apache-2.0`).

The helper's dependencies are [ldap3](https://github.com/cannatag/ldap3) (LGPL-3.0),
[pyasn1](https://github.com/pyasn1/pyasn1) (BSD-2-Clause) and
[pycryptodome](https://github.com/Legrandin/pycryptodome) (BSD-2-Clause, Unlicense and MIT).
They are not bundled in this repository or its releases; the installer fetches
them from PyPI into the helper's virtualenv.
