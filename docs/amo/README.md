# Publishing LDAP Browser on addons.mozilla.org

The Firefox add-on (`ldap-browser@ericwb.github.io`) has so far been signed as
**unlisted** (self-distributed `.xpi`). To make it installable from the
public add-ons site, publish a **listed** version once by hand, then let the
release workflow submit later versions.

## 1. First listed version (once)

AMO signs each version only once, in one channel, and v0.3.0 was already
signed as unlisted, so the first listed version is the **next** release.

1. Set the repository variable **`AMO_CHANNEL`** to `listed`
   (*Settings → Secrets and variables → Actions → Variables → New repository
   variable*). From now on, the release workflow submits each release's
   add-on to the public listing instead of signing it unlisted.
2. Publish the next release (e.g. `gh release create v0.4.0 --generate-notes`).
   The workflow submits it to AMO without waiting for the review.
3. Go to <https://addons.mozilla.org/developers/addons>, open **LDAP Browser**,
   and complete the listing from the sections below: summary, description,
   categories, homepage, support site, license (Apache-2.0), privacy policy
   ([`PRIVACY.md`](../../PRIVACY.md)), and the screenshots in
   [`screenshots/`](screenshots/). Add the **Notes to reviewer** to the
   submitted version.

   If the workflow's submission was refused because the listing wasn't
   complete yet, upload that release's unsigned
   `ldap-browser-firefox-<ver>.xpi` here instead (*Upload New Version* →
   *On this site*). It contains no minified or generated code, so answer *No*
   to the source code question.

Mozilla reviews listed versions; this usually takes a few days. Once approved,
the add-on is at
<https://addons.mozilla.org/firefox/addon/ldap-browser@ericwb.github.io/>
and Firefox keeps it up to date automatically.

## 2. Later versions

Nothing to do: with `AMO_CHANNEL=listed`, each release is submitted
automatically (using the `AMO_JWT_ISSUER` / `AMO_JWT_SECRET` secrets, with the
version's license from [`metadata.json`](metadata.json)) and appears on AMO
once Mozilla approves it. Releases no longer attach a `-signed.xpi` in this
mode; Firefox users install from AMO.

---

## Listing text

**Name:** LDAP Browser

**Summary** (max 250 characters):

> Browse and search Active Directory and LDAP directories in a tab: tree view, every attribute decoded, LDAP filter search with CSV/LDIF export. Read-only.

**Categories:** Web Development

**Tags:** ldap, active directory, directory, ldif, sysadmin

**Homepage:** https://github.com/ericwb/ldap-browser

**Support site:** https://github.com/ericwb/ldap-browser/issues

**License:** Apache License 2.0

**Privacy policy:** paste [`PRIVACY.md`](../../PRIVACY.md).

**Description:**

> LDAP Browser lets you explore Active Directory and other LDAP directories (OpenLDAP, 389 Directory Server, FreeIPA, …) right in a Firefox tab. It is read-only: it never changes your directory.
>
> **Requires a small helper program.** Browsers don't let add-ons connect to directory servers, so LDAP Browser uses a helper on your computer. After you install the add-on, it opens and shows the one command that installs the helper (macOS, Windows and Linux; no admin rights needed), then notices by itself when it's ready. The helper is open source, in the same repository as the add-on.
>
> • **Tree view** of the directory, loading as you expand; large containers page in 500 at a time.
> • **Every attribute** of an entry, with DN values as links, binary values as hex or base64, and photos shown as images.
> • **Active Directory decoding:** objectSid, objectGUID, timestamps such as pwdLastSet and lastLogonTimestamp, password-policy intervals, userAccountControl and groupType flags.
> • **Search** with any LDAP filter, scope and attribute list, with presets for common AD questions (disabled or locked accounts, SPNs, delegation, nested group membership), and export to CSV or LDIF.
> • **Server and schema:** the Root DSE, functional levels, SASL mechanisms, and the server's object classes and attribute types.
> • **Certificates handled like a browser:** if a server's certificate isn't trusted, you see it and decide; trusting it pins that exact certificate.
> • LDAPS and StartTLS, simple bind and NTLM. Saved connections never store passwords.
>
> Type **ldap** and a space in the address bar to open a server directly, e.g. `ldap ldaps://dc01.corp.example`. Links like `ext+ldaps://server/DC=example,DC=com` open it too.
>
> Source, issues and a Chrome version: https://github.com/ericwb/ldap-browser

## Notes to reviewer

> LDAP Browser needs a native messaging helper (`ldap_browser_host`), because extensions can't open LDAP connections. The helper is not part of this package; it is open source in the same repository: https://github.com/ericwb/ldap-browser/tree/main/host (Python, using ldap3).
>
> To test:
> 1. Install the add-on. It opens a tab that shows the helper install command for your OS (macOS/Linux: `curl -fsSL https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.sh | sh`; Windows PowerShell: `irm https://github.com/ericwb/ldap-browser/releases/latest/download/get-helper.ps1 | iex`). It installs into the user's folder without admin rights; uninstall with `… get-helper.sh | sh -s -- --uninstall`.
> 2. When the tab says the helper is ready, connect to the public read-only test server by Forum Systems: Server `ldap.forumsys.com`, Port `389`, Security **None (plain text)**, Authentication **Simple bind**, User `cn=read-only-admin,dc=example,dc=com`, Password `password`.
> 3. Browse `dc=example,dc=com`, open an entry, and try a search such as `(objectClass=person)`.
>
> Permissions: `nativeMessaging` to talk to the helper; `storage` for saved connection settings (never passwords) and certificate exceptions the user chooses to keep. No remote code, analytics or data collection. The code is not minified or generated.
