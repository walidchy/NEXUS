"""What a model asks of the mailbox, put right by what the mailbox knows.

A small model looked through the new e-mails where the user had asked about Sara's, and told what Ahmed wanted as if it were
hers. Another time it wrote to “Ahmed”, read that this is no address, and asked the user for one. The mailbox knows who
wrote, so a name is looked up there. Nothing goes out by that: the user sees the address, the subject and every word first.
"""

import re
from typing import Any

from nexus.application.day import Day
from nexus.domain.language import today
from nexus.domain.language.text import fold, keys
from nexus.infrastructure.mailbox import Letter, is_address

_ANSWERS = frozenset(
    word
    for word in keys(
        "answer answers reply replies respond reponds repond repondre repondez reponse jaweb jawb jawbo jawbha jawabo rdd redd"
        " reddlih rddlih rddliha"
    )
)
# Who is meant is the one whose e-mail was just read.
_THAT_ONE = frozenset(
    {"", "him", "her", "them", "he", "she", "it", "sender", "the sender", "lui", "elle", "eux", "leur"}
)
_THAT_ONE |= {"il", "lih", "liha", "lihom", "howa", "hiya", "same", "the same person"}
# No person writes from there.
_A_MACHINE = re.compile(r"(?i)no-?_?reply|donotreply|notif|newsletter|mailer|bounce|updates?@|alerts?@")
_REPLIED = re.compile(r"(?i)^(?:re|ré|aw|sv|رد)\s*:")


async def about_somebody(day: Day, arguments: dict[str, Any], request: str) -> dict[str, Any]:
    """A look into the mailbox, with the name of whoever wrote and is named in the request."""
    if any(str(arguments.get(key) or "").strip() for key in ("who", "words")):
        return arguments
    who = named(request, await day.writers())
    return {**arguments, "who": who} if who else arguments


def named(request: str, writers: list[tuple[str, str]]) -> str:
    """As much of a writer's name as the user said: “est-ce que Sara m'a écrit” is about Sara Bennani."""
    said = {key for key in keys(request) if len(key) > 2 and key not in today.VOCABULARY}
    found: list[tuple[int, str]] = []
    for name, address in writers:
        words = name.split()
        if "@" in name or len(words) > 4 or _A_MACHINE.search(address):
            continue
        same = [word for word in words if fold(word) in said]
        if same:
            found.append((len(same), " ".join(same)))
    return max(found, key=lambda one: one[0])[1] if found else ""


async def addressed(day: Day, arguments: dict[str, Any], request: str) -> dict[str, Any]:
    """An e-mail to “Ahmed” is one to the address he wrote from, and an answer has the subject of what it answers."""
    to, number = str(arguments.get("to") or "").strip(), _number(arguments.get("answers"))
    if not is_address(to):
        if number and day.known(number) is None:
            number = 0
        number = number or (day.at_hand if to.casefold() in _THAT_ONE else await day.last_from(to))
        letter = day.known(number)
        if letter is None:
            return arguments  # the tool says itself that this is no address
        to = _other_side(letter, day.address)
        if not set(keys(request)) & _ANSWERS and not _number(arguments.get("answers")):
            return {**arguments, "to": to}
    answered = day.known(number)
    if answered is None:
        return {**arguments, "to": to}
    subject = answered.subject if _REPLIED.match(answered.subject) else f"Re: {answered.subject}".strip()
    return {**arguments, "to": to, "subject": subject, "answers": number}


def _other_side(letter: Letter, mine: str) -> str:
    """Who is at the other end of it: of one the user sent, whoever got it."""
    return letter.address if letter.address.casefold() != mine.casefold() else next(iter(letter.to), letter.address)


def _number(said: object) -> int:
    try:
        return max(0, int(str(said).strip("[]# ") or 0))
    except ValueError:
        return 0
