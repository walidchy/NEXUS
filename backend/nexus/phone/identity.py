"""The certificate that tells a phone it is talking to this computer, and to nothing else.

A phone only keeps keys, and only works as an installed app, on a page that came over HTTPS. So this computer
needs a certificate the phone trusts, without a company in between that would have to know about it.

Three certificates are made the first time the door is turned on:

    root        the phone is told once, by hand, to trust it. Its key signs one certificate and is then
                dropped: it is never written anywhere, so nobody can sign with it later, not even NEXUS.
    authority   signed by the root, and limited by name: it can only vouch for this computer's own local
                name and for addresses of a private network, and only for web servers. Its key is the one
                that stays, in the credential store of the system.
    leaf        what the door shows a phone. Made again at every start, for the address of that day, with a
                key that is never written to disk in a form anyone could read.

Whoever steals the key that stays can pretend to be a computer on a home network. They cannot pretend to be
a website, because a phone checks the limits written into the authority, whoever asks.
"""

import base64
import datetime
import hashlib
import ipaddress
import re
import secrets
import ssl
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from nexus.domain.clock import now

# Addresses that are only ever used inside a home or an office, never on the internet.
PRIVATE = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_LONG = datetime.timedelta(days=3650)
# iOS refuses a server certificate that is valid for more than 825 days.
_SHORT = datetime.timedelta(days=365)
# A phone whose clock is a little behind must not find the certificate "not valid yet".
_BEFORE = datetime.timedelta(days=1)
_SIGNS = x509.KeyUsage(
    digital_signature=False,
    content_commitment=False,
    key_encipherment=False,
    data_encipherment=False,
    key_agreement=False,
    key_cert_sign=True,
    crl_sign=True,
    encipher_only=False,
    decipher_only=False,
)
_SERVES = x509.KeyUsage(
    digital_signature=True,
    content_commitment=False,
    key_encipherment=False,
    data_encipherment=False,
    key_agreement=False,
    key_cert_sign=False,
    crl_sign=False,
    encipher_only=False,
    decipher_only=False,
)


class IdentityError(Exception):
    """What is kept does not make a certificate that can be used."""


def local_name(host: str) -> str:
    """The name a computer answers to on its own network, in the letters a certificate accepts."""
    label = re.sub(r"[^a-z0-9-]+", "-", host.split(".")[0].lower()).strip("-")[:63].strip("-")
    return f"{label or 'nexus-computer'}.local"


def _name(common: str) -> x509.Name:
    return x509.Name(
        [x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NEXUS"), x509.NameAttribute(NameOID.COMMON_NAME, common)]
    )


def _identifier(certificate: x509.Certificate) -> x509.AuthorityKeyIdentifier:
    found = certificate.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
    return x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(found)


@dataclass(frozen=True)
class Identity:
    """What the door needs to prove who it is. `secret` is the only part that must stay hidden."""

    door: str
    root: x509.Certificate
    authority: x509.Certificate
    key: ec.EllipticCurvePrivateKey

    @classmethod
    def create(cls, host: str) -> "Identity":
        moment = now()
        name = local_name(host)
        root_key = ec.generate_private_key(ec.SECP256R1())
        root = (
            x509.CertificateBuilder()
            .subject_name(_name(f"NEXUS on {name.removesuffix('.local')}"))
            .issuer_name(_name(f"NEXUS on {name.removesuffix('.local')}"))
            .public_key(root_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(moment - _BEFORE)
            .not_valid_after(moment + _LONG)
            .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
            .add_extension(_SIGNS, critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
            .sign(root_key, hashes.SHA256())
        )
        key = ec.generate_private_key(ec.SECP256R1())
        authority = (
            x509.CertificateBuilder()
            .subject_name(_name(f"NEXUS Phone Link on {name.removesuffix('.local')}"))
            .issuer_name(root.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(moment - _BEFORE)
            .not_valid_after(moment + _LONG)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(_SIGNS, critical=True)
            .add_extension(
                x509.NameConstraints(
                    permitted_subtrees=[x509.DNSName(name), *(x509.IPAddress(network) for network in PRIVATE)],
                    excluded_subtrees=None,
                ),
                critical=True,
            )
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(_identifier(root), critical=False)
            # The key of the root is not kept: when this function returns, nothing can sign with it again.
            .sign(root_key, hashes.SHA256())
        )
        return cls(f"door_{secrets.token_hex(8)}", root, authority, key)

    # -- kept between starts ------------------------------------------------------------------

    @property
    def public(self) -> dict[str, str]:
        """What may be written in the database: nothing here lets anyone sign."""
        return {
            "door": self.door,
            "root": self.root.public_bytes(serialization.Encoding.PEM).decode(),
            "authority": self.authority.public_bytes(serialization.Encoding.PEM).decode(),
        }

    @property
    def secret(self) -> str:
        """For the credential store of the system, and nowhere else."""
        der = self.key.private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        return base64.b64encode(der).decode()

    @classmethod
    def restore(cls, public: dict[str, str], secret: str) -> "Identity":
        try:
            root = x509.load_pem_x509_certificate(public["root"].encode())
            authority = x509.load_pem_x509_certificate(public["authority"].encode())
            key = serialization.load_der_private_key(base64.b64decode(secret), None)
            door = str(public["door"])
        except (KeyError, ValueError, TypeError) as error:
            raise IdentityError("The certificate that is kept cannot be read.") from error
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise IdentityError("The key that is kept is not of the kind this certificate uses.")
        ours = key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        theirs = authority.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        if ours != theirs:
            raise IdentityError("The key that is kept does not belong to this certificate.")
        if authority.not_valid_after_utc <= now():
            raise IdentityError("The certificate is too old.")
        return cls(door, root, authority, key)

    # -- shown to the user and to the phone ---------------------------------------------------

    @property
    def certificate(self) -> bytes:
        """What the phone installs: the root, in the form a phone asks for."""
        return self.root.public_bytes(serialization.Encoding.DER)

    @property
    def fingerprint(self) -> str:
        """SHA-256 of what the phone installs, as a phone shows it: sixty-four letters and digits."""
        return hashlib.sha256(self.certificate).hexdigest().upper()

    @property
    def names(self) -> list[str]:
        constraints = self.authority.extensions.get_extension_for_class(x509.NameConstraints).value
        return [name.value for name in constraints.permitted_subtrees or [] if isinstance(name, x509.DNSName)]

    # -- for one start of the door ------------------------------------------------------------

    def leaf(self, address: str) -> tuple[bytes, ec.EllipticCurvePrivateKey]:
        """A certificate for one address, with the authority behind it, and the key that goes with it."""
        here = ipaddress.ip_address(address)
        if not any(here in network for network in PRIVATE):
            raise IdentityError("This is not an address of a private network.")
        moment, key = now(), ec.generate_private_key(ec.SECP256R1())
        names = self.names
        certificate = (
            x509.CertificateBuilder()
            # A program that finds no name in the list below falls back on this one, so it is one of them.
            .subject_name(_name(names[0] if names else address))
            .issuer_name(self.authority.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(moment - _BEFORE)
            .not_valid_after(min(moment + _SHORT, self.authority.not_valid_after_utc))
            .add_extension(
                x509.SubjectAlternativeName([*(x509.DNSName(name) for name in names), x509.IPAddress(here)]),
                critical=False,
            )
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(_SERVES, critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(_identifier(self.authority), critical=False)
            .sign(self.key, hashes.SHA256())
        )
        chain = certificate.public_bytes(serialization.Encoding.PEM) + self.authority.public_bytes(
            serialization.Encoding.PEM
        )
        return chain, key

    def context(self, address: str) -> ssl.SSLContext:
        """What a listener needs to speak HTTPS as this computer, at this address."""
        chain, key = self.leaf(address)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.set_alpn_protocols(["http/1.1"])
        # Python reads a key from a file only. The file exists for a moment, and is locked with a password
        # that never leaves this function, so what touches the disk is of no use to anyone.
        password = secrets.token_bytes(32)
        locked = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password),
        )
        with tempfile.TemporaryDirectory(prefix="nexus-door-") as folder:
            certificate, private = Path(folder) / "certificate.pem", Path(folder) / "key.pem"
            certificate.write_bytes(chain)
            private.write_bytes(locked)
            context.load_cert_chain(certificate, private, password)
        return context
