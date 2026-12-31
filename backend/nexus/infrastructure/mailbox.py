"""The user's own mailbox: read over IMAP and written from over SMTP, when somebody asks and never in between.

It is opened to be read only, and a message is looked at without being marked as read. Nothing is kept: a connection
lasts for one question. Everything here blocks, so it is called from a thread.
"""

import contextlib
import imaplib
import re
import smtplib
import ssl
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, localtime, make_msgid, parsedate_to_datetime
from urllib.parse import urlsplit

import certifi

from nexus.domain.language.text import plain
from nexus.infrastructure.web import readable

_SECONDS = 15.0
# How NEXUS greets a server that takes a message. Left to itself, Python looks up the name of the computer, which is
# nobody's business, and for which a Mac asks the network for half a minute.
_NOBODY = "[127.0.0.1]"
# The beginning of a message, for a list of them: its sender, its subject and its first words are all in there.
_HEAD, _WHOLE = 24_000, 6_000_000
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class MailboxError(Exception):
    """The mailbox could not be used. The message is written for the user."""


class WrongPassword(MailboxError):
    pass


@dataclass(frozen=True, slots=True)
class Server:
    """Where the mail of an address lives. Both ends are always reached over TLS."""

    name: str
    imap: str
    smtp: str
    # On 465 the connection is closed to others from its first byte, on 587 it becomes so before anything is said.
    smtp_port: int = 465
    # Where a password for one application is made, for the services that want one.
    made_at: str = ""
    # A copy of what is sent is put among the sent messages by the service itself.
    keeps_sent: bool = False


_GMAIL = Server(
    "Gmail", "imap.gmail.com", "smtp.gmail.com", made_at="https://myaccount.google.com/apppasswords", keeps_sent=True
)
_ICLOUD = Server("iCloud Mail", "imap.mail.me.com", "smtp.mail.me.com", 587, "https://account.apple.com")
_YAHOO = Server(
    "Yahoo Mail", "imap.mail.yahoo.com", "smtp.mail.yahoo.com", made_at="https://login.yahoo.com/account/security"
)
_KNOWN = {
    **dict.fromkeys(("gmail.com", "googlemail.com"), _GMAIL),
    **dict.fromkeys(("icloud.com", "me.com", "mac.com"), _ICLOUD),
}
_OF_YAHOO = re.compile(r"^(?:yahoo\.[a-z.]{2,6}|ymail\.com|rocketmail\.com)$")
# Microsoft takes no password from another program since September 2024.
_OF_MICROSOFT = re.compile(r"^(?:outlook|hotmail|live|msn)\.[a-z.]{2,6}$")
_ADDRESS = re.compile(r"[^@\s,;:?&<>()\[\]\\\"]+@[^@\s,;:?&<>()\[\]\\\"]+\.[^@\s,;:?&<>()\[\]\\\".]+")


def is_address(text: str) -> bool:
    return bool(_ADDRESS.fullmatch(text))


def server_of(address: str, named: str = "") -> Server:
    """The servers behind an address. `named` is the one the user gave, for an address that does not say it."""
    if not is_address(address):
        raise MailboxError(f"“{address}” is not an e-mail address.")
    domain = address.rpartition("@")[2].casefold()
    if named.strip():
        host = _host(named)
        return Server(host, host, re.sub(r"^imap\b", "smtp", host))
    if known := _KNOWN.get(domain):
        return known
    if _OF_YAHOO.match(domain):
        return _YAHOO
    if _OF_MICROSOFT.match(domain):
        raise MailboxError(
            "Microsoft lets no other program read an Outlook or Hotmail mailbox with a password. "
            "Gmail, iCloud, Yahoo and most others work."
        )
    raise MailboxError(f"NEXUS does not know the mail server of {domain}. Write it below, such as imap.{domain}.")


def _host(named: str) -> str:
    named = named.strip()
    host = (urlsplit(named if "//" in named else f"//{named}").hostname or "").casefold()
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
        raise MailboxError(f"“{named}” is not the name of a server, such as imap.example.com.")
    return host


@dataclass(frozen=True, slots=True)
class Letter:
    """One message. `text` is its beginning, or all that was asked for."""

    folder: str
    uid: int
    sender: str
    address: str
    to: tuple[str, ...]
    subject: str
    at: datetime | None
    unread: bool
    text: str = ""
    files: tuple[str, ...] = ()
    message_id: str = ""


@dataclass(frozen=True, slots=True)
class Wanted:
    """Which messages. Everything that is left out says nothing."""

    unread: bool = False
    since: date | None = None
    # Whoever sent it, or was sent it, and words that are in it.
    who: str = ""
    words: str = ""


@dataclass(slots=True)
class Mailbox:
    server: Server
    address: str
    password: str = field(repr=False)
    context: ssl.SSLContext | None = None
    imap_port: int = 993

    # -- reading ------------------------------------------------------------------------------

    def look(self, wanted: Wanted, most: int) -> tuple[int, list[Letter]]:
        """How many there are, and the newest of them with their first words."""
        with self._open() as box:
            everywhere = bool(wanted.who or wanted.words)
            folder = (_special(box, "All") if everywhere else None) or "INBOX"
            _enter(box, folder)
            found = _searched(box, wanted)
            newest = sorted(found)[-most:]
            letters = _fetched(box, folder, newest, _HEAD) if newest else []
        return len(found), sorted(letters, key=lambda letter: letter.uid, reverse=True)

    def read(self, folder: str, uid: int) -> Letter:
        with self._open() as box:
            _enter(box, folder)
            found = _fetched(box, folder, [uid], _WHOLE)
        if not found:
            raise MailboxError("This message is not in the mailbox any more.")
        return found[0]

    def writers(self, most: int = 200) -> list[tuple[str, str]]:
        """Who has written lately, the last one first: the name and the address of each, once."""
        with self._open() as box:
            count = _enter(box, "INBOX")
            if not count:
                return []
            newest = f"{max(1, count - most + 1)}:{count}"
            answer, parts = box.fetch(newest, "(BODY.PEEK[HEADER.FIELDS (FROM)])")
            if answer != "OK":
                raise MailboxError("The messages could not be read.")
        found: dict[str, tuple[str, str]] = {}
        for part in reversed(parts):
            if isinstance(part, tuple):
                for name, address in _people(_header(_message(part[1]), "From")):
                    found.setdefault(address.casefold(), (name or address, address))
        return list(found.values())

    def check(self) -> int:
        """Whether the address and the password open it. Returns how many messages of the last week are unread."""
        return self.look(Wanted(unread=True, since=date.today() - timedelta(days=7)), 1)[0]

    # -- writing ------------------------------------------------------------------------------

    def send(self, to: str, subject: str, text: str, name: str = "", answers: str = "") -> bool:
        """Send one message to one address. Returns whether it was found among the sent ones afterwards."""
        message = EmailMessage(policy=policy.SMTP)
        message["From"] = formataddr((name, self.address))
        message["To"] = to
        message["Subject"] = " ".join(subject.split())
        message["Date"] = localtime()
        message["Message-ID"] = make_msgid(domain=self.address.rpartition("@")[2])
        if re.fullmatch(r"<[^<>\s]+>", answers):
            message["In-Reply-To"] = message["References"] = answers
        message.set_content(text.strip() + "\n")
        self._hand_over(message)
        try:
            return self._sent(message)
        except MailboxError:
            return False

    def _hand_over(self, message: EmailMessage) -> None:
        host, port, context = self.server.smtp, self.server.smtp_port, self.context or verified()
        try:
            with (
                smtplib.SMTP_SSL(host, port, _NOBODY, timeout=_SECONDS, context=context)
                if port != 587
                else smtplib.SMTP(host, port, _NOBODY, timeout=_SECONDS)
            ) as post:
                if port == 587:
                    post.starttls(context=context)
                post.login(self.address, self.password)
                post.send_message(message)
        except smtplib.SMTPAuthenticationError as error:
            raise self._refused() from error
        except smtplib.SMTPRecipientsRefused as error:
            raise MailboxError(f"{self.server.name} knows no address {message['To']}. Nothing was sent.") from error
        except smtplib.SMTPException as error:
            raise MailboxError(f"{self.server.name} did not take the message, so it was not sent.") from error
        except (OSError, ValueError) as error:
            raise MailboxError(f"{host} cannot be reached, so nothing was sent.") from error

    def _sent(self, message: EmailMessage) -> bool:
        """Look for it among the sent messages, and put it there when the service leaves that to whoever sends."""
        with self._open() as box:
            folder = _special(box, "Sent")
            if folder is None:
                return False
            for wait in (0.0, 1.0, 2.0):
                time.sleep(wait)
                _enter(box, folder)
                if _uids(box, "HEADER", "Message-ID", _quoted(str(message["Message-ID"]))):
                    return True
                if not self.server.keeps_sent:
                    break
            if self.server.keeps_sent:
                return False
            answer, _ = box.append(folder, "(\\Seen)", imaplib.Time2Internaldate(time.time()), bytes(message))
            return answer == "OK"

    # -- the connection -----------------------------------------------------------------------

    @contextlib.contextmanager
    def _open(self) -> Iterator[imaplib.IMAP4_SSL]:
        host = self.server.imap
        try:
            box = imaplib.IMAP4_SSL(host, self.imap_port, ssl_context=self.context or verified(), timeout=_SECONDS)
        except (OSError, imaplib.IMAP4.error) as error:
            raise MailboxError(f"{host} cannot be reached.") from error
        try:
            self._sign_in(box)
            yield box
        except (OSError, imaplib.IMAP4.abort) as error:
            raise MailboxError(f"{host} broke off in the middle.") from error
        except imaplib.IMAP4.error as error:
            raise MailboxError(f"{self.server.name} did not understand the question.") from error
        finally:
            with contextlib.suppress(OSError, imaplib.IMAP4.error):
                box.logout()

    def _sign_in(self, box: imaplib.IMAP4_SSL) -> None:
        # iCloud wants what stands before the sign @ for some addresses, and all of it for others.
        names = [self.address, *([self.address.partition("@")[0]] if self.server is _ICLOUD else [])]
        for name in names:
            try:
                box.login(name, self.password)
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error:
                continue
            return
        raise self._refused()

    def _refused(self) -> WrongPassword:
        if self.server.made_at:
            return WrongPassword(
                f"{self.server.name} did not take it. It wants an app password, which is made at "
                f"{self.server.made_at.removeprefix('https://')}, and not the password of the account."
            )
        return WrongPassword(f"{self.server.name} did not take this address with this password.")


def verified() -> ssl.SSLContext:
    """The authorities this system trusts, with those every browser does: Windows fetches some only when asked."""
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


# -- asking the server ---------------------------------------------------------------------------


def _quoted(text: str) -> str:
    return '"' + re.sub(r"[\r\n\0]", " ", text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _enter(box: imaplib.IMAP4_SSL, folder: str) -> int:
    """Open a folder to look into it. Nothing in it can be changed this way. Returns how many messages it holds."""
    answer, count = box.select(folder, readonly=True)
    if answer != "OK":
        raise MailboxError("This folder cannot be opened.")
    return int(count[0] or 0) if count and isinstance(count[0], bytes) else 0


_LISTED = re.compile(rb'^\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$')


def _special(box: imaplib.IMAP4_SSL, kind: str) -> str | None:
    """The folder the server marks as the one for `Sent` or for `All` messages, under whatever name."""
    answer, lines = box.list()
    if answer != "OK":
        return None
    for line in lines:
        found = _LISTED.match(line) if isinstance(line, bytes) else None
        if found and f"\\{kind}".encode() in found["flags"].split():
            return found["name"].decode("ascii", errors="replace")
    return None


def _uids(box: imaplib.IMAP4_SSL, *said: str, last: str | None = None) -> set[int]:
    """Search. What the user wrote goes last and apart from the rest, so no sign in it can mean anything."""
    if last is not None:
        said = ("CHARSET", "UTF-8", *said)
        box.literal = last.encode()  # type: ignore[assignment]
    answer, found = box.uid("SEARCH", *said)
    if answer != "OK":
        raise MailboxError("The mailbox did not understand what to look for.")
    return {int(number) for part in found if part for number in part.split()}


def _searched(box: imaplib.IMAP4_SSL, wanted: Wanted) -> set[int]:
    who, words = " ".join(wanted.who.split()), wanted.words.split()[:8]
    if "X-GM-EXT-1" in box.capabilities:
        # Gmail sorts its own inbox: what is written to somebody, and beside it the offers and the social networks.
        said = [
            "is:unread category:primary" if wanted.unread else "",
            f"after:{wanted.since:%Y/%m/%d}" if wanted.since else "",
            f"{{from:({_bare(who)}) to:({_bare(who)})}}" if _bare(who) else "",
            _bare(" ".join(words)),
        ]
        text = " ".join(part for part in said if part)
        return _uids(box, "X-GM-RAW", last=text) if text else _uids(box, "ALL")
    found = _uids(box, *(["UNSEEN"] if wanted.unread else []), *_since(wanted.since), "ALL")
    if who and found:
        found &= _uids(box, "FROM", last=who) | _uids(box, "TO", last=who)
    for word in words if found else ():
        found &= _uids(box, "TEXT", last=word)
    return found


def _bare(text: str) -> str:
    """Words without the signs that have a meaning in a search of Gmail."""
    return " ".join(re.sub(r"[^\w@.+'-]+", " ", text).split()).strip("-")


def _since(day: date | None) -> list[str]:
    return ["SINCE", f"{day.day}-{_MONTHS[day.month - 1]}-{day.year}"] if day else []


def _fetched(box: imaplib.IMAP4_SSL, folder: str, uids: Sequence[int], most: int) -> list[Letter]:
    answer, parts = box.uid("FETCH", ",".join(map(str, uids)), f"(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{most}>)")
    if answer != "OK":
        raise MailboxError("The messages could not be read.")
    # Each message comes as what stands before its text, the text, and what stands after it.
    raw: list[tuple[bytes, bytes]] = []
    for part in parts:
        if isinstance(part, tuple):
            raw.append((part[0], part[1]))
        elif isinstance(part, bytes) and raw:
            raw[-1] = (raw[-1][0] + b" " + part, raw[-1][1])
    letters = [_letter(folder, about.decode("ascii", errors="replace"), text) for about, text in raw]
    return [letter for letter in letters if letter is not None]


# -- one message -------------------------------------------------------------------------------


def _letter(folder: str, about: str, raw: bytes) -> Letter | None:
    uid = re.search(r"\bUID (\d+)", about)
    if uid is None:
        return None
    flags = re.search(r"FLAGS \(([^)]*)\)", about)
    message = _message(raw)
    names = _people(_header(message, "From"))
    sender, address = names[0] if names else ("", "")
    arrived = re.search(r'INTERNALDATE "([^"]+)"', about)
    return Letter(
        folder=folder,
        uid=int(uid[1]),
        sender=sender or address,
        address=address,
        to=tuple(found for _, found in _people(_header(message, "To"))),
        subject=_header(message, "Subject"),
        at=_moment(arrived[1] if arrived else "", _header(message, "Date")),
        unread=flags is None or "\\Seen" not in flags[1].split(),
        text=text_of(message),
        files=tuple(
            plain(name)
            for part in message.walk()
            if (name := _name_of(part)) and part.get_content_maintype() != "multipart"
        ),
        message_id=_header(message, "Message-ID"),
    )


def _message(raw: bytes) -> EmailMessage:
    message = message_from_bytes(raw, policy=policy.default)
    assert isinstance(message, EmailMessage)
    return message


def _header(message: EmailMessage, name: str) -> str:
    """A line of the envelope in readable words. Some are written so wrongly that the library gives up on them."""
    try:
        value = str(message[name] or "")
    except Exception:
        found = next((str(value) for key, value in message.raw_items() if key.casefold() == name.casefold()), "")
        value = found
    return plain(" ".join(value.split()))


def _name_of(part: object) -> str:
    try:
        return part.get_filename() or ""  # type: ignore[attr-defined]
    except Exception:
        return ""


def _people(header: str) -> list[tuple[str, str]]:
    return [(name.strip().strip("\"'"), found) for name, found in getaddresses([header]) if "@" in found]


def _moment(arrived: str, written: str) -> datetime | None:
    """When it came, as the server noted it, or else when it says it was written."""
    try:
        return datetime.strptime(arrived.strip(), "%d-%b-%Y %H:%M:%S %z")
    except ValueError:
        pass
    try:
        found = parsedate_to_datetime(written)
    except (TypeError, ValueError, IndexError):
        return None
    return found if found.tzinfo else found.replace(tzinfo=UTC)


# Signs that take no room, which newsletters use to push the text behind the first line out of sight.
_UNSEEN = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2060-\u2064\ufeff]")
_LONG_LINK = re.compile(r"<?https?://[^\s<>\"')\]]{60,}>?")
# Where the message that is answered begins, in the mail programs people use.
_OLDER = re.compile(
    r"^(?:>.*|-{2,} ?(?:original message|message d'origine|forwarded message|message transf[ée]r[ée]).*|_{20,}"
    r"|on .{6,200} wrote ?:|le .{6,200} a [ée]crit ?:|في .{6,200} كتب.*)$",
    re.IGNORECASE,
)


def text_of(message: EmailMessage) -> str:
    """What a person would read in it: no markup, no addresses that go on for lines, and not the message it answers."""
    chosen = ""
    for kind in ("plain", "html"):
        try:
            part = message.get_body(preferencelist=(kind,))
        except Exception:
            part = None
        if part is None:
            continue
        found = _content(part)
        text = _tidy(readable(found)[1] if kind == "html" else found)
        if len(text) > len(chosen) and (not chosen or len(chosen) < 40):
            chosen = text
    return chosen


def _content(part: object) -> str:
    raw = part.get_payload(decode=True) or b""  # type: ignore[attr-defined]
    charset = part.get_content_charset() or "utf-8"  # type: ignore[attr-defined]
    try:
        return str(raw.decode(charset, errors="replace"))
    except LookupError:
        return str(raw.decode("utf-8", errors="replace"))


def _tidy(text: str) -> str:
    lines: list[str] = []
    text = _LONG_LINK.sub(lambda link: f"[{urlsplit(link[0].strip('<>')).hostname}]", _UNSEEN.sub("", text))
    for line in text.replace("\r\n", "\n").split("\n"):
        line = " ".join(line.split())
        if _OLDER.match(line) and any(lines):
            break
        if line or (lines and lines[-1]):
            lines.append(line)
    return plain("\n".join(lines).strip())
