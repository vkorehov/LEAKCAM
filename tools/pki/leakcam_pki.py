#!/usr/bin/env python3
"""The LEAKCAM PKI for the check-in's mTLS (DESIGN.md 5.3.12 design decision, SECURITY.txt 4): ONE CA signs the
server's certificate and every device's; all EC P-256 / ECDSA-SHA256 (the BL616's ECC hardware), 20 years (the board
never renews by its own idea of the date). Everything under .secrets/pki (outside git, mode 600); the CA key never
leaves it.
    tools/pki/leakcam_pki.py ca                     the CA (once; refuses to replace one)
    tools/pki/leakcam_pki.py server                 the server's certificate (CN/SAN leakcam-server + its addresses); its
                                                    key made once and kept
    tools/pki/leakcam_pki.py device <12 hex ID>     a device's key + certificate (CN = the ID, clientAuth); kept
    tools/pki/leakcam_pki.py der <12 hex ID>        prints the paths of the DER files for provisioning
"""
import os
import re
import subprocess
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".secrets", "pki"))
DAYS = str(20 * 365 + 5)                 # 20 years with the leap days
SERVER_NAME = "leakcam-server"           # the name the firmware checks (wifi_check.c TLS_HOST), whatever the address
SERVER_IPS = ["192.168.1.131", "192.168.1.159"]   # the bench server: the wired PC (since 2026-11-12), the Pi before
CURVE = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]


def run(*a):
    subprocess.run(["openssl", *a], check=True, capture_output=True)


def path(*p):
    return os.path.join(ROOT, *p)


def ext_file(name, text):
    f = path(name)
    with open(f, "w") as o:
        o.write(text)
    return f


def ca():
    if os.path.exists(path("ca.key")):
        sys.exit(f"leakcam_pki: {path('ca.key')} exists: the CA is made once (every device trusts it)")
    os.makedirs(path("devices"), exist_ok=True)
    os.chmod(ROOT, 0o700)
    run("req", "-x509", *CURVE, "-nodes", "-keyout", path("ca.key"), "-out", path("ca.crt"), "-days", DAYS,
        "-subj", "/O=LEAKCAM/CN=LEAKCAM CA", "-sha256",
        "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run("x509", "-in", path("ca.crt"), "-outform", "DER", "-out", path("ca.der"))
    os.chmod(path("ca.key"), 0o600)
    print(f"leakcam_pki: CA in {ROOT}")


def backdate(crt):
    """the certificate valid from an hour before it was issued, signed again by the CA: a peer whose clock is a little
    behind refused one used in the second it was made (2026-11-19 20:17 UTC, tests/test135: a new test ID's
    certificate, the bench PC's clock ~1 s behind with no time sync -> "certificate expired" alert, Go's word for not
    yet valid too). OpenSSL 3.0's x509 -req cannot set the start, so the cryptography package does."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    c = x509.load_pem_x509_certificate(open(crt, "rb").read())
    ca = serialization.load_pem_private_key(open(path("ca.key"), "rb").read(), None)
    b = (x509.CertificateBuilder().subject_name(c.subject).issuer_name(c.issuer).public_key(c.public_key())
         .serial_number(c.serial_number).not_valid_after(c.not_valid_after_utc)
         .not_valid_before(c.not_valid_before_utc - datetime.timedelta(hours=1)))
    for e in c.extensions:
        b = b.add_extension(e.value, e.critical)
    open(crt, "wb").write(b.sign(ca, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))


def issue(name, subj, ext, out_dir, keep_key=False):
    key, csr, crt = (os.path.join(out_dir, name + s) for s in (".key", ".csr", ".crt"))
    if keep_key and os.path.exists(key):   # a new certificate for the key in use (the server's address changed)
        run("req", "-new", "-key", key, "-out", csr, "-subj", subj, "-sha256")
    else:
        run("req", "-new", *CURVE, "-nodes", "-keyout", key, "-out", csr, "-subj", subj, "-sha256")
    run("x509", "-req", "-in", csr, "-CA", path("ca.crt"), "-CAkey", path("ca.key"), "-CAcreateserial",
        "-out", crt, "-days", DAYS, "-sha256", "-extfile", ext_file("ext.cnf", ext))
    backdate(crt)
    os.remove(csr)
    os.remove(path("ext.cnf"))
    os.chmod(key, 0o600)
    # DER for the board: the certificate and the key (SEC1 EC key, what mbedtls_pk_parse_key takes)
    run("x509", "-in", crt, "-outform", "DER", "-out", os.path.join(out_dir, name + ".crt.der"))
    run("ec", "-in", key, "-outform", "DER", "-out", os.path.join(out_dir, name + ".key.der"))
    os.chmod(os.path.join(out_dir, name + ".key.der"), 0o600)
    return key, crt


def server():
    # the key kept when there is one: only the certificate changes with the server's address (2026-11-14: the server
    # had moved to the PC, the certificate still named the Pi alone, every HTTPS test failed on the address)
    san = ",".join([f"DNS:{SERVER_NAME}"] + [f"IP:{ip}" for ip in SERVER_IPS])
    k, c = issue("server", f"/O=LEAKCAM/CN={SERVER_NAME}",
                 "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                 f"extendedKeyUsage=serverAuth\nsubjectAltName={san}\n", ROOT, keep_key=True)
    print(f"leakcam_pki: server {c}")


def device(dev):
    if not re.fullmatch(r"[0-9A-F]{12}", dev):
        sys.exit("leakcam_pki: a device ID is 12 upper-case hex digits")
    d = path("devices")
    if os.path.exists(os.path.join(d, dev + ".crt")):
        print(f"leakcam_pki: {dev} has its certificate already")
        return
    issue(dev, f"/O=LEAKCAM/CN={dev}",
          "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\n", d)
    print(f"leakcam_pki: device {dev}")


def der(dev):
    d = path("devices")
    print(path("ca.der"), os.path.join(d, dev + ".crt.der"), os.path.join(d, dev + ".key.der"))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["ca"]:
        ca()
    elif a[:1] == ["server"]:
        server()
    elif a[:1] == ["device"] and len(a) == 2:
        device(a[1])
    elif a[:1] == ["der"] and len(a) == 2:
        der(a[1])
    else:
        sys.exit(__doc__)
