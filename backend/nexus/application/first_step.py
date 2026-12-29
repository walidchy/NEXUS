"""Where a small model begins with a request about the user's e-mails or their calendar.

Told “answer him that Thursday is fine”, a model of two billion numbers wrote the answer into the chat, and asked who the
e-mail was from. Asked what Sara wanted, it said that she wanted nothing, without a look. One line beside the request, the
last thing it reads, changes that: who is meant, and with which tool to begin. Nothing in that line was written by a
stranger: the name is as much of it as the user said, and the address is one.
"""

import re
from itertools import pairwise
from typing import NamedTuple

from nexus.application import letters
from nexus.application.day import Day, NotConnected
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.text import fold, keys
from nexus.domain.language.today import names_a_day
from nexus.domain.language.tongue import language_of
from nexus.domain.language.types import Language
from nexus.infrastructure.mailbox import MailboxError, is_address


class Beginning(NamedTuple):
    """The tool that comes first, and what stands beside the request. `open` says that the request leaves something out, so
    the model may ask for it before it does anything."""

    tool: str = ""
    line: str = ""
    open: bool = False
    # What NEXUS can answer by itself, as a key of `say`: there is no tool for it, and a small model talks around that.
    answer: str = ""
    # The e-mail that is answered, and the language it is in.
    number: int = 0
    tongue: str = ""

    @property
    def sends(self) -> bool:
        return "mail_send" in self.line


def _set(words: str) -> frozenset[str]:
    return frozenset(keys(words))


# « Qu'est-ce qu'Ahmed veut ? », “what did Sara ask for?”: what somebody wants from the user stands in their e-mails.
_SAYS = _set(
    "want wants wanted ask asks asked say says said tell told need needs write writes wrote answer answered reply replied"
    " veut voulait demande demandait dit disait ecrit ecrivait repondu envoye propose besoin parle"
    " bgha bghat gal galt 9al 9alt qal qalt tleb tlab tlbat talbat telbat kteb ktbat sift siftat jaweb jawb jawbat"
)
_ASKS = _set("what did does has why when whether que quoi qu quand pourquoi est-ce chno achno wach fo9ach 3lach")
_FROM_THE_USER = _set("me m moi mnni menni mni liya lia")
_ITSELF = _set("you i u tu vous je nta nti glti gelti golti")
_THE_MAIL = _set(
    "e-mail email mail e-mails emails mails messages inbox courriel mil lmil limayl imil iimil iimayl aimil"
)
# “What does the e-mail say?”, « شنو كاين فالميل؟ »: one that both know of, and not “what is e-mail?”.
_ONE = _set("the this that his her their its le l ce cet cette son sa leur had dak f fi dyal")
_SOME = _set("any new unread nouveau nouveaux jdid jdad chi today aujourd'hui lyoum all tous")

_PLANS = _set("add plan schedule put ajoute ajouter mets mettre planifie planifier note prevois zid zidli 7ett 7et dir")
_CHANGES = _set(
    "move shift postpone reschedule cancel delete remove deplace deplacer decale decaler reporte reporter annule annuler"
    " supprime supprimer 7yed 7eyed mse7 7ewwel beddel bdel lghi elghi"
)
_CALENDAR = _set("calendar agenda calendrier ajenda lajenda ajnda ajanda lajanda")
_MEETINGS = _set(
    "appointment appointments meeting meetings event events rendez-vous rdv reunion reunions evenement rondifou rondifo"
    " maw3id mou3d mo3d ijtima3"
)
_ON_THE_DISK = _set(
    "file files folder folders fichier fichiers dossier dossiers document documents line word text photo photos reminder"
    " reminders rappel rappels window tab desktop downloads milaf dossi fichi notes"
)
_AN_HOUR = re.compile(r"\b\d{1,2}(?:[:h]\d{0,2}|\s?[ap]m)\b|(?:\b(?:at|à|m3a|f)|مع)\s+\d{1,2}\b", re.I)
_A_FILE = re.compile(r"\w\.\w{2,5}\b")

_TONGUES = {Language.ENGLISH: "English", Language.FRENCH: "French"}


async def first_step(day: Day, *said: str, answers: bool = False) -> Beginning:
    """For a request in the words of the user and, when it was in Darija, in the French the model is asked in. `answers`
    says that NEXUS has just asked what it shall write back."""
    if day.has_mail:
        try:
            errands = [found for one in said if (found := letters.errand(one))]
            if not errands and day.known(day.at_hand) and (answers or any(map(letters.tells_them, said))):
                asks = any({*keys(one)[:1]} & _ASKS or "?" in one or "؟" in one for one in said)
                errands = [] if asks else [letters.Errand(True, "him", True)]
            if errands:
                return await _writes(day, errands[0]._replace(says=any(one.says for one in errands)), " ".join(said))
            if any(_asks_about_one(one, day.was_asked_for_mail) for one in said):
                return await _looks(day, " ".join(said))
        except (MailboxError, NotConnected):
            return Beginning()  # the tool will say what is wrong
    return next(filter(any, map(_plans, said)), Beginning())


async def _writes(day: Day, errand: letters.Errand, request: str) -> Beginning:
    """To whoever is named, or to whoever wrote the e-mail that was just read."""
    who = letters.named(request, await day.writers())
    known = day.known(number := await day.last_from(who) if who else day.at_hand if errand.to == "him" else 0)
    if known is None or any(is_address(word.strip("<>,.;")) for word in request.split()):
        # Nobody is known by this name, or it is about something else: “answer in French”.
        return (
            Beginning("mail.send", "[Begin with mail_send.]", not errand.says)
            if errand.to == "somebody"
            else Beginning()
        )
    to, whom = letters.other_side(known, day.address), who or "Whoever the user means"
    if not errand.answers:
        return Beginning("mail.send", f'[{whom} is at {to}. Begin with mail_send, to: "{to}".]', not errand.says)
    # The user may ask in Darija for an answer to somebody who wrote in English.
    tongue = _TONGUES.get(language_of(known.text), "")
    written = f" Write it in {tongue}, like theirs." if tongue else ""
    if errand.says:
        begins = f'Begin with mail_send, to: "{to}", answers: {number}.'
        return Beginning("mail.send", f"[{whom} is at {to}. {begins}{written}]", number=number, tongue=tongue)
    # Left to say something, a small model wrote back what it had read: Sara was told that the slides were done, by Sara.
    then = "Then say in one sentence what they write, ask the user what to answer, and stop."
    return Beginning("mail.read", f"[It is about e-mail {number}. Begin with mail_read, number: {number}. {then}]")


async def _looks(day: Day, request: str) -> Beginning:
    if who := letters.named(request, await day.writers()):
        # “Could you write it?” in Sara's e-mail became “you asked Sara to write it”.
        whose = f'In the e-mail "I" is {who} and "you" is the user.'
        return Beginning("mail.look", f'[{who} has written to the user. Begin with mail_look, who: "{who}". {whose}]')
    said = keys(request)
    about_one = any(first in _ONE and then in _THE_MAIL for first, then in pairwise(said))
    if day.known(day.at_hand) and about_one and not {*said} & _SOME:
        return Beginning(
            "mail.read", f"[It is about e-mail {day.at_hand}. Begin with mail_read, number: {day.at_hand}.]"
        )
    return Beginning()


def _asks_about_one(said: str, lately: bool) -> bool:
    """The mailbox is looked into for a name only when the question is about an e-mail, or about what somebody wants from
    the user. “What did Einstein say?” is neither."""
    words = _words(said)
    if words & _ITSELF or not (words & _ASKS or "?" in said or "؟" in said):
        return False
    return bool(words & _THE_MAIL or (words & _SAYS and (lately or words & _FROM_THE_USER)))


def _plans(said: str) -> Beginning:
    words, plain = keys(said), _words(said)
    begins = {fold(word) for word in words[:3]}
    if plain & (_ON_THE_DISK | _THE_MAIL) or _A_FILE.search(said):
        return Beginning()
    at_an_hour = bool(_AN_HOUR.search(with_digits(said)))
    dated = at_an_hour or names_a_day(said)
    if begins & _CHANGES and (plain & _CALENDAR or (dated and len(words) <= 12)):
        return Beginning(answer="calendar.stays")
    if begins & _PLANS and (plain & _CALENDAR or (plain & _MEETINGS and dated)):
        return Beginning("calendar.add", "[Begin with calendar_add.]", not at_an_hour)
    return Beginning()


def _words(said: str) -> set[str]:
    """Also the parts of « m'a-t-elle »."""
    return {part for key in keys(said) for part in (key, *key.split("-"))}
