"""Which sentences the grammar may act on by itself when a language model is there to think.

The grammar is fast and exact for what it was written for: open this, close that, louder, pause,
start the backend, remind me. It is also greedy: it finds an order in a sentence that says more than
the order, and drops the rest without a word. So with a model at hand it keeps only what it reads
whole. A sentence goes to the grammar when every goal is of a plain kind and nothing in it is left
unread: no word the grammar does not know, and no "and" behind which a second order was lost.
Everything else is for the model, which can ask, look things up and take several steps.
"""

import re

from nexus.domain.language import lexicon as lex
from nexus.domain.language import tokens as written
from nexus.domain.language import verbs
from nexus.domain.language.grammar import Grammar, without_wake_word
from nexus.domain.language.names import service_names
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.types import Kind, Understanding, Verb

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
        Verb.MEDIA,
        Verb.PLAY,
        Verb.SEARCH,
        Verb.REMIND,
        Verb.REMEMBER,
        Verb.FORGET,
        Verb.RECALL,
        Verb.LIST,
        Verb.REVIEW,
        Verb.BRIEF,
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
# What the grammar asks back about by itself, better than a model would: "which one?", "where?".
ASKED_BACK = frozenset({"ambiguous", "bare", "unsure", "undefined", "nowhere", "missing", "no_project"})
_FIGURES = re.compile(r"[\d.,:%/+-]+")
_SIGNS = frozenset({",", ".", "!", "?", ":", ";"})
_ALSO_KNOWN = frozenset({"port", "ports"})
_RUNS = frozenset({"running", "runs", "started", "tourne", "tournent", "khddam", "khddamin"})


def strangers(grammar: Grammar, text: str) -> list[str]:
    """The words of a sentence that no rule of the grammar has a use for."""
    read = written.tokens_of(with_digits(text), grammar.things.knows)
    services = service_names()
    return [
        key
        for key in (word.key for word in without_wake_word(list(read.words)))
        if not (
            key in written.LISTED
            or key in _SIGNS
            or key in _ALSO_KNOWN
            or _FIGURES.fullmatch(key)
            or grammar.things.knows(key)
            or services.knows(key)
            or verbs.begins_an_order(key)
            or verbs.in_darija(key)
        )
    ]


def plain(grammar: Grammar, reading: Understanding) -> bool:
    """Whether the grammar read this sentence whole, and it asks for nothing but plain actions."""
    goals = reading.goals
    if not goals or reading.unclear or reading.refused or reading.doubt or reading.trigger:
        return False
    if any(goal.verb not in PLAIN for goal in goals):
        return False
    # "Search the web for…" wants an answer. "Search YouTube for…" wants the page.
    if any(goal.verb is Verb.SEARCH and not (goal.target and goal.target.kind is Kind.SITE) for goal in goals):
        return False
    own = all(goal.verb in _OWN_WORDS for goal in goals)
    read = written.tokens_of(with_digits(reading.text), grammar.things.knows)
    said = {word.key for word in read.words}
    # "List" means the projects when nothing else is named. "Which files are in my downloads?" names something else.
    if any(goal.verb is Verb.LIST for goal in goals) and not said & (lex.PROJECT_WORDS | _RUNS):
        return False
    joined = sum(1 for word in read.words if word.key in lex.JOINERS)
    if joined >= len(goals) and not own:
        return False
    return own or not strangers(grammar, reading.text)
