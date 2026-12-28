"""“Send me notes.txt”: one file for the user's own phone, when that is all that is said."""

from dataclasses import replace

import pytest

from nexus.domain.language import Grammar
from nexus.domain.language.instant import plain
from nexus.domain.language.things import Context
from nexus.domain.language.types import Kind, Target, Verb
from tests.desk import Desk, states
from tests.test_natural import CATALOGUE
from tests.test_phone_parcels import paired

REPORT = Target(kind=Kind.PATH, id="C:\\Users\\me\\Documents\\report.pdf", label="report.pdf")
YOUTUBE = Target(kind=Kind.SITE, id="youtube", label="YouTube")


def read(said: str, *recent: Target, on_the_phone: bool = False) -> tuple[str, str | None, bool]:
    """The verb, the file, and whether the rules may act on it beside a model."""
    grammar = Grammar(replace(CATALOGUE, context=Context(recent=recent, on_the_phone=on_the_phone)))
    reading = grammar.read(said)
    if not reading.goals:
        return "", None, False
    goal = reading.goals[0]
    return goal.verb.value, goal.target.id if goal.target else None, plain(grammar, reading)


@pytest.mark.parametrize(
    "said",
    [
        "send notes.txt to my phone",
        "can you send notes.txt to my iPhone please?",
        "put notes.txt on my phone",
        "copy notes.txt to the phone",
        "envoie notes.txt sur mon téléphone",
        "envoie-moi notes.txt sur mon tel",
        "tu peux envoyer notes.txt à mon portable ?",
        "sift notes.txt l tilifoun dyali",
        "3afak sift liya notes.txt f tilifoun",
        "صيفط ليا notes.txt للتيليفون ديالي",
    ],
)
def test_a_file_that_is_named_goes_to_the_phone_that_is_named(said: str) -> None:
    assert read(said) == ("send", "notes.txt", True)


@pytest.mark.parametrize(
    "said",
    [
        "send me notes.txt",
        "give me notes.txt",
        "envoie-moi notes.txt",
        "donne-moi notes.txt",
        "3tini notes.txt",
        "sift liya notes.txt",
        "send notes.txt",
        "صيفط ليا notes.txt",
    ],
)
def test_on_the_phone_me_is_that_phone_and_at_the_desk_it_is_nobody_knows_whom(said: str) -> None:
    assert read(said, on_the_phone=True) == ("send", "notes.txt", True)
    assert read(said)[0] != "send"


@pytest.mark.parametrize(
    "said",
    [
        "send it to my phone",
        "send that file to my phone",
        "send the file to my phone",
        "envoie-le sur mon téléphone",
        "envoie ce fichier sur mon téléphone",
        "sifto l tilifoun dyali",
        "sift had lfichier l tilifoun",
    ],
)
def test_it_is_the_last_file_that_was_spoken_about(said: str) -> None:
    assert read(said, YOUTUBE, REPORT) == ("send", REPORT.id, True)
    assert read(said, YOUTUBE)[1] is None


@pytest.mark.parametrize(
    "said", ["send it to me", "send it", "send me the file", "siftha liya", "3tihali", "envoie-le moi"]
)
def test_it_on_the_phone(said: str) -> None:
    assert read(said, REPORT, on_the_phone=True) == ("send", REPORT.id, True)


@pytest.mark.parametrize(
    "said",
    [
        "send notes.txt to Karim",
        "send notes.txt to karim@example.com",
        "send notes.txt and cv.pdf to my phone",
        "send an email to my phone",
        "send my CV to my phone",
        "put it on",
        "open notes.txt on my phone",
        "copy it",
        "envoie notes.txt à Sara",
        "send the photos of last week to my phone",
        "don't send notes.txt to my phone",
    ],
)
def test_anything_more_or_anybody_else_is_not_for_this_rule(said: str) -> None:
    for on_the_phone in (False, True):
        verb, _, acts = read(said, REPORT, on_the_phone=on_the_phone)
        assert (verb, acts) != ("send", True), said


async def test_a_file_goes_to_the_phone_without_a_model(desk: Desk) -> None:
    nexus = desk.nexus
    phone = paired(nexus, "Walid's iPhone", "files")
    (desk.home / "Documents" / "notes.txt").write_text("tea")
    plan, said = await desk.ask("send notes.txt to my phone")
    assert states(plan) == [("phone.send", "done")] and desk.model.script == []
    assert said == "Done. notes.txt lies ready on Walid's iPhone. Save it there within half an hour."
    assert [offer.path.name for offer in nexus.phone.parcels.offers(phone["id"])] == ["notes.txt"]


async def test_no_phone_may_take_files_and_that_is_said(desk: Desk) -> None:
    paired(desk.nexus, "Walid's iPhone")
    (desk.home / "Documents" / "notes.txt").write_text("tea")
    plan, said = await desk.ask("send notes.txt to my phone")
    assert states(plan) == [("phone.send", "failed")]
    assert "It is allowed in Settings, under Phone." in said


async def test_it_is_what_a_model_has_just_found(desk: Desk) -> None:
    """“Open it” opened YouTube again, because the rules knew nothing of what the model had found since."""
    (desk.home / "Documents" / "cv.pdf").write_bytes(b"%PDF")
    await desk.ask("open youtube")
    desk.plays([("files.find", {"text": "cv"})], "It is in your documents: cv.pdf.")
    await desk.ask("could you see where I have put my cv?", go_on=True)
    desk.plays([("files.open", {"path": "Documents/cv.pdf"})], "It is open.")
    plan, _ = await desk.ask("open it", go_on=True)
    assert states(plan) == [("files.open", "done")] and desk.host.opened[-1].endswith("cv.pdf")
    # What the rules did last is again what “it” means to them, and what stands on its own never went to the model.
    await desk.ask("open github", go_on=True)
    await desk.ask("open it", go_on=True)
    assert desk.host.opened[-2:] == ["https://github.com/", "https://github.com/"]


def test_only_what_is_written_like_a_file_is_one() -> None:
    assert Verb.SEND.value == "send"
    assert read("send github.com to my phone")[0] != "send"
    assert read("send 3.5 to my phone")[0] != "send"
