"""End-to-end UI test: the real extension page, the real native host, and a
real slapd, driven with Playwright's Chromium and Firefox.

The page is served over HTTP with a tiny WebExtension API shim (exposed as
`chrome` in Chromium and `browser` in Firefox, like the real browsers) whose
connectNative() relays messages to a host subprocess through /native, so
everything except the browsers' own native-messaging plumbing is exercised.

Run with:  pytest tests/test_ui.py   (needs `pip install playwright` and
`playwright install chromium firefox`). Set UI_SHOTS=dir to keep screenshots.
"""

import json
import os
import struct
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
HOST = ROOT / "host" / "ldap_browser_host.py"
# UI_VIEWPORT=1280x800 makes screenshots at the size addons.mozilla.org recommends.
_w, _h = os.environ.get("UI_VIEWPORT", "1360x860").split("x")
VIEWPORT = {"width": int(_w), "height": int(_h)}

SHIM = """
(() => {
  const data = {};
  const firefox = window.__engine === "firefox";
  const api = {
    runtime: {
      id: "nafnjcbgakncgbjkadbdonfdpkhcjddf",
      lastError: undefined,
      getURL: (p) => new URL(p, location.href).href,
      getManifest: () => ({ version: window.__addonVersion || "0.0.0" }),
      getPlatformInfo: async () => ({ os: window.__os || "mac", arch: "x86-64" }),
      connectNative() {
        const onMsg = [], onDisc = [];
        return {
          onMessage: { addListener: (f) => onMsg.push(f) },
          onDisconnect: { addListener: (f) => onDisc.push(f) },
          postMessage(msg) {
            // Tests can make the browser refuse to start the helper. Firefox
            // reports why on port.error; Chrome sets runtime.lastError only
            // while onDisconnect listeners run.
            if (window.__nativeError) {
              setTimeout(() => {
                const error = { message: window.__nativeError };
                if (firefox) this.error = error;
                else api.runtime.lastError = error;
                onDisc.forEach((f) => f(this));
                api.runtime.lastError = undefined;
              });
              return;
            }
            fetch("/native", { method: "POST", body: JSON.stringify(msg) })
              .then((r) => r.json())
              .then((frames) => frames.forEach((fr) => {
                // Tests can pretend the helper comes from another release.
                if (window.__helperVersion && fr.result && fr.result.protocol) {
                  fr.result.version = window.__helperVersion;
                }
                onMsg.forEach((f) => f(fr));
              }))
              // A reload cancels requests from the previous page load.
              .catch(() => {});
          },
          disconnect() {},
        };
      },
    },
    storage: { local: {
      async get(k) { return { [k]: data[k] }; },
      async set(o) { Object.assign(data, o); },
    } },
  };
  window.__ext = api;  // for tests
  if (firefox) {
    window.browser = api;
  } else {
    // Chromium defines window.chrome on ordinary pages too; replace it.
    Object.defineProperty(window, "chrome", { configurable: true, writable: true, value: api });
  }
})();
"""


class Bridge:
    """Relays framed messages to one native host subprocess."""

    def __init__(self):
        self.proc = subprocess.Popen(
            [sys.executable, str(HOST)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        self.lock = threading.Lock()

    def send(self, msg):
        data = json.dumps(msg).encode()
        with self.lock:
            self.proc.stdin.write(struct.pack("@I", len(data)) + data)
            self.proc.stdin.flush()
            frames = []
            while True:
                (n,) = struct.unpack("@I", self.proc.stdout.read(4))
                frame = json.loads(self.proc.stdout.read(n))
                frames.append(frame)
                if "chunk" not in frame or len(frames) == frame["of"]:
                    return frames

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def make_handler(bridge):
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            out = json.dumps(bridge.send(json.loads(body))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    return partial(Handler, directory=str(EXT))


@pytest.fixture(params=["chromium", "firefox"])
def page(slapd, request):
    bridge = Bridge()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(bridge))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with pw.sync_playwright() as p:
        engine = request.param
        browser = getattr(p, engine).launch()
        ctx = browser.new_context(
            viewport=VIEWPORT, color_scheme=os.environ.get("UI_SCHEME", "light")
        )
        ctx.add_init_script(f"window.__engine = {engine!r};" + SHIM)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(f"http://127.0.0.1:{server.server_address[1]}/browser.html")
        pg.errors = errors
        pg.engine = engine
        yield pg
        browser.close()
    server.shutdown()
    bridge.close()


def shot(page, name):
    d = os.environ.get("UI_SHOTS")
    if d:
        Path(d).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(d) / f"{page.engine}-{name}.png"))


def test_browse_entry_and_search(page, slapd):
    page.fill("input[name=host]", f"ldap://127.0.0.1:{slapd['port']}")
    page.select_option("select[name=security]", "none")
    page.fill("input[name=user]", slapd["admin"])
    page.fill("input[name=password]", slapd["password"])
    page.fill("input[name=profileName]", "Test slapd")
    page.click("#btn-save")
    assert page.locator("#profile-list li").count() == 1
    assert page.text_content("#profile-list .phost") == f"ldap://127.0.0.1:{slapd['port']}"
    assert page.locator("#plain-warning").is_visible()
    shot(page, "1-connect")

    page.click("#btn-connect")
    page.wait_for_selector("#view-browse:not([hidden])")
    assert "127.0.0.1" in page.text_content("#status-server")
    assert page.text_content("#status-vendor") == "OpenLDAP"

    # Root is auto-expanded and selected.
    page.wait_for_selector("#tree .row:has-text('People')")
    page.click("#tree .row:has-text('People')")
    page.wait_for_selector("#tree .row:has-text('alice')")
    page.click("#tree .row:has-text('alice')")
    page.wait_for_selector("#entry-rdn:has-text('uid=alice')")
    page.wait_for_selector("#attr-body td.name:has-text('mail')")
    assert "Álice in Wönderland" in page.text_content("#attr-body")
    assert "binary · 13 bytes" in page.text_content("#attr-body")  # jpegPhoto (not a real image)
    assert not page.locator("#attr-body tr[data-name=createtimestamp]").is_visible()
    page.check("#show-operational")
    assert page.locator("#attr-body tr[data-name=createtimestamp]").is_visible()
    shot(page, "2-entry")

    # Paging: Bulk has 1200 children -> "Load more…" after the first 500.
    page.click("#tree .row:has-text('Bulk')")
    page.wait_for_selector("#tree li.more")
    assert page.locator("#tree .row:has-text('user0')").count() == 500
    page.click("#tree li.more .row")
    page.wait_for_function(
        "document.querySelectorAll('#tree li.more').length === 1"
        " && document.querySelectorAll('#tree .row[title^=\"uid=user\"]').length === 1000"
    )
    page.click("#tree li.more .row")
    page.wait_for_function("document.querySelectorAll('#tree .row[title^=\"uid=user\"]').length === 1200")
    assert page.locator("#tree li.more").count() == 0

    # Group member values are DN links that navigate the tree.
    page.fill("#goto-dn", f"cn=Admins,ou=Groups,{slapd['base']}")
    page.press("#goto-dn", "Enter")
    page.wait_for_selector("#entry-rdn:has-text('cn=Admins')")
    page.click("#attr-body button.link:has-text('uid=bob')")
    page.wait_for_selector("#entry-rdn:has-text('uid=bob')")
    assert "selected" in page.get_attribute("#tree .row[title^='uid=bob']", "class")

    # Search tab.
    page.click(".tabs button[data-tab=search]")
    page.fill("#search-form input[name=filter]", "(sn=Bulk)")
    page.fill("#search-form input[name=attributes]", "uid, cn")
    page.fill("#search-form input[name=limit]", "50")
    page.click("#btn-search")
    page.wait_for_selector("#search-status:has-text('50 entries')")
    assert "limit reached" in page.text_content("#search-status")
    assert page.locator("#results tbody tr").count() == 50
    shot(page, "3-search")

    page.fill("#search-form input[name=filter]", "(cn=unbalanced")
    page.click("#btn-search")
    page.wait_for_selector("#search-error:not([hidden])")

    # Server and schema tabs.
    page.click(".tabs button[data-tab=server]")
    assert "namingContexts" in page.text_content("#rootdse-body")
    shot(page, "4-server")
    page.click(".tabs button[data-tab=schema]")
    page.wait_for_selector("#schema-list li")
    page.fill("#schema-filter", "inetOrgPerson")
    page.click("#schema-list li:text-is('inetOrgPerson')")
    assert "May contain" in page.text_content("#schema-detail")
    shot(page, "5-schema")

    page.click("#btn-disconnect")
    page.wait_for_selector("#view-connect:not([hidden])")
    assert page.errors == []


def test_bad_password_shows_error(page, slapd):
    page.fill("input[name=host]", "127.0.0.1")
    page.fill("input[name=port]", str(slapd["port"]))
    page.select_option("select[name=security]", "none")
    page.fill("input[name=user]", slapd["admin"])
    page.fill("input[name=password]", "nope")
    page.click("#btn-connect")
    page.wait_for_selector("#connect-error:not([hidden])")
    assert "Bind failed" in page.text_content("#connect-error")
    assert page.errors == []


def test_protocol_handler_url_prefills_form(page):
    """Firefox opens ext+ldaps://... links as browser.html#<encoded url>."""
    from urllib.parse import quote

    base = page.url.split("#")[0]
    page.goto(base + "#" + quote("ext+ldaps://dc01.corp.example:3269/DC=corp,DC=example", safe=""))
    page.wait_for_function("document.querySelector('input[name=host]').value === 'dc01.corp.example'")
    assert page.input_value("input[name=port]") == "3269"
    assert page.input_value("select[name=security]") == "ldaps"
    assert page.input_value("input[name=base]") == "DC=corp,DC=example"
    assert page.errors == []


def test_omnibox_url_prefills_form(page):
    """The `ldap` omnibox keyword opens browser.html#<encoded server or URL>."""
    from urllib.parse import quote

    base = page.url.split("#")[0]
    page.goto(base + "#" + quote("ldaps://dc01.corp.example:3269/DC=corp,DC=example", safe=""))
    page.wait_for_function("document.querySelector('input[name=host]').value === 'dc01.corp.example'")
    assert page.input_value("input[name=port]") == "3269"
    assert page.input_value("select[name=security]") == "ldaps"
    assert page.input_value("input[name=base]") == "DC=corp,DC=example"

    page.goto(base + "#" + quote("ldap://ldap.example.org", safe=""))
    page.wait_for_function("document.querySelector('input[name=host]').value === 'ldap.example.org'")
    assert page.input_value("select[name=security]") == "starttls"
    assert page.errors == []


def test_version_mismatch_warning(page):
    """A released extension paired with a helper from another release warns."""
    page.context.add_init_script("window.__addonVersion = '9.9.9'; window.__helperVersion = '1.0.0'")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    assert page.text_content("#setup-title") == "Update the LDAP helper"
    assert page.text_content("#setup-detail") == "LDAP Browser is version 9.9.9, but the helper is version 1.0.0."
    # The command installs the helper from the extension's own release.
    assert page.text_content("#setup-cmd") == (
        "curl -fsSL https://github.com/ericwb/ldap-browser/releases/download/v9.9.9/get-helper.sh | sh"
    )


def test_matching_release_versions_have_no_warning(page):
    page.context.add_init_script("window.__addonVersion = '1.0.0'; window.__helperVersion = '1.0.0'")
    page.reload()
    page.wait_for_timeout(500)
    assert page.locator("#setup").is_hidden()


def test_dev_build_has_no_version_warning(page):
    page.wait_for_function("window.__ext !== undefined")
    page.wait_for_timeout(500)
    assert page.locator("#setup").is_hidden()


@pytest.mark.parametrize(
    "error, detail",
    [
        ("Specified native messaging host not found.", "not found"),
        ("No such native application ldap_browser_host", "No such native application"),
        ("Access to the specified native messaging host is forbidden.",
         "--extension-id nafnjcbgakncgbjkadbdonfdpkhcjddf"),
    ],
)
def test_helper_missing_banner(page, error, detail):
    """A missing or wrongly registered helper shows the install banner."""
    page.context.add_init_script(f"window.__nativeError = {json.dumps(error)}")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    assert page.text_content("#setup-title") == "One more step: install the LDAP helper"
    assert detail in page.text_content("#setup-detail")
    assert page.errors == []


def test_setup_shows_the_command_for_the_os(page):
    page.context.add_init_script("window.__nativeError = 'Specified native messaging host not found.'")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    assert "Terminal" in page.text_content("#setup-open")
    assert page.text_content("#setup-cmd") == (
        "curl -fsSL https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.sh | sh"
    )
    shot(page, "setup-mac")

    page.context.add_init_script("window.__os = 'win'")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    assert "PowerShell" in page.text_content("#setup-open")
    assert page.text_content("#setup-cmd") == (
        "irm https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.ps1 | iex"
    )
    assert page.errors == []


def test_setup_copy_button(page):
    if page.engine == "chromium":
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.context.add_init_script("window.__nativeError = 'Specified native messaging host not found.'")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    page.click("#btn-copy-cmd")
    page.wait_for_function("document.querySelector('#btn-copy-cmd').textContent === 'Copied'")
    if page.engine == "chromium":
        assert page.evaluate("navigator.clipboard.readText()") == page.text_content("#setup-cmd")
    assert page.errors == []


def test_setup_goes_away_once_the_helper_is_installed(page):
    """The page keeps checking, so installing the helper is all the user does."""
    page.context.add_init_script("window.__nativeError = 'Specified native messaging host not found.'")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    page.evaluate("window.__nativeError = undefined")  # the user ran the command
    page.wait_for_selector("#setup", state="hidden", timeout=6000)
    page.wait_for_selector("#toast:not([hidden])")
    assert "ready" in page.text_content("#toast")
    assert page.errors == []


def _fill_ldaps(page, slapd):
    page.fill("input[name=host]", "localhost")
    page.fill("input[name=port]", str(slapd["tls_port"]))
    page.select_option("select[name=security]", "ldaps")
    page.fill("input[name=user]", slapd["admin"])
    page.fill("input[name=password]", slapd["password"])


def test_untrusted_certificate_dialog(page, slapd):
    endpoint = f"localhost:{slapd['tls_port']}"
    _fill_ldaps(page, slapd)

    # Cancel: not connected, nothing remembered.
    page.click("#btn-connect")
    page.wait_for_selector("#cert-dialog[open]")
    assert page.text_content("#cert-title") == f"The certificate of {endpoint} isn't trusted"
    assert page.text_content("#cert-reason") == "Self-signed certificate."
    body = page.text_content("#cert-body")
    assert "CN=localhost (self-signed)" in body and "DNS:localhost, IP:127.0.0.1" in body
    fp = page.text_content("#cert-body tr:has(th:text('SHA-256 fingerprint')) td")
    assert fp.count(":") == 31
    assert page.locator("#cert-changed").is_hidden()
    shot(page, "cert-1-dialog")
    page.click("#cert-cancel")
    page.wait_for_selector("#connect-error:not([hidden])")
    assert "isn't trusted" in page.text_content("#connect-error")
    assert page.locator("#view-browse").is_hidden()

    # Continue and remember: connected, flagged as an exception.
    page.fill("input[name=password]", slapd["password"])
    page.click("#btn-connect")
    page.wait_for_selector("#cert-dialog[open]")
    page.check("#cert-remember")
    page.click("#cert-continue")
    page.wait_for_selector("#view-browse:not([hidden])")
    assert "certificate exception" in page.text_content("#status-tls")
    page.click(".tabs button[data-tab=server]")
    assert page.text_content("#server-cert-trust") == "Trusted by you (exception)"
    assert fp in page.text_content("#server-cert-body")
    shot(page, "cert-2-server-tab")
    stored = page.evaluate("__ext.storage.local.get('certExceptions')")["certExceptions"]
    assert stored[endpoint]["sha256"] == fp

    # Next time the saved exception is used without asking, and can be forgotten.
    page.click("#btn-disconnect")
    page.wait_for_selector("#view-connect:not([hidden])")
    page.wait_for_selector("#cert-exception-note:not([hidden])")
    assert endpoint in page.text_content("#cert-exception-text")
    page.fill("input[name=password]", slapd["password"])
    page.click("#btn-connect")
    page.wait_for_selector("#view-browse:not([hidden])")
    assert page.locator("#cert-dialog").get_attribute("open") is None
    page.click("#btn-disconnect")
    page.wait_for_selector("#cert-exception-note:not([hidden])")
    page.click("#btn-forget-cert")
    page.wait_for_selector("#cert-exception-note", state="hidden")
    assert page.evaluate("__ext.storage.local.get('certExceptions')")["certExceptions"] == {}
    assert page.errors == []


def test_changed_certificate_is_called_out(page, slapd):
    endpoint = f"localhost:{slapd['tls_port']}"
    old = ":".join(["AB"] * 32)
    page.evaluate(
        "([k, fp]) => __ext.storage.local.set({certExceptions: {[k]: {sha256: fp, subject: 'CN=old'}}})",
        [endpoint, old],
    )
    _fill_ldaps(page, slapd)
    page.click("#btn-connect")
    page.wait_for_selector("#cert-dialog[open]")
    assert page.locator("#cert-changed").is_visible()
    assert "not the certificate you trusted" in page.text_content("#cert-changed")
    shot(page, "cert-3-changed")
    # Continue for this tab only: the stale saved exception is dropped.
    page.click("#cert-continue")
    page.wait_for_selector("#view-browse:not([hidden])")
    assert endpoint not in page.evaluate("__ext.storage.local.get('certExceptions')")["certExceptions"]
    assert page.errors == []


def test_verified_certificate_has_no_dialog(page, slapd):
    _fill_ldaps(page, slapd)
    page.fill("input[name=caFile]", slapd["ca"])
    page.click("#btn-connect")
    page.wait_for_selector("#view-browse:not([hidden])")
    assert page.text_content("#status-tls") == "🔒 TLS"
    page.click(".tabs button[data-tab=server]")
    assert page.text_content("#server-cert-trust") == "Verified"
    assert page.errors == []
