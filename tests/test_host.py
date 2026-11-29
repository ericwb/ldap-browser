import base64
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import ldap_browser_host as h

HOST_SCRIPT = Path(__file__).resolve().parent.parent / "host" / "ldap_browser_host.py"


# ---------------------------------------------------------------- decoders


def test_decode_sid():
    # S-1-5-21-1004336348-1177238915-682003330-512 (Domain Admins)
    subs = [21, 1004336348, 1177238915, 682003330, 512]
    raw = bytes([1, len(subs)]) + (5).to_bytes(6, "big") + b"".join(struct.pack("<I", s) for s in subs)
    assert h.decode_sid(raw) == "S-1-5-21-1004336348-1177238915-682003330-512"
    assert h.describe("objectSid", raw) == "S-1-5-21-1004336348-1177238915-682003330-512"


def test_decode_guid_is_little_endian():
    raw = bytes.fromhex("33221100554477668899aabbccddeeff")
    assert h.decode_guid(raw) == "00112233-4455-6677-8899-aabbccddeeff"


def test_filetime():
    assert h.describe("pwdLastSet", b"0") == "never"
    assert h.describe("accountExpires", b"9223372036854775807") == "never"
    # 2024-01-01 00:00:00 UTC
    assert h.describe("lastLogonTimestamp", b"133485408000000000") == "2024-01-01 00:00:00 UTC"


def test_interval_and_flags():
    assert h.describe("maxPwdAge", b"-36288000000000") == "42d"
    assert h.describe("userAccountControl", b"514") == "ACCOUNTDISABLE | NORMAL_ACCOUNT"
    assert h.describe("groupType", b"-2147483646") == "ACCOUNT_GROUP (global) | SECURITY_ENABLED"
    assert h.describe("sAMAccountType", b"805306368") == "SAM_USER_OBJECT"
    assert h.describe("whenCreated", b"20240131120000.0Z") == "2024-01-31 12:00:00 UTC"


def test_encode_value_binary_vs_text():
    assert h.encode_value("cn", "Ålice".encode()) == {"v": "Ålice"}
    jpeg = b"\xff\xd8\xff\xe0"
    assert h.encode_value("jpegPhoto", jpeg) == {"b64": base64.b64encode(jpeg).decode(), "size": 4}
    # objectGUID is binary even if it happens to be valid UTF-8
    guid = b"A" * 16
    enc = h.encode_value("objectGUID", guid)
    assert "b64" in enc and enc["d"] == "41414141-4141-4141-4141-414141414141"


def test_kind_and_rdn():
    assert h.kind_for(["top", "person", "user", "computer"]) == "computer"
    assert h.kind_for(["top", "organizationalUnit"]) == "ou"
    assert h.first_rdn("CN=Smith\\, John,OU=Staff,DC=corp,DC=example") == "CN=Smith\\, John"


# ---------------------------------------------------------------- framing


def frame(obj):
    data = json.dumps(obj).encode()
    return struct.pack("@I", len(data)) + data


def unframe_all(buf):
    out, pos = [], 0
    while pos < len(buf):
        (n,) = struct.unpack("@I", buf[pos : pos + 4])
        out.append(json.loads(buf[pos + 4 : pos + 4 + n]))
        pos += 4 + n
    return out


def test_large_messages_are_chunked():
    out = io.BytesIO()
    big = {"id": 7, "ok": True, "result": {"blob": "x" * (3 * h.MAX_MESSAGE)}}
    h.write_message(out, big)
    msgs = unframe_all(out.getvalue())
    assert len(msgs) > 1
    for m in msgs:
        assert len(json.dumps(m).encode()) < 1024 * 1024
    assert all(m["id"] == 7 and m["of"] == len(msgs) for m in msgs)
    assert json.loads("".join(m["data"] for m in sorted(msgs, key=lambda m: m["chunk"]))) == big


def test_unknown_op_and_hello():
    inp = io.BytesIO(
        frame({"id": 1, "op": "hello"}) + frame({"id": 2, "op": "nope"}) + frame({"id": 3, "op": "children"})
    )
    out = io.BytesIO()
    h.main(inp, out)
    a, b, c = unframe_all(out.getvalue())
    assert a["ok"] and a["result"]["protocol"] == h.PROTOCOL_VERSION
    assert a["result"]["version"] == h.__version__ == "0.0.0"  # source tree is always a dev build
    assert not b["ok"] and "Unknown operation" in b["error"]
    assert not c["ok"] and c["error"] == "Not connected."


# ---------------------------------------------------------------- slapd


def connect(slapd, **kw):
    s = h.Session()
    req = {
        "host": slapd["host"],
        "port": slapd["port"],
        "security": "none",
        "auth": "simple",
        "user": slapd["admin"],
        "password": slapd["password"],
    }
    req.update(kw)
    return s, s.connect(req)


def test_connect_simple_and_rootdse(slapd):
    s, info = connect(slapd)
    assert slapd["base"] in info["roots"]
    assert info["isActiveDirectory"] is False
    assert info["whoami"] == "dn:" + slapd["admin"]
    assert info["tls"] is False


def test_bad_password_reports_error(slapd):
    with pytest.raises(h.HostError, match="invalidCredentials|insufficientAccessRights"):
        connect(slapd, password="wrong")


def test_anonymous(slapd):
    s, info = connect(slapd, auth="anonymous", user="", password="")
    assert slapd["base"] in info["roots"]
    assert s.children({"dn": slapd["base"]})["children"]


def test_ldaps_with_ca(slapd):
    s, info = connect(slapd, port=slapd["tls_port"], security="ldaps", host="localhost", caFile=slapd["ca"])
    assert info["tls"] is True


def test_ldaps_against_plain_port_explains(slapd):
    with pytest.raises(h.HostError, match="doesn't offer LDAPS"):
        connect(slapd, security="ldaps")  # plain LDAP port


def test_connection_refused_explains(slapd):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed = s.getsockname()[1]
    with pytest.raises(h.HostError, match="Nothing is accepting connections"):
        connect(slapd, port=closed)


def test_ldaps_untrusted_cert_fails_then_works_unverified(slapd):
    with pytest.raises(h.HostError, match="isn't trusted"):
        connect(slapd, port=slapd["tls_port"], security="ldaps", host="localhost")
    s, info = connect(slapd, port=slapd["tls_port"], security="ldaps", host="localhost", verifyCert=False)
    assert info["tls"] is True
    assert info["certificate"]["trust"] == "unverified"


# ------------------------------------------------- untrusted certificates


def ldaps(slapd, **kw):
    return connect(slapd, port=slapd["tls_port"], security="ldaps", host="localhost", **kw)


def openssl_fingerprint(cert_file):
    out = subprocess.run(
        ["openssl", "x509", "-noout", "-fingerprint", "-sha256", "-in", cert_file],
        check=True, capture_output=True, text=True,
    ).stdout
    return out.strip().split("=", 1)[1]


def test_untrusted_cert_is_reported_with_its_details(slapd):
    with pytest.raises(h.UntrustedCertificate) as caught:
        ldaps(slapd)
    data = caught.value.data
    assert data["code"] == "untrusted_cert"
    assert data["endpoint"] == "localhost:%d" % slapd["tls_port"]
    assert data["reason"] == "Self-signed certificate."
    cert = data["certificate"]
    assert cert["sha256"] == openssl_fingerprint(slapd["ca"])
    assert cert["subject"] == cert["issuer"] == "CN=localhost"
    assert cert["selfSigned"] is True and cert["expired"] is False
    assert cert["altNames"] == ["DNS:localhost", "IP:127.0.0.1"]
    assert cert["pem"].strip() == Path(slapd["ca"]).read_text().strip()


def test_trusted_exception_connects_and_is_labelled(slapd):
    fp = openssl_fingerprint(slapd["ca"])
    for given in (fp, fp.replace(":", "").lower()):  # any formatting of the fingerprint
        s, info = ldaps(slapd, trustCert=given)
        assert info["tls"] is True and info["whoami"] == "dn:" + slapd["admin"]
        assert info["certificate"]["trust"] == "exception"
        assert info["certificate"]["sha256"] == fp
        s.disconnect()


def test_exception_for_another_certificate_never_binds(slapd, monkeypatch):
    """A different certificate than the one trusted must not get the password."""
    import ldap3

    binds = []
    real_bind = ldap3.Connection.bind
    monkeypatch.setattr(ldap3.Connection, "bind", lambda self, *a, **k: binds.append(self) or real_bind(self, *a, **k))
    with pytest.raises(h.UntrustedCertificate) as caught:
        ldaps(slapd, trustCert="00" * 32)
    assert binds == []
    assert caught.value.data["certificate"]["sha256"] == openssl_fingerprint(slapd["ca"])


def test_exception_is_ignored_once_the_certificate_verifies(slapd):
    s, info = ldaps(slapd, trustCert="00" * 32, caFile=slapd["ca"])
    assert info["certificate"]["trust"] == "verified"


def make_cert(directory, subject, alt_names, name="cert"):
    """Self-signed certificate via an openssl config file, so non-ASCII
    subjects work on Windows too (openssl.exe mangles them as arguments)."""
    conf, cert, key = directory / f"{name}.cnf", directory / f"{name}.pem", directory / f"{name}.key"
    dn = "\n".join(f"{k} = {v}" for k, v in subject)
    conf.write_text(
        "[req]\nprompt = no\nutf8 = yes\nstring_mask = utf8only\ndistinguished_name = dn\n"
        f"x509_extensions = ext\n[dn]\n{dn}\n[ext]\nsubjectAltName = {alt_names}\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30", "-config", str(conf),
         "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    return cert, key


def test_name_mismatch_is_an_untrusted_certificate(slapd, tmp_path):
    """A certificate from a trusted CA, but for another name."""
    from conftest import _tls_proxy

    cert, key = make_cert(tmp_path, [("CN", "other.example")], "DNS:other.example", "other")
    proxy = _tls_proxy(cert, key, slapd["port"])
    port = proxy.getsockname()[1]
    try:
        with pytest.raises(h.UntrustedCertificate) as caught:
            connect(slapd, port=port, security="ldaps", host="localhost", caFile=str(cert))
        assert "isn't valid for this server name" in caught.value.data["reason"]
        assert caught.value.data["certificate"]["altNames"] == ["DNS:other.example"]
        s, info = connect(slapd, port=port, security="ldaps", host="localhost", caFile=str(cert),
                          trustCert=caught.value.data["certificate"]["sha256"])
        assert info["certificate"]["trust"] == "exception"
        s.disconnect()
    finally:
        proxy.close()


def test_starttls_untrusted_cert_and_exception(slapd):
    if not slapd["starttls"]:
        pytest.skip("this slapd build has no usable TLS (e.g. Apple's Keychain-only slapd)")
    with pytest.raises(h.UntrustedCertificate) as caught:
        connect(slapd, security="starttls", host="localhost")
    fp = caught.value.data["certificate"]["sha256"]
    assert fp == openssl_fingerprint(slapd["ca"])
    s, info = connect(slapd, security="starttls", host="localhost", trustCert=fp)
    assert info["certificate"]["trust"] == "exception"


def test_untrusted_cert_reply_on_the_wire(slapd):
    inp = io.BytesIO(frame({"id": 7, "op": "connect", "host": "localhost", "port": slapd["tls_port"],
                            "security": "ldaps", "auth": "anonymous"}))
    out = io.BytesIO()
    h.main(inp, out)
    (reply,) = unframe_all(out.getvalue())
    assert reply["id"] == 7 and reply["ok"] is False
    assert reply["code"] == "untrusted_cert" and "isn't trusted" in reply["error"]
    assert reply["certificate"]["subject"] == "CN=localhost"


def test_parse_certificate_matches_python_decoder(tmp_path):
    """Check the DER reader against CPython's own certificate decoder."""
    import ssl

    cert, _ = make_cert(
        tmp_path,
        [("C", "US"), ("ST", "Ohio"), ("O", "Ex\u00e4mple Corp"), ("OU", "IT"), ("CN", "dc01.corp.example")],
        "DNS:dc01.corp.example,DNS:*.corp.example,IP:10.0.0.5,IP:fd00::1,email:a@b.c",
    )
    der = ssl.PEM_cert_to_DER_cert(cert.read_text())
    info = h.parse_certificate(der)
    ref = ssl._ssl._test_decode_cert(str(cert))
    names = [f"{k}={v}" for rdn in reversed(ref["subject"]) for k, v in rdn]
    short = {"countryName": "C", "stateOrProvinceName": "ST", "organizationName": "O",
             "organizationalUnitName": "OU", "commonName": "CN"}
    expected = ", ".join(f"{short[k.split('=')[0]]}={k.split('=', 1)[1]}" for k in names)
    assert info["subject"] == expected == "CN=dc01.corp.example, OU=IT, O=Ex\u00e4mple Corp, ST=Ohio, C=US"
    assert int(info["serial"].replace(":", ""), 16) == int(ref["serialNumber"], 16)
    assert info["altNames"] == ["DNS:dc01.corp.example", "DNS:*.corp.example", "IP:10.0.0.5", "IP:fd00::1",
                                "email:a@b.c"]
    from datetime import datetime, timezone

    def ref_time(t):
        return datetime.fromtimestamp(ssl.cert_time_to_seconds(t), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    assert info["notBefore"] == ref_time(ref["notBefore"]) and info["notAfter"] == ref_time(ref["notAfter"])
    assert info["selfSigned"] is True
    assert info["sha256"] == openssl_fingerprint(str(cert))


def test_parse_certificate_expiry_and_garbage():
    from datetime import datetime, timezone

    raw = (Path(__file__).parent / "conftest.py")  # any non-certificate bytes
    info = h.parse_certificate(raw.read_bytes()[:200])
    assert "parseError" in info and info["sha256"].count(":") == 31
    assert h.certificate_failure(Exception("x certificate verify failed: certificate has expired (_ssl.c:1)")) == \
        "Certificate has expired."
    assert h.certificate_failure(Exception("connection refused")) is None
    assert datetime(2049, 12, 31, tzinfo=timezone.utc) == h._der_time(0x17, b"491231000000Z")
    assert datetime(1950, 1, 1, tzinfo=timezone.utc) == h._der_time(0x17, b"500101000000Z")


def test_starttls(slapd):
    if not slapd["starttls"]:
        pytest.skip("this slapd build has no usable TLS (e.g. Apple's Keychain-only slapd)")
    s, info = connect(slapd, security="starttls", host="localhost", caFile=slapd["ca"])
    assert info["tls"] is True


def test_children(slapd):
    s, _ = connect(slapd)
    res = s.children({"dn": slapd["base"]})
    rdns = [c["rdn"] for c in res["children"]]
    assert {"ou=People", "ou=Groups", "ou=Bulk", "cn=admin"} <= set(rdns)
    people = next(c for c in res["children"] if c["rdn"] == "ou=People")
    assert people["kind"] == "ou" and people["hasChildren"] is True
    leaf = s.children({"dn": "ou=People," + slapd["base"]})["children"]
    assert all(c["hasChildren"] is False and c["kind"] == "user" for c in leaf)


def test_children_paging(slapd):
    s, _ = connect(slapd)
    seen, cookie, pages = set(), None, 0
    while True:
        res = s.children({"dn": "ou=Bulk," + slapd["base"], "pageSize": 500, "cookie": cookie})
        seen.update(c["dn"] for c in res["children"])
        pages += 1
        cookie = res["cookie"]
        if not cookie:
            break
    assert len(seen) == slapd["bulk"] and pages == 3


def test_entry(slapd):
    s, _ = connect(slapd)
    e = s.entry({"dn": "uid=alice,ou=People," + slapd["base"]})
    attrs = {a["name"]: a for a in e["attributes"]}
    assert attrs["description"]["values"] == [{"v": "Álice in Wönderland"}]
    assert attrs["jpegPhoto"]["values"][0]["size"] == 13
    assert attrs["createTimestamp"]["operational"] is True
    assert "d" in attrs["createTimestamp"]["values"][0]
    assert attrs["mail"]["operational"] is False
    names = [a["name"] for a in e["attributes"]]
    # user attributes sorted before operational ones
    assert names.index("uid") < names.index("createTimestamp")


def test_entry_missing(slapd):
    s, _ = connect(slapd)
    with pytest.raises(h.HostError, match="noSuchObject"):
        s.entry({"dn": "uid=nobody," + slapd["base"]})


def test_search(slapd):
    s, _ = connect(slapd)
    res = s.search({"base": slapd["base"], "filter": "mail=*", "scope": "sub"})
    assert [e["dn"] for e in res["entries"]] == ["uid=alice,ou=People," + slapd["base"]]
    assert res["filter"] == "(mail=*)"
    big = s.search({"base": slapd["base"], "filter": "(sn=Bulk)", "limit": 750})
    assert len(big["entries"]) == 750 and big["truncated"] is True
    everything = s.search({"base": slapd["base"], "filter": "(sn=Bulk)", "limit": 5000, "attributes": ["uid"]})
    assert len(everything["entries"]) == slapd["bulk"] and everything["truncated"] is False


def test_bad_filter(slapd):
    s, _ = connect(slapd)
    with pytest.raises(Exception):
        s.search({"base": slapd["base"], "filter": "(cn=unbalanced"})


def test_schema(slapd):
    s, _ = connect(slapd)
    sc = s.schema({})
    assert any(c["name"] == "inetOrgPerson" for c in sc["objectClasses"])
    assert any(a["name"] == "mail" for a in sc["attributeTypes"])


def test_end_to_end_subprocess(slapd):
    """Drive the real script over stdin/stdout exactly like Chrome does."""
    msgs = [
        {"id": 1, "op": "connect", "host": slapd["host"], "port": slapd["port"], "auth": "simple",
         "user": slapd["admin"], "password": slapd["password"]},
        {"id": 2, "op": "search", "base": slapd["base"], "filter": "(objectClass=*)", "limit": 5000},
        {"id": 3, "op": "disconnect"},
    ]
    proc = subprocess.run(
        [sys.executable, str(HOST_SCRIPT)],
        input=b"".join(frame(m) for m in msgs),
        capture_output=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    raw = unframe_all(proc.stdout)
    # reassemble chunks
    parts, responses = {}, []
    for m in raw:
        if "chunk" in m:
            parts.setdefault(m["id"], []).append(m)
            if len(parts[m["id"]]) == m["of"]:
                ordered = sorted(parts[m["id"]], key=lambda p: p["chunk"])
                responses.append(json.loads("".join(p["data"] for p in ordered)))
        else:
            responses.append(m)
    assert [r["id"] for r in responses] == [1, 2, 3]
    assert all(r["ok"] for r in responses), responses
    assert len(responses[1]["result"]["entries"]) == slapd["bulk"] + 8


def test_ntlm_md4_available():
    """NTLM binds need MD4, which modern OpenSSL drops from hashlib."""
    from ldap3.utils.ntlm import NtlmClient

    client = NtlmClient("CORP", "bob", "Password1")
    assert len(client.ntowf_v2()) == 16
    from Crypto.Hash import MD4

    assert MD4.new("Password1".encode("utf-16-le")).hexdigest() == "64f12cddaa88057e06a81b54e73b949b"


def test_ntlm_requires_domain_user():
    with pytest.raises(h.HostError, match="DOMAIN"):
        h.Session().connect({"host": "x", "auth": "ntlm", "user": "bob", "password": "p"})


def test_refuses_end_of_life_python(monkeypatch):
    monkeypatch.setattr(h, "MIN_PYTHON", (sys.version_info[0], sys.version_info[1] + 1))
    with pytest.raises(h.HostError, match="end-of-life"):
        h.handle(h.Session(), {"op": "hello"})


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("zip"), reason="needs bash and zip")
@pytest.mark.parametrize("arg, want", [("v2.3.4", "2.3.4"), ("1.0.0", "1.0.0")])
def test_package_stamps_tag_version(tmp_path, arg, want):
    root = HOST_SCRIPT.parent.parent
    env = dict(os.environ, DIST=str(tmp_path))
    subprocess.run(["bash", str(root / "scripts" / "package.sh"), arg], check=True, capture_output=True, env=env)
    with zipfile.ZipFile(tmp_path / f"ldap-browser-chrome-{want}.zip") as z:
        manifest = json.loads(z.read(f"ldap-browser-chrome-{want}/manifest.json"))
        assert manifest["version"] == want
        assert manifest["key"]  # keeps the fixed unpacked extension ID
        assert manifest["background"] == {"service_worker": "background.js"}
        assert f"ldap-browser-chrome-{want}/api.js" in z.namelist()
    with zipfile.ZipFile(tmp_path / f"ldap-browser-chrome-{want}-webstore.zip") as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["version"] == want
        assert "key" not in manifest
    with zipfile.ZipFile(tmp_path / f"ldap-browser-firefox-{want}.xpi") as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["version"] == want
        assert manifest["browser_specific_settings"]["gecko"]["id"] == "ldap-browser@ericwb.github.io"
        assert "key" not in manifest and "api.js" in z.namelist()
    # The one-command installers fetch this same version.
    assert f'VERSION="{want}"' in (tmp_path / "get-helper.sh").read_text()
    assert f'$Version = "{want}"' in (tmp_path / "get-helper.ps1").read_text()
    assert "@VERSION@" in (root / "scripts" / "get-helper.sh").read_text()  # source stays unstamped
    helper = (tmp_path / "stage" / f"ldap-browser-helper-{want}" / "host" / "ldap_browser_host.py").read_text()
    assert f'__version__ = "{want}"' in helper
    # the source tree is untouched
    for browser in ("chrome", "firefox"):
        assert json.loads((root / "platforms" / browser / "manifest.json").read_text())["version"] == "0.0.0"
    assert '__version__ = "0.0.0"' in HOST_SCRIPT.read_text()


@pytest.mark.skipif(sys.platform == "win32", reason="needs bash")
def test_package_rejects_prerelease_tags(tmp_path):
    root = HOST_SCRIPT.parent.parent
    env = dict(os.environ, DIST=str(tmp_path))
    proc = subprocess.run(["bash", str(root / "scripts" / "package.sh"), "v1.2.3-rc1"], capture_output=True, env=env)
    assert proc.returncode != 0 and b"not a valid extension version" in proc.stderr


@pytest.mark.parametrize("script", ["install.sh", "install.ps1", "scripts/get-helper.sh", "scripts/get-helper.ps1",
                                    "scripts/build.sh", "scripts/package.sh"])
def test_scripts_are_ascii(script):
    """macOS /bin/sh (bash 3.2) misreads non-ASCII text after a variable name in
    a UTF-8 locale ("$VERSION…" -> unbound variable), and Windows PowerShell 5.1
    reads BOM-less scripts as ANSI. Keep the installers plain ASCII."""
    data = (HOST_SCRIPT.parent.parent / script).read_bytes()
    bad = [(n, line) for n, line in enumerate(data.splitlines(), 1) if any(b > 127 for b in line)]
    assert not bad, bad[:3]
