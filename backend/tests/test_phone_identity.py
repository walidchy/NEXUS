"""The certificate of the door, checked the way a phone checks it: by a TLS library, not by this code."""

import datetime
import ssl
import tempfile
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from nexus.domain.clock import now
from nexus.phone.identity import Identity, IdentityError, local_name


def handshake(server: ssl.SSLContext, client: ssl.SSLContext, name: str) -> ssl.SSLObject:
    """A whole TLS handshake in memory. Raises what the client would raise on a real network."""
    to_server, to_client = ssl.MemoryBIO(), ssl.MemoryBIO()
    serving = server.wrap_bio(to_server, to_client, server_side=True)
    calling = client.wrap_bio(to_client, to_server, server_hostname=name)
    for _ in range(12):
        done = 0
        for side in (calling, serving):
            try:
                side.do_handshake()
                done += 1
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                continue
        if done == 2:
            return calling
    raise AssertionError("The handshake did not finish")


def trusting(identity: Identity) -> ssl.SSLContext:
    """A phone that was told to trust this computer, and checks everything else."""
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cadata=identity.certificate)
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname
    return context


def forged(identity: Identity, *names: x509.GeneralName, ca: bool = False) -> ssl.SSLContext:
    """What a thief of the key that stays on the computer could make: a certificate for any name they like."""
    key = ec.generate_private_key(ec.SECP256R1())
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Somebody else")]))
        .issuer_name(identity.authority.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now() - datetime.timedelta(days=1))
        .not_valid_after(now() + datetime.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName(list(names)), critical=False)
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    )
    # As well made as the real one, so that the name is the only thing wrong with it.
    certificate = _complete(builder, key, identity.authority).sign(identity.key, hashes.SHA256())
    chain = certificate.public_bytes(serialization.Encoding.PEM) + identity.authority.public_bytes(
        serialization.Encoding.PEM
    )
    return served(chain, key)


def _complete(
    builder: x509.CertificateBuilder, key: ec.EllipticCurvePrivateKey, issuer: x509.Certificate
) -> x509.CertificateBuilder:
    signs = builder._extensions[1].value.ca if len(builder._extensions) > 1 else False
    return (
        builder.add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(
                issuer.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
            ),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=signs,
                crl_sign=signs,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
    )


def served(chain: bytes, key: ec.EllipticCurvePrivateKey) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory() as folder:
        certificate, private = Path(folder) / "c.pem", Path(folder) / "k.pem"
        certificate.write_bytes(chain)
        private.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        context.load_cert_chain(certificate, private)
    return context


@pytest.fixture(scope="module")
def identity() -> Identity:
    return Identity.create("DESKTOP-Walid_7")


@pytest.mark.parametrize("address", ["192.168.1.20", "10.0.0.5", "172.20.10.2"])
def test_a_phone_that_trusts_this_computer_accepts_it_at_its_address(identity: Identity, address: str) -> None:
    link = handshake(identity.context(address), trusting(identity), address)
    assert link.version() in {"TLSv1.3", "TLSv1.2"}
    assert link.selected_alpn_protocol() is None  # the phone in this test offered none


def test_it_is_also_accepted_under_its_local_name(identity: Identity) -> None:
    handshake(identity.context("192.168.1.20"), trusting(identity), "desktop-walid-7.local")


def test_a_phone_that_was_never_told_to_trust_it_refuses(identity: Identity) -> None:
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(identity.context("192.168.1.20"), ssl.create_default_context(), "192.168.1.20")


def test_it_is_refused_at_an_address_it_was_not_made_for(identity: Identity) -> None:
    with pytest.raises(ssl.SSLCertVerificationError, match="IP address mismatch"):
        handshake(identity.context("192.168.1.20"), trusting(identity), "192.168.1.21")


def test_another_computer_is_not_mistaken_for_this_one(identity: Identity) -> None:
    other = Identity.create("DESKTOP-Walid_7")
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(other.context("192.168.1.20"), trusting(identity), "192.168.1.20")


@pytest.mark.parametrize("address", ["8.8.8.8", "127.0.0.1", "169.254.10.10", "192.0.2.2", "100.64.0.1"])
def test_no_certificate_is_made_for_an_address_outside_a_private_network(identity: Identity, address: str) -> None:
    with pytest.raises(IdentityError):
        identity.leaf(address)


# -- what a stolen key is worth ---------------------------------------------------------------


def test_the_stolen_key_cannot_vouch_for_a_website(identity: Identity) -> None:
    """The reason for the limits: the phone trusts this computer, and that must not open the web to a thief."""
    with pytest.raises(ssl.SSLCertVerificationError, match="permitted subtree violation"):
        handshake(forged(identity, x509.DNSName("bank.example.com")), trusting(identity), "bank.example.com")


def test_nor_for_an_address_on_the_internet(identity: Identity) -> None:
    import ipaddress

    stolen = forged(identity, x509.IPAddress(ipaddress.ip_address("93.184.216.34")))
    with pytest.raises(ssl.SSLCertVerificationError, match="permitted subtree violation"):
        handshake(stolen, trusting(identity), "93.184.216.34")


def test_nor_for_another_computer_on_the_same_network_by_name(identity: Identity) -> None:
    with pytest.raises(ssl.SSLCertVerificationError, match="permitted subtree violation"):
        handshake(forged(identity, x509.DNSName("router.local")), trusting(identity), "router.local")


def test_nor_make_a_new_authority_without_limits(identity: Identity) -> None:
    """A certificate that says it may sign others, made with the stolen key, is not believed."""
    key = ec.generate_private_key(ec.SECP256R1())
    middle = _complete(
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "In between")]))
        .issuer_name(identity.authority.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now() - datetime.timedelta(days=1))
        .not_valid_after(now() + datetime.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("desktop-walid-7.local")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True),
        key,
        identity.authority,
    ).sign(identity.key, hashes.SHA256())
    site_key = ec.generate_private_key(ec.SECP256R1())
    site = _complete(
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "A website")]))
        .issuer_name(middle.subject)
        .public_key(site_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now() - datetime.timedelta(days=1))
        .not_valid_after(now() + datetime.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("desktop-walid-7.local")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True),
        site_key,
        middle,
    ).sign(key, hashes.SHA256())
    chain = b"".join(each.public_bytes(serialization.Encoding.PEM) for each in (site, middle, identity.authority))
    # Even for a name the authority may vouch for: it may not hand its right to sign to another.
    with pytest.raises(ssl.SSLCertVerificationError, match="path length"):
        handshake(served(chain, site_key), trusting(identity), "desktop-walid-7.local")


def test_the_key_of_the_root_is_not_kept(identity: Identity) -> None:
    """What stays can be compared with the root: it is another key, and only the limited one."""
    root = identity.root.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    kept = identity.key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    assert root != kept
    identity.root.verify_directly_issued_by(identity.root)
    identity.authority.verify_directly_issued_by(identity.root)
    with pytest.raises(ValueError, match="does not match certificate issuer"):
        identity.root.verify_directly_issued_by(identity.authority)


# -- what is written in it --------------------------------------------------------------------


def test_the_limits_are_written_where_every_phone_has_to_read_them(identity: Identity) -> None:
    limits = identity.authority.extensions.get_extension_for_class(x509.NameConstraints)
    assert limits.critical
    allowed = [str(name.value) for name in limits.value.permitted_subtrees or []]
    assert allowed == ["desktop-walid-7.local", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
    assert limits.value.excluded_subtrees is None
    basic = identity.authority.extensions.get_extension_for_class(x509.BasicConstraints)
    assert basic.critical and basic.value.ca and basic.value.path_length == 0
    use = identity.authority.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert list(use) == [ExtendedKeyUsageOID.SERVER_AUTH]


def test_the_leaf_is_what_a_phone_asks_of_a_server_certificate(identity: Identity) -> None:
    chain, key = identity.leaf("192.168.1.20")
    leaf = x509.load_pem_x509_certificates(chain)[0]
    assert len(x509.load_pem_x509_certificates(chain)) == 2
    # iOS: at most 825 days, a name in the list of names, made for a server, signed with SHA-2.
    assert leaf.not_valid_after_utc - leaf.not_valid_before_utc <= datetime.timedelta(days=825)
    names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert names.get_values_for_type(x509.DNSName) == ["desktop-walid-7.local"]
    assert [str(address) for address in names.get_values_for_type(x509.IPAddress)] == ["192.168.1.20"]
    assert ExtendedKeyUsageOID.SERVER_AUTH in leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert isinstance(leaf.signature_hash_algorithm, hashes.SHA256)
    assert not leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert isinstance(key.curve, ec.SECP256R1)


def test_every_start_has_a_key_of_its_own(identity: Identity) -> None:
    first, second = identity.leaf("192.168.1.20")[1], identity.leaf("192.168.1.20")[1]
    assert first.private_numbers().private_value != second.private_numbers().private_value


def test_the_fingerprint_is_the_one_of_what_the_phone_installs(identity: Identity) -> None:
    import hashlib

    assert identity.fingerprint == hashlib.sha256(identity.certificate).hexdigest().upper()
    assert len(identity.fingerprint) == 64
    installed = x509.load_der_x509_certificate(identity.certificate)
    assert installed.subject == identity.root.subject
    assert installed.extensions.get_extension_for_class(x509.BasicConstraints).value.ca


# -- kept between starts ----------------------------------------------------------------------


def test_what_is_kept_makes_the_same_identity_again(identity: Identity) -> None:
    again = Identity.restore(identity.public, identity.secret)
    assert (again.door, again.fingerprint) == (identity.door, identity.fingerprint)
    handshake(again.context("10.0.0.5"), trusting(identity), "10.0.0.5")


def test_nothing_that_signs_is_among_what_goes_into_the_database(identity: Identity) -> None:
    written = "".join(identity.public.values())
    assert "PRIVATE KEY" not in written
    assert identity.secret not in written
    assert len(identity.secret) < 1000  # the credential store of Windows holds about 1280 characters


def test_a_key_that_belongs_to_another_certificate_is_refused(identity: Identity) -> None:
    other = Identity.create("another")
    with pytest.raises(IdentityError, match="does not belong"):
        Identity.restore(identity.public, other.secret)


@pytest.mark.parametrize("damaged", [{}, {"door": "d", "root": "x", "authority": "y"}])
def test_what_cannot_be_read_is_refused_and_not_guessed(identity: Identity, damaged: dict[str, str]) -> None:
    with pytest.raises(IdentityError):
        Identity.restore(damaged, identity.secret)
    with pytest.raises(IdentityError):
        Identity.restore(identity.public, "not a key")


@pytest.mark.parametrize(
    ("host", "name"),
    [
        ("DESKTOP-ABC123", "desktop-abc123.local"),
        ("walid.home.lan", "walid.local"),
        ("Ordinateur de Élise", "ordinateur-de-lise.local"),
        ("", "nexus-computer.local"),
        ("-_-", "nexus-computer.local"),
        ("a" * 80, "a" * 63 + ".local"),
    ],
)
def test_the_local_name_fits_in_a_certificate(host: str, name: str) -> None:
    assert local_name(host) == name
    x509.DNSName(name)
