"""A post office for the tests: as much IMAP and SMTP as NEXUS speaks, over TLS, with every command written down."""

import base64
import contextlib
import re
import shlex
import socketserver
import ssl
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ADDRESS, PASSWORD = "walid@example.com", "abcdefghijklmnop"


@dataclass
class Kept:
    raw: bytes
    arrived: datetime
    seen: bool = False


def message(sender: str, subject: str, text: str, *, to: str = ADDRESS, html: str = "", file: str = "") -> bytes:
    made = EmailMessage()
    made["From"], made["To"], made["Subject"] = sender, to, subject
    made["Date"], made["Message-ID"] = format_datetime(datetime.now(UTC)), make_msgid(domain="example.com")
    made.set_content(text)
    if html:
        made.add_alternative(html, subtype="html")
    if file:
        made.add_attachment(b"%PDF-1.7", maintype="application", subtype="pdf", filename=file)
    return bytes(made)


@dataclass
class PostOffice:
    """`gmail` answers with the folders and the search of Gmail. `keeps_sent` puts what is sent among the sent ones."""

    folder: Path
    gmail: bool = False
    folders: dict[str, list[Kept]] = field(default_factory=dict)
    said: list[str] = field(default_factory=list)
    posted: list[tuple[str, bytes]] = field(default_factory=list)
    unknown: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.sent = "[Gmail]/Sent Mail" if self.gmail else "Sent Messages"
        self.marks = {self.sent: "\\Sent", **({"[Gmail]/All Mail": "\\All"} if self.gmail else {})}
        self.folders = {"INBOX": [], **{name: [] for name in self.marks}}
        certificate, key = _certificate(self.folder)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        self.trusted = ssl.create_default_context(cafile=str(certificate))
        self._servers = [_server(self, context, _Imap), _server(self, context, _Smtp)]
        self.imap_port, self.smtp_port = (server.server_address[1] for server in self._servers)

    def close(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()

    def receive(
        self, sender: str, subject: str, text: str, *, days_ago: float = 0, seen: bool = False, **more: str
    ) -> int:
        """Put a message in the inbox, and among all of them where there is such a folder. Returns its number."""
        kept = Kept(message(sender, subject, text, **more), datetime.now(UTC) - timedelta(days=days_ago), seen)
        self.folders["INBOX"].append(kept)
        if self.gmail:
            self.folders["[Gmail]/All Mail"].append(kept)
        return len(self.folders["INBOX"])


def _server(office: PostOffice, context: ssl.SSLContext, handler: type["_Line"]) -> socketserver.ThreadingTCPServer:
    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = allow_reuse_address = True

        def finish_request(self, request: Any, client_address: Any) -> None:
            with contextlib.suppress(OSError):
                handler(context.wrap_socket(request, server_side=True), client_address, self, office)

    server = Server(("127.0.0.1", 0), handler)  # type: ignore[arg-type]
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    return server


class _Line(socketserver.StreamRequestHandler):
    def __init__(self, request: Any, client_address: Any, server: Any, office: PostOffice) -> None:
        self.office = office
        super().__init__(request, client_address, server)

    def say(self, text: str | bytes) -> None:
        self.wfile.write((text if isinstance(text, bytes) else text.encode()) + b"\r\n")
        self.wfile.flush()


class _Imap(_Line):
    def handle(self) -> None:
        self.box: list[Kept] = []
        self.say("* OK ready")
        while line := self.rfile.readline():
            text, literal = line.rstrip(b"\r\n").decode(), None
            if size := re.search(r"\{(\d+)\}$", text):
                self.say("+ go on")
                literal = self.rfile.read(int(size[1]))
                text = text[: size.start()].rstrip()
                self.rfile.readline()
            tag, _, rest = text.partition(" ")
            self.office.said.append(re.sub(r"(LOGIN \S+) .*", r"\1 …", rest) + (f" <{literal!r}>" if literal else ""))
            if self.obey(tag, rest, literal):
                return

    def obey(self, tag: str, rest: str, literal: bytes | None) -> bool:
        name, _, more = rest.partition(" ")
        match name.upper():
            case "CAPABILITY":
                self.say("* CAPABILITY IMAP4rev1 UIDPLUS" + (" X-GM-EXT-1" if self.office.gmail else ""))
            case "LOGIN":
                user, password = shlex.split(more)
                if (user, password) != (ADDRESS, PASSWORD):
                    self.say(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials (Failure)")
                    return False
            case "LIST":
                self.say('* LIST (\\HasNoChildren) "/" "INBOX"')
                for folder, mark in self.office.marks.items():
                    self.say(f'* LIST (\\HasNoChildren {mark}) "/" "{folder}"')
            case "SELECT" | "EXAMINE":
                self.box = self.office.folders[shlex.split(more)[0]]
                self.say(f"* {len(self.box)} EXISTS")
            case "UID":
                self.uid(more, literal)
            case "FETCH":
                self.senders(more)
            case "APPEND":
                assert literal is not None
                self.office.folders[shlex.split(more)[0]].append(Kept(literal, datetime.now(UTC), True))
            case "LOGOUT":
                self.say("* BYE")
        self.say(f"{tag} OK done")
        return name.upper() == "LOGOUT"

    def senders(self, asked: str) -> None:
        """What stands behind “From:” in the messages from one place to another."""
        first, _, last = asked.split(" ")[0].partition(":")
        for number in range(int(first), int(last) + 1):
            head = self.box[number - 1].raw.partition(b"\n\n")[0].splitlines()
            line = next((row for row in head if row.lower().startswith(b"from:")), b"") + b"\r\n\r\n"
            about = f"* {number} FETCH (BODY[HEADER.FIELDS (FROM)] {{{len(line)}}}\r\n"
            self.say(about.encode() + line + b")")

    def uid(self, asked: str, literal: bytes | None) -> None:
        name, _, more = asked.partition(" ")
        if name.upper() == "SEARCH":
            said = shlex.split(more) + ([literal.decode()] if literal is not None else [])
            found = [str(uid) for uid, kept in enumerate(self.box, 1) if self.fits(kept, list(said))]
            self.say(" ".join(["* SEARCH", *found]))
            return
        numbers, most = more.split(" ")[0].split(","), int(re.search(r"<0\.(\d+)>", more)[1])  # type: ignore[index]
        for number in map(int, numbers):
            if number > len(self.box):
                continue
            kept, flags = self.box[number - 1], "\\Seen" if self.box[number - 1].seen else ""
            raw, arrived = kept.raw[:most], f"{kept.arrived:%d-%b-%Y %H:%M:%S} +0000"
            head = f'* {number} FETCH (UID {number} INTERNALDATE "{arrived}" BODY[]<0> {{{len(raw)}}}\r\n'
            self.say(head.encode() + raw + f" FLAGS ({flags}))".encode())

    def fits(self, kept: Kept, said: list[str]) -> bool:
        text = kept.raw.decode(errors="replace").casefold()
        head = text.partition("\n\n")[0]

        def line(name: str) -> str:
            return next((row for row in head.splitlines() if row.startswith(f"{name}:")), "")

        while said:
            match said.pop(0).upper():
                case "UNSEEN" if kept.seen:
                    return False
                case "SINCE" if kept.arrived.date() < datetime.strptime(said.pop(0), "%d-%b-%Y").date():
                    return False
                case "CHARSET":
                    said.pop(0)
                case "HEADER":
                    if said.pop(1).casefold() not in line(said.pop(0).casefold()):
                        return False
                case "FROM" | "TO" as whose:
                    if said.pop(0).casefold() not in line(whose.casefold()):
                        return False
                case "TEXT":
                    if said.pop(0).casefold() not in text:
                        return False
                case "X-GM-RAW":
                    return self.fits_gmail(kept, said.pop(0), line("from") + line("to"), text)
        return True

    @staticmethod
    def fits_gmail(kept: Kept, query: str, people: str, text: str) -> bool:
        if "is:unread" in query and kept.seen:
            return False
        if (after := re.search(r"after:(\S+)", query)) and f"{kept.arrived:%Y/%m/%d}" < after[1]:
            return False
        if (who := re.search(r"\{from:\((.*?)\)", query)) and who[1].casefold() not in people:
            return False
        rest = re.sub(r"\{.*?\}|\S+:\S+", " ", query).casefold().split()
        return all(word in text for word in rest)


class _Smtp(_Line):
    def handle(self) -> None:
        self.say("220 ready")
        to, signed_in = "", False
        while line := self.rfile.readline():
            text = line.decode().strip()
            name = text.split(" ")[0].upper()
            self.office.said.append(text if name != "AUTH" else "AUTH …")
            if name == "EHLO":
                self.say("250-localhost\r\n250 AUTH PLAIN")
            elif name == "AUTH":
                signed_in = base64.b64decode(text.split(" ")[2]) == f"\0{ADDRESS}\0{PASSWORD}".encode()
                self.say("235 welcome" if signed_in else "535 5.7.8 Username and Password not accepted")
            elif name == "RCPT":
                to = text.partition("<")[2].partition(">")[0]
                self.say("550 5.1.1 no such address" if to in self.office.unknown else "250 fine")
            elif name == "DATA":
                self.say("354 go on")
                self.take(to)
                self.say("250 taken")
            elif name == "QUIT":
                self.say("221 bye")
                return
            else:
                self.say("250 fine")

    def take(self, to: str) -> None:
        lines = []
        while (line := self.rfile.readline()) != b".\r\n":
            lines.append(line)
        self.office.posted.append((to, b"".join(lines)))
        if self.office.gmail:
            self.office.folders[self.office.sent].append(Kept(b"".join(lines), datetime.now(UTC), True))


def _certificate(folder: Path) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    today = datetime.now(UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(today - timedelta(days=1))
        .not_valid_after(today + timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    certificate, secret = folder / "post.pem", folder / "post.key"
    certificate.write_bytes(made.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return certificate, secret
