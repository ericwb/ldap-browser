# LDAP Browser for Chrome

A Chrome extension for browsing Active Directory and other LDAP directories
(OpenLDAP, 389 DS, FreeIPA, and so on) in a browser tab. It also works in other
Chromium-based browsers: Chromium, Microsoft Edge, Brave and Vivaldi.

This is the Chrome counterpart of
[LDAP Browser for Firefox](https://github.com/ericwb/ldap-browser-firefox). The
UI and the native helper are the same; the browser glue differs (see
[Differences from the Firefox add-on](#differences-from-the-firefox-add-on)).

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
  mechanisms, naming contexts). The **Schema tab** lets you browse object
  classes and attribute types.
- Connections can be **saved** in the extension's storage. Passwords are never
  stored.
- The extension is **read-only** and never modifies the directory.

## How it works

Chrome extensions can't open raw TCP connections, so they can't speak LDAP on
ports 389/636 themselves. The extension uses
[native messaging](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging)
to talk to a small local Python helper (`host/ldap_browser_host.py`, built on
[ldap3](https://github.com/cannatag/ldap3)), which makes the LDAP connection:

```
browser.html ──JSON over stdio──▶ ldap_browser_host.py ──LDAP/LDAPS──▶ directory server
```

Each LDAP Browser tab starts its own helper process, so each tab has its own
connection. The helper's manifest lists the extension IDs allowed to start it
(`allowed_origins`), and Chrome refuses every other extension.

## Install

Requires Chrome 120+ (or a Chromium-based browser of the same vintage) and a
supported Python release: 3.11 or newer. 3.10 and older are
[end-of-life](https://devguide.python.org/versions/), and the installer won't
use them.

1. Install the helper. This creates `host/.venv`, installs ldap3 into it, and
   registers the helper with every Chromium-based browser it finds (Chrome,
   Chrome Beta/Canary, Chromium, Edge, Brave, Vivaldi). No admin rights are
   needed.

   ```sh
   ./install.sh                 # macOS / Linux
   ```
   ```powershell
   powershell -ExecutionPolicy Bypass -File install.ps1   # Windows
   ```

2. Load the extension. Open `chrome://extensions` (`edge://extensions`,
   `brave://extensions`, …), turn on **Developer mode**, click **Load
   unpacked**, and select the `extension/` folder (or the unzipped
   `ldap-browser-<version>` folder from a release). Unpacked extensions stay
   installed across restarts.

The manifest carries a public `key`, so the unpacked extension always gets the
ID `nafnjcbgakncgbjkadbdonfdpkhcjddf`, which is the ID the installer allows. If
you install the extension under a different ID (for example from the Chrome Web
Store, which assigns its own), re-run the installer with that ID:

```sh
./install.sh --extension-id <id>                                       # macOS / Linux
powershell -ExecutionPolicy Bypass -File install.ps1 -ExtensionId <id> # Windows
```

If the helper is registered for the wrong ID, the connect page says so and
shows the command to run.

To uninstall the helper, run `./install.sh --uninstall` (or `install.ps1 -Uninstall`).

## Use

- Click the toolbar button to open a new LDAP Browser tab, or
- type `ldap`, then Tab or Space, in the address bar, then a server, for
  example `dc01.corp.example` or
  `ldaps://dc01.corp.example:636/DC=corp,DC=example`. The server, port,
  security and base DN are filled in from the URL.

### `ldap://` links

Chrome extensions can't register URL schemes, so clicking an `ldap://` link in
a web page won't open LDAP Browser (Chrome hands such links to the operating
system). Paste the URL after the `ldap` keyword instead.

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

## Differences from the Firefox add-on

| | Firefox | Chrome |
|---|---|---|
| Background | event page (`background.scripts`) | service worker (`background.service_worker`) |
| API namespace | `browser.*` | `chrome.*` |
| Icons | SVG | PNG (16/32/48/128) |
| Extension ID | `browser_specific_settings.gecko.id` | derived from the manifest `key` |
| Helper manifest | `allowed_extensions: [id]` | `allowed_origins: ["chrome-extension://id/"]` |
| Helper registration | `~/Library/Application Support/Mozilla/NativeMessagingHosts`, `~/.mozilla/native-messaging-hosts`, `HKCU\Software\Mozilla\…` | one directory (or registry key) per Chromium browser |
| Disconnect reason | `port.error` | `chrome.runtime.lastError` |
| URL schemes | `ext+ldap://`, `ext+ldaps://` via `protocol_handlers` | not available to extensions |
| Distribution | `.xpi`, signed on AMO | unpacked zip, or Chrome Web Store |

## Development

```sh
python3 -m venv .venv-dev && .venv-dev/bin/pip install -r host/requirements.txt pytest playwright flake8
.venv-dev/bin/playwright install chromium    # only for the UI and end-to-end tests
.venv-dev/bin/pytest                         # host unit + integration + UI + Chrome E2E tests
node --test tests/*.test.mjs                 # DN / LDIF / CSV helpers
```

The integration tests start a throwaway `slapd` (bundled on macOS at
`/usr/libexec/slapd`; `apt install slapd` on Linux) seeded with 1,200 entries
to exercise paging. Apple's slapd can't load PEM certificates, so LDAPS is
tested through a small Python TLS proxy, and the StartTLS test is skipped
there.

There are two browser test suites:

- `tests/test_ui.py` serves `extension/` over HTTP with a `chrome.*` shim that
  relays native messages to the real helper, then drives the page with
  Playwright's Chromium. It covers the UI in detail.
- `tests/test_chrome_e2e.py` loads the unpacked extension into a real
  Chromium with a throwaway profile, registers the helper in that profile's
  `NativeMessagingHosts`, and connects to slapd through Chrome's own native
  messaging. It checks the manifest, the fixed extension ID, the service
  worker, `chrome.storage`, and the `allowed_origins` check. It runs on macOS
  and Linux. Set `E2E_HEADED=1` to watch it.

Set `UI_SHOTS=/some/dir` to save screenshots, and `UI_SCHEME=dark` to test
dark mode.

### CI and releases

- **CI** (`.github/workflows/ci.yml`) runs on pushes to `main`, pull requests,
  and manual dispatch:
  - flake8, a manifest check, and the JS unit tests.
  - pytest on Python 3.11–3.15 on Ubuntu, macOS and Windows. The slapd
    integration tests run on Ubuntu (including StartTLS) and macOS, and are
    skipped on Windows.
  - The Playwright UI tests and the real-Chromium end-to-end tests, with
    screenshots kept as an artifact.
  - The installers on all three OSes.
- **Releases** (`.github/workflows/release.yml`): publish a GitHub release with
  a tag such as `v1.2.0`. The workflow stamps that version into the extension,
  runs the tests, builds the extension zips and the helper bundles
  (`.tar.gz`/`.zip`) with `scripts/package.sh`, writes SHA-256 files, attests
  build provenance, and uploads everything to the release. Run it by hand with
  a tag to rebuild that release, or with no tag for a dry run.

A release contains:

| File | What it is |
|---|---|
| `ldap-browser-<ver>.zip` | the extension in an `ldap-browser-<ver>/` folder: unzip, then **Load unpacked**. Keeps the manifest `key`, so its ID matches the helper installer. |
| `ldap-browser-<ver>-webstore.zip` | the same without `key`, ready to upload to the Chrome Web Store dashboard |
| `ldap-browser-helper-<ver>.tar.gz` / `.zip` | the helper and its installers |

Chrome only installs `.crx` packages from the Chrome Web Store (or through
enterprise policy), so releases don't include one. If you publish to the store,
add the store's ID to the helper with `--extension-id`.

`scripts/package.sh [version]` builds the same artifacts locally into `dist/`.

### Versioning

The release tag is the only place a version is set. To release, create a GitHub
release with a tag like `v1.2.0` (`gh release create v1.2.0 --generate-notes`).
The release workflow stamps that version into the extension's manifest and into
the helper (`__version__`), and names the artifacts after it.

- Tags must be `vMAJOR.MINOR.PATCH` (or the same without the `v`). Chrome
  versions are up to four integers of 0–65535 and don't accept pre-release
  suffixes such as `-rc1`.
- In the source tree, both the manifest and the helper always say `0.0.0`,
  which marks a development build. Don't edit them by hand.
- The Server tab shows the extension's and the helper's versions. If a released
  extension finds a helper from a different release, the connect page tells you
  to install the matching helper bundle. Development builds are exempt.

### Layout

```
extension/
  manifest.json     MV3 manifest (nativeMessaging, storage, omnibox "ldap", key)
  background.js     service worker: toolbar button + address-bar keyword
  browser.html/.css/.js  the browser UI
  native.js         promise client for the native port (reassembles >1 MB replies)
  ldap-util.js      DN parsing, ldap:// URLs, LDIF and CSV export
  icons/            PNG icons (rendered from assets/icon.svg)
assets/icon.svg     icon source
host/
  ldap_browser_host.py   the native helper (ldap3)
  requirements.txt
install.sh / install.ps1
scripts/package.sh  release artifacts
.github/workflows/  CI, release, dependency review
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
because Chrome limits messages from a native host to 1 MB.

| op           | params |
|--------------|--------|
| `hello`      | none |
| `connect`    | `host, port, security (none/ldaps/starttls), verifyCert, caFile, trustCert (SHA-256 fingerprint of an accepted certificate), auth (simple/ntlm/anonymous), user, password, timeout`. The result's `certificate` describes the server's TLS certificate, with `trust`: `verified`, `exception` or `unverified`. |
| `children`   | `dn, pageSize, cookie` |
| `entry`      | `dn` |
| `search`     | `base, filter, scope (base/one/sub), attributes[], limit` |
| `rootdse`, `schema`, `disconnect` | none |

## License

LDAP Browser for Chrome is licensed under the
[Apache License 2.0](LICENSE) (`Apache-2.0`).

The helper's dependencies are [ldap3](https://github.com/cannatag/ldap3) (LGPL-3.0),
[pyasn1](https://github.com/pyasn1/pyasn1) (BSD-2-Clause) and
[pycryptodome](https://github.com/Legrandin/pycryptodome) (BSD-2-Clause, Unlicense and MIT).
They are not bundled in this repository or its releases; the installer fetches
them from PyPI into the helper's virtualenv.
