"""End-to-end test through Chrome's real native messaging.

Unlike test_ui.py (which shims chrome.*), this loads the unpacked extension
into Playwright's Chromium, registers the helper in that throwaway profile's
NativeMessagingHosts directory, and lets Chromium itself start the helper and
talk to slapd. It checks the parts only a real Chromium exercises: the
manifest, the fixed extension ID from "key", the service worker, and the
allowed_origins check on the helper manifest.

Needs `playwright install chromium`. Chromium only reads per-profile
NativeMessagingHosts on macOS and Linux, so it is skipped on Windows.
"""

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "host" / "ldap_browser_host.py"
EXT_ID = "nafnjcbgakncgbjkadbdonfdpkhcjddf"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="per-profile native hosts are macOS/Linux only")


def _register_helper(profile, ext_id):
    profile.mkdir(parents=True, exist_ok=True)
    launcher = profile / "ldap_browser_host"
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{HOST}" "$@"\n')
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    hosts = profile / "NativeMessagingHosts"
    hosts.mkdir(parents=True, exist_ok=True)
    (hosts / "ldap_browser_host.json").write_text(json.dumps({
        "name": "ldap_browser_host",
        "description": "LDAP Browser native helper (test)",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{ext_id}/"],
    }))


@pytest.fixture(scope="module")
def chrome_build(tmp_path_factory):
    """build/chrome, assembled by scripts/build.sh into a temporary directory."""
    out = tmp_path_factory.mktemp("build")
    subprocess.run(["bash", str(ROOT / "scripts" / "build.sh")], check=True, capture_output=True,
                   env=dict(os.environ, BUILD_DIR=str(out)))
    return out / "chrome"


def _launch(p, profile, ext):
    try:
        # channel="chromium" runs the full browser in new headless mode, which
        # (unlike the headless shell) can load extensions.
        return p.chromium.launch_persistent_context(
            str(profile),
            channel="chromium",
            headless=os.environ.get("E2E_HEADED") != "1",
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
    except Exception as exc:  # browser not installed
        pytest.skip(f"Chromium unavailable: {exc}")


def _extension_id(ctx):
    workers = ctx.service_workers or [ctx.wait_for_event("serviceworker", timeout=15000)]
    return workers[0].url.split("/")[2]


def test_extension_talks_to_helper(tmp_path, slapd, chrome_build):
    profile = tmp_path / "profile"
    _register_helper(profile, EXT_ID)
    with pw.sync_playwright() as p:
        ctx = _launch(p, profile, chrome_build)
        try:
            assert _extension_id(ctx) == EXT_ID, "the manifest key should pin the extension ID"
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"chrome-extension://{EXT_ID}/browser.html")

            page.fill("input[name=host]", f"ldap://127.0.0.1:{slapd['port']}")
            page.select_option("select[name=security]", "none")
            page.fill("input[name=user]", slapd["admin"])
            page.fill("input[name=password]", slapd["password"])
            page.fill("input[name=profileName]", "Test slapd")
            page.click("#btn-save")
            page.click("#btn-connect")
            page.wait_for_selector("#view-browse:not([hidden])")
            assert page.text_content("#status-vendor") == "OpenLDAP"
            page.wait_for_selector("#tree .row:has-text('People')")
            assert page.locator("#setup").is_hidden()

            # The saved profile went through the real chrome.storage.local,
            # without the password.
            stored = page.evaluate("chrome.storage.local.get('profiles')")["profiles"]
            assert [x["name"] for x in stored] == ["Test slapd"]
            assert slapd["password"] not in json.dumps(stored)
            assert errors == []
        finally:
            ctx.close()


def test_helper_for_other_extension_is_forbidden(tmp_path, chrome_build):
    """A helper registered for a different ID shows the reinstall hint."""
    profile = tmp_path / "profile"
    _register_helper(profile, "a" * 32)
    with pw.sync_playwright() as p:
        ctx = _launch(p, profile, chrome_build)
        try:
            _extension_id(ctx)
            page = ctx.new_page()
            page.goto(f"chrome-extension://{EXT_ID}/browser.html")
            page.wait_for_selector("#setup:not([hidden])")
            assert f"--extension-id {EXT_ID}" in page.text_content("#setup-detail")
        finally:
            ctx.close()


def test_untrusted_certificate_dialog_through_chrome(tmp_path, slapd, chrome_build):
    """The certificate details survive Chrome's native messaging, and
    "Trust and continue" connects through the pinned exception."""
    profile = tmp_path / "profile"
    _register_helper(profile, EXT_ID)
    with pw.sync_playwright() as p:
        ctx = _launch(p, profile, chrome_build)
        try:
            _extension_id(ctx)
            page = ctx.new_page()
            page.goto(f"chrome-extension://{EXT_ID}/browser.html")
            page.fill("input[name=host]", "localhost")
            page.fill("input[name=port]", str(slapd["tls_port"]))
            page.select_option("select[name=security]", "ldaps")
            page.fill("input[name=user]", slapd["admin"])
            page.fill("input[name=password]", slapd["password"])
            page.click("#btn-connect")
            page.wait_for_selector("#cert-dialog[open]")
            assert page.text_content("#cert-reason") == "Self-signed certificate."
            page.click("#cert-continue")
            page.wait_for_selector("#view-browse:not([hidden])")
            assert "certificate exception" in page.text_content("#status-tls")
        finally:
            ctx.close()


def test_first_install_opens_ldap_browser(tmp_path, chrome_build):
    """Installing the extension opens LDAP Browser, which then guides the
    helper install (here the helper isn't registered, so the setup shows)."""
    profile = tmp_path / "profile"
    profile.mkdir()
    with pw.sync_playwright() as p:
        ctx = _launch(p, profile, chrome_build)
        try:
            worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
            url = f"chrome-extension://{EXT_ID}/browser.html"
            # Playwright doesn't report tabs an extension opened before it
            # attached, so ask the extension which tabs exist.
            deadline = time.time() + 15
            tabs = []
            while time.time() < deadline and url not in tabs:
                tabs = worker.evaluate("chrome.tabs.query({}).then((t) => t.map((x) => x.url || x.pendingUrl))")
                time.sleep(0.2)
            assert url in tabs, tabs
            page = ctx.new_page()
            page.goto(url)
            page.wait_for_selector("#setup:not([hidden])")
            assert "get-helper.sh | sh" in page.text_content("#setup-cmd")
        finally:
            ctx.close()
