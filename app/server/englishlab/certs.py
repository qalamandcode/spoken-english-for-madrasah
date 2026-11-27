"""Create a local certificate authority and a server certificate (no internet, no mkcert).

Browsers only allow microphone and camera on HTTPS (or localhost). Run this on the
server PC; it puts every current IPv4 address of this PC into the certificate, plus
englishlab.local. Re-run it if the server's IP address changes.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from . import config


def _out() -> Path:
    return config.CFG.data_root / "certs"


def _ips() -> list[str]:
    ips = {"127.0.0.1"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ips)


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _write_key(key, path: Path):
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                       serialization.PrivateFormat.TraditionalOpenSSL,
                                       serialization.NoEncryption()))


def ensure_ca():
    _out().mkdir(exist_ok=True)
    ca_crt, ca_key = _out() / "rootCA.crt", _out() / "rootCA.key"
    if ca_crt.exists() and ca_key.exists():
        return (x509.load_pem_x509_certificate(ca_crt.read_bytes()),
                serialization.load_pem_private_key(ca_key.read_bytes(), None))
    key = _key()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Spoken English for Madrasah Local CA"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Spoken English for Madrasah")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    ca_crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    # Windows' certutil also accepts DER; ship both for convenience.
    (_out() / "rootCA.cer").write_bytes(cert.public_bytes(serialization.Encoding.DER))
    _write_key(key, ca_key)
    return cert, key


def make_server_cert() -> list[str]:
    ca_cert, ca_key = ensure_ca()
    key = _key()
    ips = _ips()
    names = ["englishlab.local", "localhost", socket.gethostname()]
    san = [x509.DNSName(n) for n in names] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "englishlab.local")]))
            .issuer_name(ca_cert.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=825))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                           critical=False)
            .sign(ca_key, hashes.SHA256()))
    (_out() / "server.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    _write_key(key, _out() / "server.key")
    return ips


if __name__ == "__main__":
    ips = make_server_cert()
    print("Certificate made for:", ", ".join(ips), "+ englishlab.local")
