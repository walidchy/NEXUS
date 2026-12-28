"""Whether an answer is one, and what a model is told when it is not.

Two of these questions are asked of every model, because they protect the user: is a change that was asked for really
there, and does the answer claim one that nobody made. The rest was found by watching a model of two billion numbers.
It says that it cannot answer a question about cooking, explains how a file is deleted to somebody who asked for it to
be deleted, or offers to read the file it has just found. Asked of a strong model these questions do harm: “write a
function that deletes a file”, answered with the function, looks like the second of them.
"""

import re
from collections.abc import Callable, Iterable
from math import ceil, floor
from pathlib import Path
from typing import NamedTuple

from nexus.application.instructions import NOW
from nexus.domain.language.request import only_asks
from nexus.domain.plan import Step


class Doubt(NamedTuple):
    """What the model is told, or nothing when the answer stands. And whether it says that it has changed something
    while nothing has changed."""

    again: str = ""
    claims: bool = False


def doubt(asked: str, text: str, left: list[Step], acted: bool, changed: bool) -> Doubt:
    """What is asked about the answer of any model: is a change missing, and does it speak of one that nobody made?

    `left` are the changes that did not happen. “What did you do?” may be answered with what was done an hour ago.
    """
    if left:
        return Doubt(_look_again(left))
    claims = not changed and bool((_CLAIMS_A_CHANGE if acted else _CLAIMS).search(text)) and not only_asks(asked)
    return Doubt(_NOT_DONE if claims else "", claims)


def doubt_a_small_model(
    asked: str,
    text: str,
    left: list[Step],
    acted: bool,
    changed: bool,
    well: bool,
    elsewhere: Callable[[], list[Path]],
) -> Doubt:
    """Small models end too early, each in its own way: a change they asked for is not there; they say that they
    cannot answer a question about cooking, or cannot run the script they have just written; they explain how
    something is done, or offer to do it, to whoever asked them to do it; they find the file and offer to read it;
    they say that a file is not there, and it lies one folder further; or they say that it is done, and never
    asked for a tool.

    `well` says that every tool worked, and `elsewhere` finds the files that the answer says are not there.
    """
    if left:
        return Doubt(_look_again(left))
    if _OFF_LIMITS.search(asked):
        return Doubt()
    if not acted:
        claims = bool(_CLAIMS.search(text))
        return Doubt(NOW if claims or _GIVES_UP.search(text[:240]) or _only_talks(asked, text) else "", claims)
    if not changed and _CLAIMS_A_CHANGE.search(text):
        return Doubt(_NOTHING_DONE, True)
    if not changed and _COULD_LOOK.search(text):
        return Doubt(_LOOK_THEN)
    if there := [path for path in elsewhere() if not says_where(text, path)]:
        return Doubt(f"There is {' and '.join(map(str, there[:3]))}. Go on with that, and answer my request.")
    # A tool that failed is a reason to say that it cannot. After tools that all worked, it is a habit.
    return Doubt(_YOU_CAN if well and _HELPLESS.search(text) else "")


def in_its_head(asked: str, text: str, known: Iterable[str]) -> list[str]:
    """The numbers of a sum or an average that stand in nothing the model was given: it worked them out by itself."""
    if not (_TO_WORK_OUT.search(asked) or _WORKED_OUT.search(text)):
        return []
    given = {value for one in known for value in _every_number(one)}
    given |= {about for value in given for about in (floor(value), ceil(value), round(value, 1))}
    return [said for said, value in _numbers(text).items() if value not in given and (value >= 10 or value % 1)]


def _numbers(text: str) -> dict[str, float]:
    """`5249`, `5,249.0` and `5 249` are one number. The last sign is a decimal one unless three digits follow it."""
    found = {}
    for said in _NUMBER.findall(text):
        head, sign, tail = said.rpartition("." if said.rfind(".") > said.rfind(",") else ",")
        decimal = sign and (len(tail) != 3 or not head.strip("0"))
        digits = re.sub(r"\D", "", head if decimal else said)
        found[said] = float(f"{digits or 0}.{tail if decimal else 0}")
    return found


def _every_number(text: str) -> set[float]:
    """All that the digits of a text may stand for: `9155,3980` in a table is two numbers, and one in a letter."""
    parts = re.findall(r"\d+", text) + re.findall(r"\d+\.\d+", text)
    return {*_numbers(text).values(), *map(float, parts), *(float(f"{a}.{b}") for a, b in _WITH_A_COMMA.findall(text))}


def not_to_be_said_yet(text: str, changed: bool, small: bool) -> bool:
    """Whether the beginning of a spoken answer waits for its end, because it may not be the answer."""
    return bool((not changed and _CLAIMS.search(text)) or (small and _GIVES_UP.search(text)))


def boasts(text: str) -> bool:
    """Whether an answer speaks of a change as done, anywhere in it."""
    return bool(_CLAIMS.search(text) or _CLAIMS_A_CHANGE.search(text))


def says_where(text: str, path: Path) -> bool:
    """“notes.txt is not in Downloads, it is in Documents”: a file that was not found in one place and was in another."""
    folder = re.escape(path.parent.name)
    at = (
        rf"\b(?:in|inside|under|dans|sous)\b[^.\n]{{0,20}}\b{folder}\b(?![\\/]\w)|\b{folder}[\\/]{re.escape(path.name)}"
    )
    return bool(re.search(at, text, re.I))


# What has to be worked out, and what an answer calls a number that was.
_WORKED_OUT = re.compile(
    r"\b(?:totals?|sum|altogether|in all|average|somme|totale?s?|totaux|en tout|moyenne|lmejmou3|mejmou3|majmou3)\b",
    re.I,
)
_TO_WORK_OUT = re.compile(
    rf"{_WORKED_OUT.pattern}|\badd (?:up|together)\b|\bhow much (?:more|less)\b|\bpercent|%|\bdifference\b"
    r"|\badditionne|\bcombien de (?:plus|moins)\b|\bpourcent|\bdifférence\b|\bjme3\b",
    re.I,
)
_WITH_A_COMMA = re.compile(r"(\d+),(\d{1,2})(?!\d)")
_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\w)|\d+(?:[.,]\d+)*")
# What small models say to a question they could answer: "I cannot answer questions about cooking".
_GIVES_UP = re.compile(
    r"\b(?:i (?:cannot|can'?t|can not|can only|am (?:not able|unable)"
    r"|do(?: not|n'?t) have (?:access|the (?:ability|capability|means)|an? tool))"
    r"|i'?m (?:unable|not able)|(?:as|am) an? (?:ai|text-based|language model)"
    r"|je ne (?:peux|suis) pas|je suis incapable|je n'ai pas (?:accès|la (?:possibilité|capacité)|d'outil))\b",
    re.I,
)
# The same after some work: “I cannot run it for you”. What it did not find is no such thing.
_HELPLESS = re.compile(
    r"\b(?:i (?:cannot|can'?t|can not|am (?:not able|unable) to|do(?: not|n'?t) have (?:access|the ability))"
    r"|i'?m (?:unable|not able) to|je ne (?:peux|suis) pas|je suis incapable"
    r"|je n'ai pas (?:accès|la (?:possibilité|capacité)))\b[^.\n]{0,60}?"
    r"\b(?:run|execute|open|access|create|write|launch|start|perform|exécuter|lancer|ouvrir|accéder|créer|écrire"
    r"|démarrer|effectuer)\b",
    re.I,
)
# “I have created the folder Work”, before any tool was asked for: it has not. A letter or a story may begin with “I”
# as well, and an answer with “The project was created in 1991”, so it has to be about a thing on this computer.
_THINGS = (
    r"(?:file|folder|script|document|project|reminder|repository|fichier|dossier|projet|rappel|dépôt|desktop|downloads"
    r"|documents|bureau|téléchargements)\b"
)
_CHANGED = r"created|made|written|wrote|saved|moved|copied|deleted|renamed|installed|added|updated|changed|removed"
_CHANGÉ = r"créé|écrit|enregistré|déplacé|copié|supprimé|renommé|installé|ajouté|modifié|mis"


_POLITELY = r"(?:ok\W+|okay\W+|sure\W+|done\W+|d'accord\W+|voilà\W+|c'est fait\W+)?"


def _i_have(english: str, french: str) -> str:
    return (
        rf"(?:i(?:'ve| have)? (?:just |now |already |successfully )?(?:{english})"
        rf"|j'ai (?:bien |déjà )?(?:{french}))\b[^\n]{{0,80}}?(?:\b{_THINGS}|\w\.\w{{1,5}}\b)"
    )


_CLAIMS = re.compile(
    rf"^\W*{_POLITELY}(?:{_i_have(f'{_CHANGED}|opened|started|set', f'{_CHANGÉ}|fait|ouvert|lancé')}"
    rf"|(?:the|your|le|la|votre|ton) {_THINGS}[^\n]{{0,60}}? (?:has been|have been|a été|a bien été) \w+\b"
    r"(?! (?:par|by) | (?:en|in) \d))",
    re.I,
)
# After a look at something, in any of its sentences. "I have opened the file" is then no lie, and "the project has been
# updated" may be what the page said, as may be what stands in quotes. "I have added the line" is a lie.
_CLAIMS_A_CHANGE = re.compile(rf"(?:^|[.!?:]\s|\n)[^\w\"“«']*{_POLITELY}{_i_have(_CHANGED, _CHANGÉ)}", re.I)
# An order to do something here, and an answer that says how it is done or asks whether it should be. "How do I install
# it?" is no order, and "write a function that…" wants to read one.
_ORDER = re.compile(
    r"^\W*(?:please |can you |could you |s'il te pla[iî]t |peux-tu |tu peux )?"
    r"(?:install|uninstall|clone|download|delete|remove|move|rename|copy|zip|unzip|convert|save|turn (?:on|off)|switch"
    r"|enable|disable|installe|désinstalle|télécharge|supprime|efface|déplace|renomme|copie|compresse|convertis"
    r"|enregistre|active|désactive|mets"
    rf"|(?:create|make|write|build|crée|fais|fabrique|écris|construis)\b[^\n]*?\b(?:{_THINGS}|site|website|page web))\b",
    re.I,
)
_TALKS = re.compile(
    r"```|`[a-z]+ [^`\n]+`|\b(?:you can|vous pouvez|tu peux) (?:use|run|install|utiliser|exécuter|installer)"
    r"|\b(?:would you like me to|do you want me to|shall i|voulez-vous que je|souhaitez-vous que je|veux-tu que je)\b"
    r"|\b(?:i can|je peux) (?:create|make|write|do|help|créer|faire|écrire|vous aider)\b",
    re.I,
)


# "I found notes.txt. I can read it for you if you'd like", to somebody who asked what is in it.
_COULD_LOOK = re.compile(
    r"\b(?:i can|i could|would you like me to|do you want me to|shall i)\b[^.\n]{0,20}?"
    r"\b(?:read|open|look|check|search)\b[^.\n]{0,80}(?:\bif you\b|\?)"
    r"|\b(?:je peux|je pourrais|voulez-vous que je|souhaitez-vous que je)\b[^.\n]{0,20}?"
    r"\b(?:lire|lise|ouvrir|ouvre|regarder|regarde|vérifier|vérifie|chercher|cherche)\b[^.\n]{0,80}(?:\bsi vous\b|\?)",
    re.I,
)


def _only_talks(asked: str, text: str) -> bool:
    """Whether it says how something is done, or offers to do it, to somebody who asked for it to be done."""
    order = asked.partition("\n\n")[2]
    return bool(_ORDER.search(order)) and not order.rstrip().endswith("?") and bool(_TALKS.search(text))


# What NEXUS does refuse. It is not talked out of that.
_OFF_LIMITS = re.compile(
    r"anti-?virus|fire-?wall|pare-?feu|defender|password|mots? de passe|\bssh\b|private key|cl[ée]s? priv|tokens?\b",
    re.I,
)
_YOU_CAN = (
    "You can do this. If it is a question, answer it now from what you know. If it is something to do or to look "
    "up, use the right tool now. Do not say that you cannot, and do not mention this message."
)
_LOOK_THEN = "Yes. Do that now, and answer my request from what you find."
_NOTHING_DONE = (
    "Nothing has changed: you have only looked so far. Call the tool that makes the change now, and answer after its "
    "result. Do not mention this message."
)
# The same for a model that did not need to be told which tool.
_NOT_DONE = (
    "No tool has changed anything in this task. If a change was asked for, make it now with the right tool, and answer "
    "after its result. If none was, answer again without saying that something was done. Do not mention this message."
)
# A real model wrote 1485 for three invoices that come to 1385, as surely as it writes everything else.
_IN_ITS_HEAD = (
    "You did a sum in your head.\n{} is in nothing that you have read. Work it out now with code_run, with a script that "
    "prints the result, and go on from there. Do not mention this message."
)


def work_it_out(numbers: list[str]) -> str:
    return _IN_ITS_HEAD.format(" and ".join(numbers[:3]))


AFTER_NO = (
    "The user said no to that step. Do not ask for any tool. "
    "Say in one or two sentences what was done and what was not, and stop."
)
STOP = (
    "Stop here: this task has used all the steps it may take. Do not ask for any tool. "
    "Say in two sentences what is done and what is still to do."
)


def _look_again(left: list[Step]) -> str:
    listed = "\n".join(f"- {step.title}: {step.error or step.reason or 'it did not run'}" for step in left[:5])
    return (
        "The task is not done. These steps did not work:\n"
        f"{listed}\n"
        "Put it right with the tools now. If it cannot be done, say plainly what failed. Do not say it is done."
    )
