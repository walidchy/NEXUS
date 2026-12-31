"""The mailbox, against a server that speaks IMAP and SMTP over TLS: what is asked of it, and what is never done to it."""

import re
from collections.abc import Iterator
from datetime import date, timedelta
from email import message_from_bytes, policy
from pathlib import Path

import pytest

from nexus.infrastructure.mailbox import Mailbox, MailboxError, Server, Wanted, WrongPassword, is_address, server_of
from tests.post import ADDRESS, PASSWORD, Kept, PostOffice, message

NEW = Wanted(unread=True, since=date.today() - timedelta(days=7))
# What may be sent to the server by a question. None of these changes anything there.
READS = re.compile(
    r"(?:CAPABILITY|LOGIN|LIST|EXAMINE|UID SEARCH|UID FETCH [\d,]+ \(UID FLAGS INTERNALDATE BODY\.PEEK|LOGOUT)"
)


@pytest.fixture(params=[False, True], ids=["plain", "gmail"])
def office(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[PostOffice]:
    office = PostOffice(tmp_path, gmail=request.param)
    yield office
    office.close()


def opened(office: PostOffice, password: str = PASSWORD) -> Mailbox:
    server = Server("Test", "localhost", "localhost", office.smtp_port, keeps_sent=office.gmail)
    return Mailbox(server, ADDRESS, password, office.trusted, office.imap_port)


def test_new_messages_come_with_who_what_and_their_first_words(office: PostOffice) -> None:
    office.receive("Old <old@example.com>", "Long ago", "Never opened.", days_ago=30)
    office.receive("Ahmed Alami <ahmed@example.com>", "Entretien de stage", "Bonjour Walid,\n\nJeudi à 10 h ?")
    office.receive("GitHub <noreply@github.com>", "Read already", "Nothing to do.", seen=True)
    office.receive('"Sara, HR" <sara@example.com>', "=?utf-8?b?2LPZhNin2YU=?=", "See the file.", file="offer.pdf")
    count, found = opened(office).look(NEW, 8)
    assert count == 2
    assert [(one.sender, one.address, one.subject) for one in found] == [
        ("Sara, HR", "sara@example.com", "سلام"),
        ("Ahmed Alami", "ahmed@example.com", "Entretien de stage"),
    ]
    assert found[1].text == "Bonjour Walid,\n\nJeudi à 10 h ?"
    assert (found[0].files, found[0].unread, found[0].to) == (("offer.pdf",), True, (ADDRESS,))
    assert found[0].at is not None
    assert opened(office).check() == 2


def test_nothing_that_is_asked_changes_the_mailbox(office: PostOffice) -> None:
    office.receive("Ahmed <ahmed@example.com>", "One", "Words.")
    box = opened(office)
    _, found = box.look(NEW, 5)
    box.look(Wanted(who="ahmed", words="words"), 5)
    assert box.read(found[0].folder, found[0].uid).text == "Words."
    assert office.said
    assert [line for line in office.said if not READS.match(line)] == []
    assert not office.folders["INBOX"][0].seen


def test_a_person_and_words_are_searched_for_in_all_of_them(office: PostOffice) -> None:
    office.receive("Ahmed Alami <ahmed@example.com>", "Lunch", "Tomorrow?", days_ago=90, seen=True)
    office.receive(
        "Ahmed Alami <ahmed@example.com>", "Stage à l'été", "Le stage commence en juillet.", days_ago=60, seen=True
    )
    office.receive("Sara <sara@example.com>", "Stage", "Another one.")
    box = opened(office)
    assert [one.subject for one in box.look(Wanted(who="Ahmed"), 9)[1]] == ["Stage à l'été", "Lunch"]
    assert [one.subject for one in box.look(Wanted(who="Ahmed", words="stage juillet"), 9)[1]] == ["Stage à l'été"]
    assert box.look(Wanted(who="Nobody"), 9) == (0, [])
    searched = [line for line in office.said if line.startswith("UID SEARCH")]
    if office.gmail:
        assert searched[1] == "UID SEARCH CHARSET UTF-8 X-GM-RAW <b'{from:(Ahmed) to:(Ahmed)} stage juillet'>"
    assert ('EXAMINE "[Gmail]/All Mail"' in office.said) == office.gmail


@pytest.mark.parametrize("wish", ['x" UID STORE 1 +FLAGS (\\Deleted)', "a\r\nA9 DELETE INBOX", "in:trash {", '"'])
def test_what_is_searched_for_cannot_be_a_command(office: PostOffice, wish: str) -> None:
    office.receive("Ahmed <ahmed@example.com>", "One", "Words.")
    opened(office).look(Wanted(who=wish, words=wish), 5)
    assert [line for line in office.said if not READS.match(line)] == []


def test_a_wrong_password_says_what_is_wanted(office: PostOffice) -> None:
    with pytest.raises(WrongPassword, match="did not take this address"):
        opened(office, "wrong").check()
    gmail = Mailbox(server_of("me@gmail.com"), "me@gmail.com", "x")
    assert "app password, which is made at myaccount.google.com/apppasswords" in str(gmail._refused())
    with pytest.raises(WrongPassword):
        opened(office, "wrong").send("a@example.com", "x", "y")
    assert office.posted == []


def test_what_is_sent_arrives_whole_and_is_found_among_the_sent_ones(office: PostOffice) -> None:
    office.receive("Ahmed <ahmed@example.com>", "Jeudi ?", "10 h ?")
    asked = opened(office).look(NEW, 1)[1][0]
    text = "Bonjour Ahmed,\n\nJeudi à 10 h, c'est noté.\n.\nWalid"
    assert opened(office).send("ahmed@example.com", "Re: Jeudi ?\nBcc: x@evil.com", text, "Walid", asked.message_id)
    [(to, raw)] = office.posted
    sent = message_from_bytes(raw, policy=policy.default)
    assert to == "ahmed@example.com"
    assert (sent["From"], sent["Subject"], sent["Bcc"]) == (f"Walid <{ADDRESS}>", "Re: Jeudi ? Bcc: x@evil.com", None)
    assert sent["In-Reply-To"] == asked.message_id
    assert sent.get_content().replace("\r\n", "\n").replace("\n..\n", "\n.\n").strip() == text
    assert len(office.folders[office.sent]) == 1, "once, whoever puts it there"
    greeting = next(line for line in office.said if line.upper().startswith("EHLO"))
    assert greeting.split()[1:] == ["[127.0.0.1]"], "the name of the computer is nobody's business"


def test_an_address_nobody_has_is_told_and_nothing_is_kept(office: PostOffice) -> None:
    office.unknown.add("nobody@example.com")
    with pytest.raises(MailboxError, match=r"knows no address nobody@example\.com"):
        opened(office).send("nobody@example.com", "Hello", "Anybody?")
    assert office.posted == [] == office.folders[office.sent]


def test_a_server_that_is_not_there_is_said_in_a_sentence(tmp_path: Path) -> None:
    with pytest.raises(MailboxError, match="localhost cannot be reached"):
        Mailbox(Server("Test", "localhost", "localhost", 1), ADDRESS, PASSWORD, None, 1).check()


def test_a_server_is_only_believed_with_a_certificate_that_is_known(office: PostOffice) -> None:
    with pytest.raises(MailboxError, match="cannot be reached"):
        Mailbox(Server("Test", "localhost", "localhost"), ADDRESS, PASSWORD, None, office.imap_port).check()
    assert office.said == [], "the password was not sent"


# -- what is read in a message --------------------------------------------------------------------

LETTER = """<html><head><style>p{color:red}</style></head><body><div style="display:none">Preheader \u200c\u200c\u00ad\u034f</div>
<p>Hello <b>Walid</b>,</p><p>Your invoice is ready:
<a href="https://click.example.com/ls/click?upn=u001.8Xx">see it</a></p><script>steal()</script></body></html>"""


def read(office: PostOffice, raw: bytes) -> str:
    from datetime import UTC, datetime

    office.folders["INBOX"].append(Kept(raw, datetime.now(UTC)))
    return opened(office).look(NEW, 1)[1][0].text


@pytest.fixture
def plain_office(tmp_path: Path) -> Iterator[PostOffice]:
    office = PostOffice(tmp_path)
    yield office
    office.close()


def test_a_message_of_pages_and_pictures_is_read_as_text(plain_office: PostOffice) -> None:
    raw = message("Shop <shop@example.com>", "Invoice", "x", html=LETTER)
    assert read(plain_office, raw) == "Preheader\nHello Walid,\nYour invoice is ready:\nsee it"


def test_long_links_and_the_message_it_answers_are_left_out(plain_office: PostOffice) -> None:
    link = "https://track.example.com/" + "a1B2" * 40
    older = "On Mon, 21 Dec 2026 at 10:00, Walid <walid@example.com> wrote:\n> Is Thursday fine?\n> Walid"
    text = f"Thursday is fine.\nDetails: {link}\n\n{older}"
    assert read(plain_office, message("Sara <s@example.com>", "Re: x", text)) == (
        "Thursday is fine.\nDetails: [track.example.com]"
    )


@pytest.mark.parametrize(
    "raw",
    [
        b"From: x@example.com\r\nSubject: =?utf-8?q?broken=ZZ?=\r\nContent-Type: text/plain; charset=nonsense\r\n\r\nWords",
        b"From: Someone <someone@example.com\r\nSubject: \xff\xfe\r\nContent-Type: text/plain\r\n\r\nWords",
        b"Subject: nobody sent it\r\nDate: not a date\r\n\r\nWords",
        b'From: x@example.com\r\nContent-Type: multipart/mixed; boundary="no such line"\r\n\r\nWords',
        b"From: x@example.com\r\nContent-Transfer-Encoding: base64\r\nContent-Type: text/plain\r\n\r\nV29yZ*M",
    ],
)
def test_a_message_that_is_written_wrongly_is_still_shown(plain_office: PostOffice, raw: bytes) -> None:
    read(plain_office, raw)
    count, found = opened(plain_office).look(NEW, 5)
    assert count == 1 == len(found)


def test_a_name_that_turns_the_writing_around_is_shown_as_it_is(plain_office: PostOffice) -> None:
    plain_office.receive("Bank \u202eknaB <a@evil.example>", "Pay\u202e now", "x")
    found = opened(plain_office).look(NEW, 1)[1][0]
    assert (found.sender, found.subject) == ("Bank knaB", "Pay now")


# -- where the mail of an address is ----------------------------------------------------------------


def test_the_server_is_known_by_the_address() -> None:
    assert server_of("me@gmail.com").imap == "imap.gmail.com"
    assert server_of("Me@GoogleMail.com").name == "Gmail"
    assert (server_of("me@icloud.com").smtp, server_of("me@icloud.com").smtp_port) == ("smtp.mail.me.com", 587)
    assert server_of("me@yahoo.fr").name == "Yahoo Mail"
    own = server_of("me@example.org", " imaps://IMAP.example.org/ ")
    assert (own.imap, own.smtp, own.smtp_port) == ("imap.example.org", "smtp.example.org", 465)


@pytest.mark.parametrize(
    ("address", "named", "why"),
    [
        ("me@hotmail.fr", "", "Microsoft lets no other program"),
        ("me@example.org", "", "Write it below, such as imap.example.org"),
        ("me@example.org", "not a server", "is not the name of a server"),
        ("me@example.org", "localhost", "is not the name of a server"),
        ("walid", "", "is not an e-mail address"),
    ],
)
def test_what_cannot_be_a_mailbox_says_why(address: str, named: str, why: str) -> None:
    with pytest.raises(MailboxError, match=why):
        server_of(address, named)


@pytest.mark.parametrize(
    ("text", "fine"),
    [
        *(("ahmed@example.com", True), ("a.b+c@mail.example.co.uk", True), ("Ahmed", False), ("a@b", False)),
        *(("a@example.com, b@example.com", False), ("a@example.com?bcc=x@y.z", False), ("<a@example.com>", False)),
    ],
)
def test_one_address_is_told_from_everything_else(text: str, fine: bool) -> None:
    assert is_address(text) is fine
