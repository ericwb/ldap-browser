"""Screenshots for the addons.mozilla.org listing (not part of the test run).

    UI_VIEWPORT=1280x800 .venv-dev/bin/pytest tests/screenshots_amo.py

writes docs/amo/screenshots/*.png at the size AMO recommends, using the
throwaway test directory (no real data) in Playwright's Firefox.
"""

import time
from pathlib import Path

import pytest

from test_ui import page  # noqa: F401  (the fixture)

OUT = Path(__file__).resolve().parent.parent / "docs" / "amo" / "screenshots"


def snap(page, name):  # noqa: F811
    # Let toasts fade and nothing be mid-animation.
    page.wait_for_selector("#toast", state="hidden", timeout=5000)
    page.mouse.move(0, 0)
    time.sleep(0.2)
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{name}.png"))


def connect_tls(page, slapd, ca=True):  # noqa: F811
    page.fill("input[name=host]", "localhost")
    page.fill("input[name=port]", str(slapd["tls_port"]))
    page.select_option("select[name=security]", "ldaps")
    page.fill("input[name=caFile]", slapd["ca"] if ca else "")
    page.fill("input[name=user]", slapd["admin"])
    page.fill("input[name=password]", slapd["password"])
    page.click("#btn-connect")


@pytest.mark.parametrize("page", ["firefox"], indirect=True)
def test_listing_screenshots(page, slapd):  # noqa: F811
    connect_tls(page, slapd)
    page.wait_for_selector("#view-browse:not([hidden])")
    page.click("#tree .row:has-text('People')")
    page.wait_for_selector("#tree .row:has-text('alice')")
    page.click("#tree .row:has-text('Groups')")
    page.wait_for_selector("#tree .row:has-text('Admins')")
    page.click("#tree .row:has-text('alice')")
    page.wait_for_selector("#attr-body td.name:has-text('mail')")
    snap(page, "1-browse")

    page.click(".tabs button[data-tab=search]")
    page.fill("#search-form [name=filter]", "(objectClass=inetOrgPerson)")
    page.fill("#search-form [name=attributes]", "uid, cn, mail")
    page.fill("#search-form [name=limit]", "25")
    page.click("#search-form button[type=submit]")
    page.wait_for_selector("#results tbody tr")
    snap(page, "2-search")

    page.click(".tabs button[data-tab=server]")
    page.wait_for_selector("#server-cert:not([hidden])")
    snap(page, "3-server")

    page.click("#btn-disconnect")
    page.wait_for_selector("#view-connect:not([hidden])")
    connect_tls(page, slapd, ca=False)
    page.wait_for_selector("#cert-dialog[open]")
    snap(page, "4-certificate")
    page.click("#cert-cancel")

    page.context.add_init_script("window.__nativeError = 'No such native application ldap_browser_host'")
    page.reload()
    page.wait_for_selector("#setup:not([hidden])")
    snap(page, "5-setup")
