/* Service worker: opens the LDAP Browser page.
 *
 * - Toolbar button: opens a new LDAP Browser tab (each tab is its own session).
 * - Address bar: type `ldap`, then Tab or Space, then a server such as
 *   `dc01.corp.example` or `ldaps://dc01:636/DC=corp,DC=example`.
 */

const PAGE = chrome.runtime.getURL("browser.html");

async function openBrowser(target, disposition = "currentTab") {
  const url = target ? `${PAGE}#${encodeURIComponent(target)}` : PAGE;
  if (disposition === "currentTab") {
    await chrome.tabs.update({ url });
  } else {
    await chrome.tabs.create({ url, active: disposition === "newForegroundTab" });
  }
}

chrome.action.onClicked.addListener(() => openBrowser(null, "newForegroundTab"));

chrome.omnibox.setDefaultSuggestion({
  description: "Open LDAP Browser for a server (e.g. dc01.corp.example or ldaps://dc01:636)",
});

chrome.omnibox.onInputEntered.addListener((text, disposition) => {
  openBrowser(text.trim() || null, disposition);
});

// First install: open LDAP Browser, which walks the user through installing
// the helper if it isn't there yet.
chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === "install") openBrowser(null, "newForegroundTab");
});
