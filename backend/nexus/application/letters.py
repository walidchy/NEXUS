"""What a model asks of the mailbox, put right by what the mailbox knows.

A small model looked through the new e-mails where the user had asked about Sara's, and told what Ahmed wanted as if it were
hers. Another time it wrote to “Ahmed”, read that this is no address, and asked the user for one. The mailbox knows who
wrote, so a name is looked up there. Nothing goes out by that: the user sees the address, the subject and every word first.
"""

import re
from typing import Any, Literal, NamedTuple

from nexus.application.day import Day
from nexus.domain.language import today
from nexus.domain.language.people import person
from nexus.domain.language.sounds import alike
from nexus.domain.language.text import fold, keys
from nexus.infrastructure.mailbox import Letter, is_address


def _set(words: str) -> frozenset[str]:
    return frozenset(keys(words))


# “Answer him”, with whom it is for in the verb: `jawbo`.
_ANSWERS_HIM = _set(
    "jawbo jawbou jawbha jawbhom jawbih jaobo jaobha jaobhom jaobih rddlih rddliha reddlih rdlih rdliha"
)
_ANSWERS = _ANSWERS_HIM | _set(
    "answer answers reply replies respond reponds repond repondre repondez reponse jaweb jawb jawabo jaob rdd redd rd"
)
_SENDS = _set("send envoie envoyer sift siftli sifet sifto sefet siftou sifti")
_WRITES = _SENDS | _set("write ecris kteb ktebli ktb ktbo ktebo")
# “Write me a message to my landlord” is a text to be shown, and there are other ways to send one than by e-mail.
_A_MESSAGE = _set("message messages msg misaj missaj")
_FOR_THEMSELVES = _set("me moi liya lia")
_AN_EMAIL = _set(
    "e-mail email mail e-mails emails mails message lmail l-mail limayl courriel msg mil lmil imil iimil iimayl aimil"
)
_HIM = _set("him her them lui leur lih liha lihom sender")
# “Tell her that it is ready”, right after her e-mail was read.
_TELLS = _set("tell say dis dites gol goul 9ol 9oul")
_TELLS_HIM = _set("golha goulha golih goulih golhom goulhom gollih golliha 9olha 9olih 9oulha 9oulih")
# “Reply to this e-mail”, « réponds à son mail », `jawb 3la had lmail`.
_THIS_ONE = _HIM | _AN_EMAIL | _set("it this his its their ce cet cette son sa had hada dak 3lih 3liha")
_BETWEEN = _set("to a l la le the 3la f back an un une on sur")
_TO = _set("to a l 3la")
# Behind these stands what the e-mail says.
_THAT = _set(
    "that saying say says tell tells ask asks about que dis dire disant demande demander sujet bli belli gol goul 9ol"
)
# “Reply yes”.
_IN_A_WORD = _set("yes no ok okay thanks thank oui non merci daccord iyeh ah wakha waxa safi")
# Who is meant is the one whose e-mail was just read.
_THAT_ONE = frozenset(
    {"", "him", "her", "them", "he", "she", "it", "sender", "the sender", "lui", "elle", "eux", "leur"}
)
_THAT_ONE |= {"il", "lih", "liha", "lihom", "howa", "hiya", "same", "the same person"}
# No person writes from there.
_A_MACHINE = re.compile(r"(?i)no-?_?reply|donotreply|notif|newsletter|mailer|bounce|updates?@|alerts?@")
_REPLIED = re.compile(r"(?i)^(?:re|ré|aw|sv|رد)\s*:")


SEND_IT = (
    "Nothing was sent. The user wants an e-mail to be written and sent: call mail_send now, with `to`, `subject` and `text`, "
    "the text as the user would write it themselves. Do not mention this message."
)


class Errand(NamedTuple):
    """An order to write to somebody, as far as its words tell. `to` is “him” for whoever wrote what was read last,
    “somebody” for a person who is named, and “perhaps” where it may not be about an e-mail at all: “answer the phone”."""

    answers: bool
    to: Literal["him", "somebody", "perhaps"]
    # “Send Sara an e-mail” leaves open what it is to say. “Tell her that it is ready” does not.
    says: bool


def errand(request: str) -> Errand | None:
    """“Answer him that…”, « jawbo gol lih… », “send Sara an e-mail”: an order that only an e-mail carries out."""
    said = _parts(request)
    at = next((at for at, word in enumerate(said[:3]) if fold(word) in _ANSWERS | _WRITES), -1)
    if at < 0:
        return None
    verb, behind = fold(said[at]), [word for word in said[at + 1 :] if word not in _BETWEEN]
    first = behind[0] if behind else ""
    says = bool(set(said) & _THAT) or ":" in request
    if verb in _WRITES:
        whom: Literal["him", "somebody", "perhaps"] = "him" if first in _HIM else "somebody"
        for_themselves = verb == "ktebli" or (len(said) > at + 1 and said[at + 1] in _FOR_THEMSELVES)
        if set(said) & (_AN_EMAIL - _A_MESSAGE):
            return Errand(False, "perhaps" if for_themselves else whom, says)
        if set(said) & _A_MESSAGE and verb in _SENDS and not for_themselves:
            return Errand(False, "him" if whom == "him" else "perhaps", says)
        return None
    if verb in _ANSWERS_HIM or not first or first in _THIS_ONE | _THAT | _IN_A_WORD:
        return Errand(True, "him", says or first in _IN_A_WORD)
    return Errand(True, "somebody" if said[at + 1] in _TO else "perhaps", says)


def tells_them(request: str) -> bool:
    """“Tell her that…”, « dis-lui oui », `goul liha wakha`: said to NEXUS, for whoever wrote what was read last."""
    said = _parts(request)[:5]
    return any(
        word in _TELLS_HIM or (word in _TELLS and next(iter(said[at + 1 : at + 2]), "") in _HIM)
        for at, word in enumerate(said[:4])
    )


def _parts(request: str) -> list[str]:
    """Its words, and « réponds-lui » as two."""
    return [part for key in keys(request) for part in ([key] if key in _AN_EMAIL else key.split("-"))]


async def about_somebody(day: Day, arguments: dict[str, Any], request: str) -> dict[str, Any]:
    """A look into the mailbox, with the name of whoever wrote and is named in the request."""
    if any(str(arguments.get(key) or "").strip() for key in ("who", "words")):
        return arguments
    who = named(request, await day.writers())
    return {**arguments, "who": who} if who else arguments


def named(request: str, writers: list[tuple[str, str]]) -> str:
    """As much of a writer's name as the user said: “est-ce que Sara m'a écrit” is about Sara Bennani."""
    said = {key for key in keys(request) if len(key) > 2 and key not in today.VOCABULARY}
    # « لسارة »: the letter for “to” is written in one with the name.
    said |= {key[1:] for key in said if key[0] in "lwbf" and len(key) > 4}
    # The hearing for Darija writes « أحمد ».
    said |= {fold(name) for key in said if (name := person(key))}
    found: list[tuple[int, str]] = []
    for name, address in writers:
        words = name.split()
        if "@" in name or len(words) > 4 or _A_MACHINE.search(address):
            continue
        same = [word for word in words if any(alike(key, word) for key in said)]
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
        to = other_side(letter, day.address)
        if not set(keys(request)) & _ANSWERS and not _number(arguments.get("answers")):
            return {**arguments, "to": to}
    answered = day.known(number)
    if answered is None:
        return {**arguments, "to": to}
    subject = answered.subject if _REPLIED.match(answered.subject) else f"Re: {answered.subject}".strip()
    return {**arguments, "to": to, "subject": subject, "answers": number}


# “[Votre nom]”, “[Your Name]”: what a model writes where it does not know, or did not look.
_A_NAME_GAP = re.compile(
    r"(?i)\[(?:(?:votre|ton|mon|your|my|the user'?s|full|smiytek) )?(?:pr[ée]nom(?: (?:et )?nom)?|nom(?: complet)?|full name|name"
    r"|signature)\]"
)
_A_GAP = re.compile(
    r"(?i)[\[{<](?=[^\]}>\n]*(?:your|votre|insert|ins[ée]re|name|nom|date|time|heure|phone|num[ée]ro|number|address|adresse"
    r"|company|entreprise|subject|sujet|title|titre|reason|raison|professor|professeur))[^\]}>\n]{2,60}[\]}>]"
)


def signed(arguments: dict[str, Any], name: str) -> dict[str, Any]:
    """The user's name where a model left room for it, or nothing where nobody has told it."""
    text = _A_NAME_GAP.sub(name, str(arguments.get("text") or ""))
    return {**arguments, "text": text.rstrip()} if "text" in arguments else arguments


_WORDS = {
    "English": _set(
        "hi hello dear thanks thank yes i you we the is are will would for with that my it at and on monday tuesday wednesday"
        " thursday friday saturday sunday tomorrow today evening morning regards best fine great see"
    ),
    "French": _set(
        "bonjour salut merci d'accord oui je tu vous nous le la les un une des est suis serai pour avec que mon ma et lundi"
        " mardi mercredi jeudi vendredi samedi dimanche demain aujourd'hui soir matin cordialement bien me te"
    ),
}


def in_another_language(arguments: dict[str, Any], tongue: str, request: str) -> bool:
    """« D'accord, mercredi. » to somebody who wrote in English, when the user did not ask for French."""
    if tongue not in _WORDS or {*keys(request)} & _LANGUAGES:
        return False
    said = [part for key in keys(str(arguments.get("text") or "")) for part in {key, *key.split("-")}]
    other = "French" if tongue == "English" else "English"
    theirs, others = (sum(word in _WORDS[one] for word in said) for one in (tongue, other))
    return others > 2 * theirs


_LANGUAGES = _set(
    "english french anglais francais ingliziya negliza lingliziya fransawiya lfransawiya fransiya lfransiya"
)
_ATTACHED = re.compile(r"(?i)\b(?:attached|attachment|enclosed|ci[ -]jointe?s?|pi[èe]ces? jointes?|en pj)\b|مرفق")


def promises_a_file(arguments: dict[str, Any]) -> bool:
    """“You will find my CV attached”: nothing is, because an e-mail of NEXUS carries no file."""
    return bool(_ATTACHED.search(str(arguments.get("text") or "")))


def gap_in(arguments: dict[str, Any]) -> str:
    """Something that is still to be filled in: “[date]”, “[insert the reason]”."""
    found = _A_GAP.search(f"{arguments.get('subject') or ''}\n{arguments.get('text') or ''}")
    return found[0] if found else ""


def other_side(letter: Letter, mine: str) -> str:
    """Who is at the other end of it: of one the user sent, whoever got it."""
    return letter.address if letter.address.casefold() != mine.casefold() else next(iter(letter.to), letter.address)


def _number(said: object) -> int:
    try:
        return max(0, int(str(said).strip("[]# ") or 0))
    except ValueError:
        return 0
