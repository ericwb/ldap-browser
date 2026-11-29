# LDAP Browser privacy policy

LDAP Browser (the Firefox add-on and the Chrome extension, together with
their local helper program) does not collect, store or send any data to the
developer or to any third party. It contains no analytics, tracking or
advertising.

## What it handles, and where it goes

- **Directory connections.** When you connect, the server address, the user
  name and password you type, and your requests go from the extension to the
  helper program on your own computer, and from there only to the directory
  server you chose. Directory data you browse is shown in the tab and is not
  sent anywhere else.
- **Saved connections.** If you click *Save connection*, the server address,
  port, security settings, CA file path, authentication method, user name and
  base DN are kept in the browser's local extension storage on your computer.
  Passwords are never saved.
- **Certificate exceptions.** If you choose *Always trust this certificate*,
  the server's address and the certificate's fingerprint and subject are kept
  in the same local storage. You can remove them from the connect page
  (*Forget*), and removing the extension deletes them.
- **Exports.** CSV and LDIF exports are files your browser saves where you
  choose; nothing is uploaded.

## Installing the helper

The helper is installed by a command you run yourself. It downloads the
helper from this project's [releases on GitHub](https://github.com/ericwb/ldap-browser/releases),
its Python libraries from the Python Package Index (or the package mirror you
have configured), and, if your computer has no Python 3.11 or newer, a copy
of Python via [uv](https://github.com/astral-sh/uv) from GitHub. Those
services see the usual download requests (such as your IP address); LDAP
Browser itself sends them nothing else.

## Contact

Questions or concerns: open an issue at
<https://github.com/ericwb/ldap-browser/issues>.
