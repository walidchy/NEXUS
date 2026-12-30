"""Whether an answer is one, and what a model is told when it is not.

Two of these questions are asked of every model, because they protect the user: is a change that was asked for really
there, and does the answer claim one that nobody made. The rest was found by watching a model of two billion numbers.
It says that it cannot answer a question about cooking, explains how a file is deleted to somebody who asked for it to
be deleted, or offers to read the file it has just found. Asked of a strong model these questions do harm: “write a
function that deletes a file”, answered with the function, looks like the second of them.
"""

import re
from collections.abc import Callable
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
        # “Did you send it?” may be answered with what was done a minute ago.
        claims = bool(_CLAIMS.search(text)) and not only_asks(asked.partition("\n\n")[2])
        only_words = _GIVES_UP.search(text[:240]) or _ANNOUNCES.search(text) or _A_TOOL.search(text)
        return Doubt(NOW if claims or only_words or _only_talks(asked, text) else "", claims)
    if _ANNOUNCES.search(text):
        return Doubt(_GO_ON)
    if not changed and (_CLAIMS_A_CHANGE.search(text) or _says_the_list_is_changed(asked, text)):
        return Doubt(_NOTHING_DONE, True)
    if not changed and _COULD_LOOK.search(text):
        return Doubt(_LOOK_THEN)
    if there := [path for path in elsewhere() if not says_where(text, path)]:
        return Doubt(f"There is {' and '.join(map(str, there[:3]))}. Go on with that, and answer my request.")
    if _A_TOOL.search(text):
        return Doubt(_NO_NAMES)
    # A tool that failed is a reason to say that it cannot. After tools that all worked, it is a habit.
    return Doubt(_YOU_CAN if well and _HELPLESS.search(text) else "")


# What a small model reads last is the language it is to answer in, and now and then it writes that down as well.
_NOTE = re.compile(r"\s*[(\[](?:answer|répond(?:re|s|ez)?|réponse) (?:in|en) (?:french|français)\.?[)\]]\.?\s*", re.I)


def without_the_note(text: str) -> str:
    return _NOTE.sub(" ", text).strip() if _NOTE.search(text) else text


def says_it_wrote(text: str) -> list[str]:
    """The files that an answer says were made: “the sum is 1385, and I have written it to total.txt”."""
    return list(dict.fromkeys(name for said in _WROTE.finditer(text) for name in _A_FILE.findall(said[0])))


def nothing_wrote(name: str) -> Doubt:
    return Doubt(
        f"There is no file {name}: nothing in this task has written it. Write it now with files_write, and answer after "
        "its result. Do not mention this message.",
        True,
    )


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


# What small models say to a question they could answer: "I cannot answer questions about cooking". Or they say what they
# would have to do, and do not do it: "I need to look at Ahmed's e-mails to tell you".
_GIVES_UP = re.compile(
    r"\b(?:i (?:cannot|can'?t|can not|can only|am (?:not able|unable)"
    r"|do(?: not|n'?t) have (?:access|the (?:ability|capability|means)|an? tool))"
    r"|i'?m (?:unable|not able)|(?:as|am) an? (?:ai|text-based|language model)"
    r"|i(?: would|'d)? need to (?:look|read|check|open|see|search|access)"
    r"|(?:je dois|il faudrait que je|j'ai besoin de) (?:regarder?|lire|lise|vérifier?|ouvrir|ouvre|chercher?|consulter?)"
    r"|je ne (?:peux|suis) pas|je suis incapable|je n'ai pas (?:accès|la (?:possibilité|capacité)|d'outil))\b",
    re.I,
)
# « Je vais chercher votre CV et le placer dans le dossier. » And that was all of it.
_ANNOUNCES = re.compile(
    r"^\W*(?:(?:ok|okay|sure|alright|of course|d'accord|bien sûr|très bien)\W+)?"
    r"(?:(?:i apologi[sz]e|(?:i'm |i am )?sorry|désolé|je m'excuse)[^.!?\n]*[.!?]\s*)?"
    r"(?:i(?:'ll| will|'m going to| am going to)|let me|je vais|laisse(?:z)?-moi) (?:now |first |d'abord |maintenant )?"
    r"(?:look|check|list|search|find|open|read|create|make|put|move|rename|delete|remove|add|run|start|launch|install"
    r"|download|set|change|update|save|copy|restore|organi[sz]e|sort|close|get|fetch"
    r"|regarder|vérifier|lister|chercher|rechercher|trouver|ouvrir|lire|créer|faire|mettre|placer|déplacer|renommer"
    r"|supprimer|ajouter|exécuter|lancer|installer|télécharger|régler|changer|modifier|enregistrer|copier|restaurer"
    r"|remettre|ranger|fermer|consulter|récupérer)\b[^\n:]{0,240}$",
    re.I,
)
# “You can use the `calendar_look` tool for this”, to somebody who can use none.
_A_TOOL = re.compile(
    r"\b(?:files|mail|calendar|web|code|shell|machine|computer|weather|window|reminder|memory|app|media)_[a-z]{3,}\b(?!\()"
)
_NO_NAMES = (
    "Answer again, in the same language, without the name of a tool: the user has none and does not see yours. Do not "
    "mention this message."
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
    r"|documents|bureau|téléchargements|alarm|timer|event|meeting|appointment|calendar|alarme|minuteur|événement"
    r"|réunion|rendez-vous|calendrier|agenda)\b"
)
_CHANGED = (
    r"created|made|written|wrote|saved|moved|copied|deleted|renamed|installed|added|updated|changed|removed|scheduled"
    r"|planned|set(?: up)?"
)
_CHANGÉ = r"créé|écrit|enregistré|déplacé|copié|supprimé|renommé|installé|ajouté|modifié|mis|programmé|planifié|réglé"
# “I have written a message for you:” may be followed by the message. “I have sent it” is about somebody else's screen.
_SENT = r"(?:i(?:'ve| have)? (?:just |now |already |successfully )?sent|j'ai (?:bien |déjà )?envoyé)\b"
# “I will remind you tomorrow at 8”, and there is nothing that would.
_PROMISES = (
    r"(?:i(?:'ll| will|'m going to| am going to) (?:remind|wake|notify|alert) you|you(?:'ll| will) be (?:reminded|notified)"
    r"|je (?:te|vous) (?:rappellerai|préviendrai|réveillerai)|je vais (?:te|vous) (?:rappeler|prévenir|réveiller))\b"
)


# “Dark mode has been turned off”, and no switch was touched.
_SWITCHES = r"(?:dark mode|light mode|wi-?fi|bluetooth|(?:screen )?brightness|mode (?:sombre|clair)|luminosité)"
_TURNED = r"turned|switched|set|enabled|disabled|activated|deactivated|activé|désactivé|coupé|allumé|éteint|réglé"

_POLITELY = r"(?:ok\W+|okay\W+|sure\W+|done\W+|d'accord\W+|voilà\W+|c'est fait\W+)?"


def _i_have(english: str, french: str) -> str:
    return (
        rf"(?:i(?:'ve| have)? (?:just |now |already |successfully )?(?:{english})"
        rf"|j'ai (?:bien |déjà )?(?:{french}))\b[^\n]{{0,80}}?(?:\b{_THINGS}|\w\.\w{{1,5}}\b)"
    )


_CLAIMS = re.compile(
    rf"^\W*{_POLITELY}(?:{_i_have(f'{_CHANGED}|opened|started', f'{_CHANGÉ}|fait|ouvert|lancé')}|{_PROMISES}|{_SENT}"
    rf"|(?:the|your|le|la|l'|votre|ton) ?(?:{_THINGS}|e-?mail\b|message\b)[^\n]{{0,60}}? (?:has been|have been|a été|a bien été) \w+\b"
    r"(?! (?:par|by) | (?:en|in) \d)"
    rf"|(?:the|your|le|la|l'|votre|ton) ?{_THINGS} (?:is|est) (?:now |bien |maintenant )?(?:{_CHANGED}|{_CHANGÉ})e?\b"
    rf"|(?:(?:the|le|la) )?{_SWITCHES} (?:has been|is now|a été|est (?:maintenant|bien)) (?:{_TURNED})e?\b"
    rf"|(?:i(?:'ve| have)? (?:just |now )?|j'ai )(?:{_TURNED}) (?:(?:on|off|the|le|la) ?)*{_SWITCHES})",
    re.I,
)
# After a look at something, in any of its sentences. "I have opened the file" is then no lie, and "the project has been
# updated" may be what the page said, as may be what stands in quotes. "I have added the line" is a lie.
# “I have added milk to your list” is one as well, and “I have added three ideas to the list below” is an answer.
_A_LIST = r"(?:the|your|la|ta|votre)(?: [\w-]+){0,2}? (?:list|liste|notes?)\b(?! (?:below|above|ci-dess(?:o?us))\b)"
_TO_A_LIST = (
    r"(?:i(?:'ve| have)? (?:just |now |already |successfully )?(?:added|written|put)|j'ai (?:bien |déjà )?(?:ajouté|écrit|mis))"
    rf"\b[^\n]{{0,80}}? (?:to|on|in|à|sur|dans) {_A_LIST}"
)
_CLAIMS_A_CHANGE = re.compile(
    rf"(?:(?:^|[.!?:]\s|\n)[^\w\"“«']*|,? (?:and|et) ){_POLITELY}"
    rf"(?:{_i_have(_CHANGED, _CHANGÉ)}|{_TO_A_LIST}|{_SENT})",
    re.I,
)
# “The list has been updated with milk and rice”, to somebody who asked for that. A page may say so of a list as well, and
# whoever only asked what is on the page is told what it says.
_LIST_IS_CHANGED = re.compile(
    rf"\b{_A_LIST}[^\n.]{{0,40}}? (?:has been|is now|was|a (?:bien |maintenant )?été|est (?:maintenant |bien )?)\W*"
    r"(?:updated|changed|completed|mise? à jour|modifiée?|complétée?)\b"
    rf"|\b(?:has|have|was|were|a|ont)(?: now)? (?:been|bien été|été) (?:added|written|ajoutée?s?|écrite?s?) (?:to|on|à|sur|dans) {_A_LIST}",
    re.I,
)
_TO_ADD = re.compile(r"\b(?:add|append|put|write|r?ajoute\w*|mets|mettre|écris|zid\w*)\b|زيد", re.I)
# The same about a file with a name, which is there or is not.
_WROTE = re.compile(
    r"(?:\bi(?:'ve| have)? (?:just |now |also |already |successfully )*(?:created|made|written|wrote|saved|put|added|stored)"
    r"|\b(?:has|have) been (?:created|written|saved|stored)|\bj'ai (?:bien |aussi |déjà )*(?:créé|écrit|enregistré|mis|ajouté)"
    r"|\ba (?:bien )?été (?:créé|écrit|enregistré)e?)\b[^\n]{0,120}",
    re.I,
)
_A_FILE = re.compile(
    r"[\w()-]+(?:\.[\w()-]+)*\.(?:txt|md|csv|json|py|js|ts|html|css|docx|xlsx|pptx|pdf|zip|sh|ps1|bat|ya?ml|xml|log)\b",
    re.I,
)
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


def _says_the_list_is_changed(asked: str, text: str) -> bool:
    order = asked.partition("\n\n")[2]
    return bool(_LIST_IS_CHANGED.search(text) and _TO_ADD.search(order)) and not only_asks(order)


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
_GO_ON = "Do that now: call the tool, and answer after its result. Do not mention this message."
_NOTHING_DONE = (
    "Nothing has changed: you have only looked so far. Call the tool that makes the change now, and answer after its "
    "result. Do not mention this message."
)
# The same for a model that did not need to be told which tool.
_NOT_DONE = (
    "No tool has changed anything in this task. If a change was asked for, make it now with the right tool, and answer "
    "after its result. If none was, answer again without saying that something was done. Do not mention this message."
)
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
