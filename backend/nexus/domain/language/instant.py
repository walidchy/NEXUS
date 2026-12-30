"""Which sentences the grammar may act on by itself when a language model is there to think.

The grammar is fast and exact for what it was written for: open this, close that, louder, pause,
start the backend, remind me. It is also greedy: it finds an order in a sentence that says more than
the order, and drops the rest without a word. So with a model at hand it keeps only what it reads
whole. A sentence goes to the grammar when every goal is of a plain kind and nothing in it is left
unread: no word the grammar does not know, and no "and" behind which a second order was lost.
Everything else is for the model, which can ask, look things up and take several steps.
"""

import re
from collections.abc import Sequence

from nexus.domain.language import control, topics, verbs
from nexus.domain.language import lexicon as lex
from nexus.domain.language import tokens as written
from nexus.domain.language.grammar import OF_A_SITE, Grammar, without_wake_word
from nexus.domain.language.names import service_names
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.text import keys
from nexus.domain.language.types import Goal, Kind, Understanding, Verb

# One clear action each, on things the grammar can name with certainty.
PLAIN = frozenset(
    {
        Verb.OPEN,
        Verb.STOP,
        Verb.START,
        Verb.RESTART,
        Verb.PREPARE,
        Verb.CHECK,
        Verb.REPORT,
        Verb.VOLUME,
        Verb.POWER,
        Verb.ALLOW,
        Verb.MEDIA,
        Verb.PLAY,
        Verb.SEARCH,
        Verb.REMIND,
        Verb.UNREMIND,
        Verb.REMEMBER,
        Verb.FORGET,
        Verb.RECALL,
        Verb.LIST,
        Verb.REVIEW,
        Verb.BRIEF,
        Verb.SEND,
        Verb.MAIL,
        Verb.AGENDA,
        Verb.WEATHER,
        Verb.RECKON,
        Verb.SWITCH,
        Verb.UNDO,
        Verb.REPEAT,
        Verb.CANCEL,
        Verb.REST,
        Verb.GREET,
        Verb.HELP,
        Verb.ABOUT,
    }
)
# These carry the user's own words: the text of a reminder, the name of a song. Unknown words belong there.
_OWN_WORDS = frozenset({Verb.REMIND, Verb.PLAY, Verb.SEARCH, Verb.REMEMBER, Verb.FORGET, Verb.RECALL})
# Read only when nothing else is said, so there is nothing left to look for.
_NOTHING_ELSE = frozenset(
    {
        *(Verb.POWER, Verb.ALLOW, Verb.GREET, Verb.SEND, Verb.MAIL, Verb.AGENDA, Verb.WEATHER, Verb.UNREMIND),
        *(Verb.RECKON, Verb.SWITCH),
    }
)
# What the grammar asks back about by itself, better than a model would, because it is about things that are there:
# "which of these two?", "what about it?". A name that nothing goes by is no such question. "The last file I
# downloaded" was taken for File Explorer, and "my portfolio" asked for its address, although a model was there.
ASKED_BACK = frozenset({"ambiguous", "bare", "unsure"})
_TAB = frozenset({"new", "tab", "nouvel", "onglet", "jdid", "jdida"})
_FIGURES = re.compile(r"[\d.,:%/+-]+")
_SIGNS = frozenset({",", ".", "!", "?", ":", ";"})
_ALSO_KNOWN = frozenset({"port", "ports"}) | lex.YES_OR_NO
_RUNS = frozenset({"running", "runs", "started", "tourne", "tournent", "khddam", "khddamin"})
# What may follow “scroll”: which way, and how far.
_WAYS = frozenset(
    {
        *("up", "down", "a", "an", "the", "to", "of", "bit", "lot", "little", "more", "again", "page", "pages"),
        *("top", "bottom", "please", "en", "bas", "haut", "vers", "de", "du", "le", "la", "l", "un", "une", "d"),
        *("d'une", "peu", "beaucoup", "encore", "jusqu", "jusqu'en"),
        *("lfo9", "fo9", "lfou9", "fou9", "lte7t", "te7t", "lt7t", "lfw9", "chwiya", "bezzaf", "3afak", "liya"),
    }
)


# “One of their songs”, “another one”, « une autre », `wa7da khra`: only somebody who heard what came before knows what
# that is. Looked for word by word, “play another one” put on a song of that name.
_LEANS = re.compile(
    r"\b(?:one of|some of|(?:an)?other(?: one)?|(?:the )?(?:same|first|second|third|next|last|previous) (?:one|song|video)|"
    r"the same|that one|this one|them|their|theirs|his|her|hers|by (?:him|her|them)|"
    r"(?:une?|l[ae']) ?(?:autre|m[êe]me|deuxi[èe]me|premi[èe]re?|suivante?)|celui|celle|leurs?|ses|d'eux|d'elle|de lui|"
    r"dyal(?:hom|ha|o|ou|u)|(?:wa7da|we7da|wahda|chi)? ?(?:khra|akhra|okhra|khor|akhor)|b7alha|b7alo|nefs|wan of)\b"
    r"|وان\s?(?:اوف|أوف|وف)|(?<!\w)(?:ديالهم|ديالها|ديالو|ديالهوم|أخرى|اخرى|خرى|آخر|اخر|أخر|خور|نفس|بحالها|بحالو)(?!\w)",
    re.IGNORECASE,
)
_NAMED = frozenset({Verb.PLAY, Verb.SEARCH})


def leans(goals: Sequence[Goal]) -> bool:
    """Whether what is to be played or looked for can only be known from what was said before, or was said in two halves."""
    named = [goal for goal in goals if goal.verb in _NAMED]
    return (
        any(_LEANS.search(goal.text or "") or goal.text == "it" for goal in named)
        or sum(goal.verb is Verb.PLAY for goal in goals) > 1
    )


def strangers(grammar: Grammar, text: str) -> list[str]:
    """The words of a sentence that no rule of the grammar has a use for."""
    read = written.tokens_of(with_digits(text), grammar.things.knows)
    services = service_names()
    return [
        key
        for key in (word.key for word in grammar.without_the_other(without_wake_word(list(read.words))))
        if not (
            key in written.LISTED
            or key in _SIGNS
            or key in _ALSO_KNOWN
            or _FIGURES.fullmatch(key)
            or key in topics.COMPUTER
            or grammar.things.knows(key)
            or services.knows(key)
            or verbs.begins_an_order(key)
            or verbs.in_darija(key)
        )
    ]


def plain(grammar: Grammar, reading: Understanding) -> bool:
    """Whether the grammar read this sentence whole, and it asks for nothing but plain actions."""
    goals, things = reading.goals, grammar.things
    if not goals or reading.unclear or reading.refused or reading.doubt or reading.trigger or leans(goals):
        return False
    folders = [goal for goal in goals if _a_folder(goal, reading.text)]
    motions = [goal for goal in goals if _a_motion(grammar, goal)]
    if any(goal.verb not in PLAIN and goal not in folders and goal not in motions for goal in goals):
        return False
    # "Search the web for…" wants an answer. "Search YouTube for…" wants the page, and so does whoever names a search field.
    looks = [goal for goal in goals if goal.verb is Verb.SEARCH and goal.destination != "here"]
    if any(not (goal.target and goal.target.kind is Kind.SITE) for goal in looks):
        return False
    # “Shut down the computer when the download is done” names no program that is called “when download done”.
    if any(things.is_unknown(goal.target) for goal in goals):
        return False
    if goals and all(goal.target and (goal.target.kind, goal.target.id) == (Kind.MACHINE, "nexus") for goal in goals):
        return True  # “Is it my Wi-Fi or my computer?”: every word of it was looked at before it was read as that
    # Which automation is meant is no concern of the answer: it names them all, and says where they are changed.
    listed = [goal for goal in goals if goal.verb is Verb.ABOUT and goal.text == "automations"]
    own = all(goal.verb in _OWN_WORDS | _NOTHING_ELSE or goal in [*motions, *listed] for goal in goals)
    read = written.tokens_of(with_digits(reading.text), grammar.things.knows)
    words = grammar.without_the_other(list(read.words))
    said = {word.key for word in words}
    # "List" means the projects when nothing else is named. "Which files are in my downloads?" names something else.
    if any(goal.verb is Verb.LIST for goal in goals) and not said & (lex.PROJECT_WORDS | _RUNS):
        return False
    joined = sum(1 for word in words if word.key in lex.JOINERS)
    if joined >= len(goals) + reading.merged and not own:
        return False
    named = {key for goal in [*folders, *motions] for key in keys(goal.text or "")}
    named |= {key for goal in goals for target in (goal.target, goal.using) for key in things.spelled(target)}
    # An address that is spelled out is its own name.
    named |= {goal.target.label.casefold() for goal in goals if goal.target and goal.target.kind is Kind.ADDRESS}
    named |= lex.CALLED if folders else frozenset()
    named |= _TAB if reading.merged else frozenset()
    closed = any(goal.verb is Verb.STOP and goal.target and goal.target.kind is Kind.SITE for goal in goals)
    named |= OF_A_SITE if closed else frozenset()
    named |= topics.LOUDNESS if any(goal.verb is Verb.VOLUME for goal in goals) else frozenset()
    # “Play Imagine and close Notepad”: the words of the first order are its own, whatever they are.
    named |= {key for goal in goals if goal.verb is Verb.SWITCH or goal.verb in _OWN_WORDS for key in keys(goal.source)}
    return own or not set(strangers(grammar, reading.text)) - named


def _a_motion(grammar: Grammar, goal: Goal) -> bool:
    """“Scroll down”, “click Save”, “type hello”: one motion in the window in front, and no task.

    “Write” is one only when it says exactly what to type. What follows it is nearly always to be made up first: a
    letter, a script, an e-mail.
    """
    order = control.read(goal.text or "") if goal.verb is Verb.CONTROL else None
    if order is None:
        return False
    match order.motion:
        case "type":
            return order.exact
        case "click":
            named = keys(order.text)
            return len(named) <= 5 and not lex.JOINERS & set(named)
        case "scroll":
            return set(keys(goal.text or "")[1:]) <= _WAYS
        case "focus" | "minimise" | "maximise":
            return not strangers(grammar, order.text)
        case _:
            return True


def _a_folder(goal: Goal, text: str) -> bool:
    """“Create a folder called Work on my desktop”: a name of a few words, and a place that is known.

    The name has to be given as one. “A folder for each month in my documents” reads the same to the grammar, and
    asks for twelve of them.
    """
    if goal.verb is not Verb.CREATE or goal.target is None or goal.target.kind is not Kind.PATH or not goal.text:
        return False
    given = bool(lex.CALLED & set(keys(text))) or (" " not in goal.text and goal.text[:1].isupper())
    return given and len(goal.text.split()) <= 3
