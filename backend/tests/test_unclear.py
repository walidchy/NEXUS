"""What NEXUS says when it cannot act, and how a name of the user's own is told once and kept.

The grammar may give twelve reasons for leaving a part of a sentence alone. Each one reaches the user as a
sentence, in the three languages. A reason without words used to end the whole request with an error.
"""

import typing

import httpx
import pytest

from nexus.api.app import create_app
from nexus.application.say import PHRASES
from nexus.bootstrap import Nexus
from nexus.domain.language.types import Language, Reason
from tests.fakes import FakeHost


@pytest.mark.parametrize("reason", typing.get_args(Reason))
def test_every_reason_has_words_in_every_language(reason: str) -> None:
    said = PHRASES[f"unclear.{reason}"]
    assert len(said) == len(Language)
    for sentence in said:
        assert sentence.format(source="Chrome", detail="Calculator").strip()


async def tell(nexus: Nexus, text: str, chat: str | None = None) -> tuple[str, str, str]:
    """Say something. Returns the conversation, the first answer, and the last words once all is done."""
    reply = await nexus.operator.submit(text, chat)
    await nexus.operator.wait()
    done = nexus.operator.finished(str(reply.plan["id"])) if reply.plan else None
    return reply.conversation, reply.message["text"], done.reply if done else ""


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        ("open Calculator", "Calculator is not installed on this computer."),
        ("ouvre Calculator", "Calculator n'est pas installé sur cet ordinateur."),
        ("go there", "Where? No place has come up yet."),
        ("sir temma", "Fin? Mazal ma dkerti 7ta blassa."),
        ("play some music on Spotify", "Which song or artist should I play?"),
        ("mets de la musique sur Spotify", "Quelle chanson ou quel artiste je mets ?"),
        ("open my portfolio", "I don't know what your portfolio is yet."),
        ("ouvre mon portfolio", "Je ne sais pas encore ce qu'est ton portfolio."),
        ("7ell liya l-portfolio dyali", "Mazal ma 3reftch chno huwa l-portfolio dyalek."),
    ],
)
async def test_an_order_that_cannot_be_read_is_answered_not_dropped(nexus: Nexus, said: str, answer: str) -> None:
    _, first, _ = await tell(nexus, said)
    assert first.startswith(answer), first
    assert nexus.runner.active == []


async def test_a_name_of_the_users_own_is_asked_once_and_kept(nexus: Nexus, host: FakeHost) -> None:
    chat, first, _ = await tell(nexus, "Open my portfolio")
    assert "my portfolio is example.com" in first
    assert host.opened == []

    # The answer to the question is enough. It is remembered, and what was asked is done.
    _, _, done = await tell(nexus, "walidchyboub.com", chat)
    assert host.opened == ["https://walidchyboub.com"]
    assert "remember" in done.lower()
    assert nexus.memory.owned() == {"portfolio": "address:https://walidchyboub.com"}

    # From now on, in any conversation and in any of the three languages.
    for said in ("open my portfolio", "ouvre mon portfolio", "7ell liya l-portfolio dyali", "Open my portfolio"):
        host.opened.clear()
        await tell(nexus, said)
        assert host.opened == ["https://walidchyboub.com"], said


async def test_it_can_be_told_in_full_before_it_is_ever_asked(nexus: Nexus, host: FakeHost) -> None:
    _, _, done = await tell(nexus, "my portfolio is walidchyboub.com")
    assert done == "I will remember that."
    assert host.opened == []  # told, not asked to open
    await tell(nexus, "open my portfolio")
    assert host.opened == ["https://walidchyboub.com"]


@pytest.mark.parametrize(
    ("said", "name", "kept"),
    [
        ("mon portfolio est walidchyboub.com", "portfolio", "address:https://walidchyboub.com"),
        ("l-portfolio dyali huwa walidchyboub.com", "portfolio", "address:https://walidchyboub.com"),
        ("my blog is at https://example.org/blog", "blog", "address:https://example.org/blog"),
        ("my notes are in ~/Documents", "notes", "path:~/Documents"),
    ],
)
async def test_it_is_understood_in_three_languages(nexus: Nexus, said: str, name: str, kept: str) -> None:
    await tell(nexus, said)
    assert nexus.memory.owned() == {name: kept}


async def test_a_folder_of_the_users_own_opens_too(nexus: Nexus, host: FakeHost, home) -> None:
    await tell(nexus, "my notes are in ~/Documents")
    await tell(nexus, "open my notes")
    assert host.opened == [str(home / "Documents")]


async def test_a_new_answer_replaces_the_old_one(nexus: Nexus, host: FakeHost) -> None:
    await tell(nexus, "my portfolio is old.example.com")
    await tell(nexus, "my portfolio is walidchyboub.com")
    assert nexus.memory.owned() == {"portfolio": "address:https://walidchyboub.com"}
    await tell(nexus, "open my portfolio")
    assert host.opened == ["https://walidchyboub.com"]


@pytest.mark.parametrize("said", ["my name is Walid", "my favourite colour is blue", "my password is hunter2secret"])
async def test_only_what_can_be_opened_becomes_a_name(nexus: Nexus, said: str) -> None:
    """A sentence that names no page, folder or project is not a name. And a secret is never kept."""
    await tell(nexus, said)
    assert nexus.memory.owned() == {}
    assert not any("hunter2" in row["content"] for row in nexus.memory.recall("password", touch=False))


async def test_the_window_gets_an_answer_and_never_an_error(nexus: Nexus) -> None:
    """Through the door the window uses: a program that is not installed is said so, with a 200."""
    transport = httpx.ASGITransport(create_app(nexus, "t" * 43))
    headers = {"authorization": "Bearer " + "t" * 43}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5000", headers=headers) as client:
        for said in ("Open Calculator", "Open my portfolio", "go there", "play some music on Spotify"):
            answer = await client.post("/api/orders", json={"text": said})
            assert answer.status_code == 200, (said, answer.text)
            assert answer.json()["plan"] is None
            assert answer.json()["message"]["text"]


async def test_an_address_said_out_of_the_blue_teaches_nothing(nexus: Nexus, host: FakeHost) -> None:
    """Without a question before it, an address is only opened."""
    await tell(nexus, "walidchyboub.com")
    assert host.opened == ["https://walidchyboub.com"]
    assert nexus.memory.owned() == {}


async def test_the_answer_to_another_question_is_not_taken_for_this_one(nexus: Nexus, host: FakeHost) -> None:
    chat, _, _ = await tell(nexus, "open my portfolio")
    # A full sentence about another name does not answer the question about the portfolio.
    await tell(nexus, "my blog is example.org", chat)
    assert nexus.memory.owned() == {"blog": "address:https://example.org"}
    assert host.opened == []


async def test_a_very_long_order_is_quoted_by_its_beginning(nexus: Nexus) -> None:
    """All of it used to come back in the answer, two thousand letters of it, and would have been read aloud."""
    _, first, _ = await tell(nexus, "frobnicate " + "the blorp and " * 140)
    assert first.startswith("I don't know what to do with “frobnicate the blorp and")
    assert first.endswith("…”.")
    assert len(first) < 130


async def test_a_refusal_is_said_with_one_full_stop(nexus: Nexus) -> None:
    _, _, done = await tell(nexus, "open the folder ~/.ssh")
    assert done == "I could not finish this. This place can hold keys or private data."


async def test_an_order_is_kept_without_what_cannot_be_seen_in_it(nexus: Nexus) -> None:
    """Writing that is turned around shows “live” for “evil”. What NEXUS keeps and repeats is what was typed."""
    chat, first, _ = await tell(nexus, "\u202eevil\u202c frobnicate\u200b the\x00 blorp")
    assert first == "I don't know what to do with “evil frobnicate the blorp”."
    assert next(message["text"] for message in nexus.conversations.messages(chat)) == "evil frobnicate the blorp"
