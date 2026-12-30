"""Reads an order without a model.

The sentence is cut into clauses. In each one, the words around the order are set aside, one verb is found, and the
rest is matched to things that exist or were mentioned a moment ago. Whatever has a meaning and was not used is kept
as doubt: with any doubt the reading may miss the point, and somebody else is asked.
"""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise

from nexus.domain.clock import now
from nexus.domain.language import arabic, control, known, reckoning, reminding, searching, sending, today, topics
from nexus.domain.language import lexicon as lex
from nexus.domain.language.forgetting import turned_round
from nexus.domain.language.frame import SMALL, Frame, frame, without_tail
from nexus.domain.language.known import PLAYERS, STARTS
from nexus.domain.language.moment import moment_in, when_it_is_to_be
from nexus.domain.language.names import Match, Named
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.request import only_asks
from nexus.domain.language.sounds import bones
from nexus.domain.language.switches import switch_in
from nexus.domain.language.text import Word, find_phrase, keys, original, quoted
from nexus.domain.language.things import (
    ABSENT,
    OPENABLE,
    Catalogue,
    Context,
    Things,
    is_environment,
    is_path,
    meaningful,
)
from nexus.domain.language.tokens import tokens_of
from nexus.domain.language.tongue import language_in, language_of
from nexus.domain.language.types import (
    Goal,
    Kind,
    Language,
    Reason,
    Schedule,
    Target,
    Trigger,
    Unclear,
    Understanding,
    Verb,
)
from nexus.domain.language.verbs import Opening, begins_an_order, opening_at
from nexus.domain.language.when import duration, find_trigger

__all__ = ["Catalogue", "Context", "Grammar", "language_of"]

# The rest of the sentence belongs to these verbs: "remember that I start at 9 and stop at 5".
_TAKES_REST = {Verb.REMEMBER, Verb.FORGET, Verb.RECALL, Verb.REMIND, Verb.ASK, Verb.REVIEW}
_DICTATED = {Verb.SEARCH, Verb.FIND, Verb.PLAY, Verb.CREATE}
_BELONGS = frozenset({"of", "for", "de", "du", "pour", "dyal", "in", "dans", "l", "f"})
_ON = frozenset(["on", "in", "sur", "dans", "f", "fi", "3la", "at", "with", "using", "via", "avec", "b"])
# With these a place is said, and with those what is to be written there.
_WHERE = frozenset(["in", "inside", "on", "dans", "sur", "f", "fi"])
_WRITES = frozenset(
    [
        *(
            "write",
            "type",
            "add",
            "put",
            "enter",
            "fill",
            "draft",
            "note",
            "ecris",
            "ecrire",
            "ecrivez",
            "tape",
            "saisis",
        ),
        *("ajoute", "ajouter", "rajoute", "mets", "remplis", "redige", "kteb", "ktb", "zid"),
    ]
)
_WEB = tuple(
    keys(phrase)
    for phrase in (
        *("on the web", "on the internet", "online", "the web", "the internet", "on internet", "in the browser"),
        *("sur internet", "sur le web", "sur le net", "en ligne", "dans le navigateur", "f internet", "f l'internet"),
        *("f navigateur", "f web", "f net", "web", "internet"),
    )
)
_OWN_FILES = tuple(
    keys(phrase)
    for phrase in (
        *(
            "in my files",
            "in my documents",
            "in my notes",
            "in my library",
            "on my computer",
            "on my pc",
            "in the files",
            "my files for",
            "my documents for",
            "my notes for",
            "my folders for",
        ),
        *("on this computer", "in my folders", "dans mes fichiers", "dans mes documents", "dans mes notes"),
        *("dans les fichiers", "sur mon ordinateur", "sur mon pc", "sur mon ordi", "f les fichiers dyali"),
        *("f les fichiers", "f fichiers dyali", "f lfichiers", "f l-fichiers", "f pc", "f l-pc", "f documents"),
    )
)
_MINE = frozenset(["my", "mon", "ma", "mes", "notre", "our"])
_MINE_AFTER = frozenset(["dyali", "dyalna"])
_MAKES = frozenset(["dir", "diri", "dirli", "fais", "fais-moi", "faire", "make", "new", "nouveau", "zid", "bghit"])
# How an order for a window is said when its name had to be found by its sound.
_FOR_A_WINDOW = {"focus": "switch to {}", "minimise": "minimise {}", "maximise": "maximise {}"}
# A bare name of one of these just opens: there is nothing else one does with a website or a folder.
_OPEN_ON_SIGHT = frozenset({Kind.SITE, Kind.ADDRESS, Kind.PATH})


@dataclass(frozen=True, slots=True)
class _Clause:
    verb: Verb | None
    language: Language | None
    frame: Frame
    # What follows the verb, or all that is left when there is none.
    body: tuple[Word, ...]
    whole: tuple[Word, ...]


@dataclass(slots=True)
class _Read:
    """What one clause came to."""

    goals: list[Goal] = field(default_factory=list)
    unclear: list[Unclear] = field(default_factory=list)
    doubt: tuple[str, ...] = ()

    @classmethod
    def goal(cls, verb: Verb, source: str, doubt: tuple[str, ...] = (), **details: object) -> "_Read":
        return cls([Goal(verb=verb, source=source, **details)], doubt=doubt)

    @classmethod
    def why(cls, source: str, reason: Reason, goal: Goal | None = None, **details: object) -> "_Read":
        return cls(unclear=[Unclear(source=source, reason=reason, goal=goal, **details)])

    def add(self, other: "_Read") -> None:
        self.goals += other.goals
        self.unclear += other.unclear
        self.doubt += other.doubt


class Grammar:
    def __init__(self, catalogue: Catalogue) -> None:
        self.catalogue = catalogue
        self.things = Things(catalogue)
        self._darija = False
        self._at_set_times = False
        self._now = now().astimezone()

    # -- reading ------------------------------------------------------------------------------

    def read(self, text: str) -> Understanding:
        self._now = now().astimezone()
        said = turned_round(text)
        reading = self._reckoned(text) or self._later(said) or self._read(said)
        return reading if said == text else reading.model_copy(update={"text": text})

    def _reckoned(self, text: str) -> Understanding | None:
        """“What's 17% of 2350?”, “how many days until 14 March?”, and “and of 3000?” right after."""
        last, language = self.catalogue.context.day, language_of(text)
        before = last.text or "" if last and last.verb is Verb.RECKON and last.destination == "sum" else ""
        found = reckoning.read(text, language, self._now, before)
        if found is None:
            return None
        goal = Goal(verb=Verb.RECKON, text=found.about, destination=found.unit, source=text)
        return Understanding(text=text, language=language, goals=(goal,))

    def _later(self, text: str) -> Understanding | None:
        """“Open Spotify tomorrow at 8”, “pause the music in 20 minutes”: one order, once, at another time.

        The time stands at an end of the sentence, and what is left without it has to be an order that is read whole.
        “Book a table for tomorrow at 8” is none, and a reminder has its time in itself.
        """
        said = with_digits(text)
        words = without_wake_word(list(tokens_of(said, self.things.knows).words))
        while words and (words[-1].is_break or words[-1].key in _PLEASE):
            words.pop()
        found = when_it_is_to_be(words, self._now)
        if found is None or find_trigger(words):
            return None
        at, first, last = found
        rest = original(said, words[:first] if first else words[last:])
        reading = self._read(rest) if rest else None
        if reading is None or reading.unclear or reading.doubt or reading.refused or not reading.goals:
            return None
        if not all(_can_wait(goal, original(said, words[first:last])) for goal in reading.goals):
            return None
        if any(self.things.is_unknown(goal.target) for goal in reading.goals):
            return None
        once = Schedule(on=f"{at:%Y-%m-%d}", at=(f"{at:%H:%M}",))
        return reading.model_copy(update={"text": text, "trigger": once})

    def _read(self, text: str) -> Understanding:
        said, text = text, _without_preamble(with_digits(text))
        read = tokens_of(text, self.things.knows)
        self._darija = read.darija
        tokens = self.without_the_other(without_wake_word(list(read.words)))
        language = language_in(tokens)
        trigger: Trigger | None = None
        found = find_trigger(tokens)
        if found and self._has_order(tokens[: found.start], tokens[found.end :]):
            trigger = found.trigger
            tokens = _trim(tokens[: found.start]) + _trim(tokens[found.end :])
        self._at_set_times = trigger is not None
        whole, refused = _Read(), []
        mentioned = self._mentioned(tokens)
        recent = list(self.catalogue.context.recent)
        clauses = list(self._clauses(tokens))
        self._is_all = len(clauses) == 1
        for clause in clauses:
            language = clause.language or language
            part = self._read_clause(text, clause, mentioned, recent)
            if played := self._played_next(text, clause, part, whole.goals):
                part = played
            if clause.frame.refuses and part.goals:
                refused += part.goals
                continue
            whole.add(part)
            recent = [goal.target for goal in reversed(part.goals) if goal.target] + recent
        goals = _joined(asked := list(dict.fromkeys(whole.goals)), self.things.is_browser)
        return Understanding(
            text=said,
            language=language_in(read.words, fallback=language),
            goals=tuple(goals),
            merged=len(asked) - len(goals),
            unclear=tuple(_answered(whole.unclear, whole.goals)),
            doubt=tuple(dict.fromkeys(whole.doubt)),
            refused=tuple(refused),
            trigger=trigger,
        )

    def without_the_other(self, tokens: list[Word]) -> list[Word]:
        """`open YouTube in Chrome, not in Edge`: the program that is not wanted is no part of the order. Neither is “in a new
        tab”, where every page opens."""
        said = [word.key for word in tokens]
        for phrase in _IN_A_TAB:
            if (at := find_phrase(said, phrase)) > 1:
                return self.without_the_other([*tokens[:at], *tokens[at + len(phrase) :]])
        for index in range(1, len(said)):
            if said[index] not in _NOT:
                continue
            at = index + 1
            while at < len(said) and said[at] in _BEFORE_A_NAME:
                at += 1
            other = next((match for match in self.things.programs(said[at : at + 3]) if match.start == 0), None)
            if other is None:
                continue
            while index and (tokens[index - 1].is_break or said[index - 1] in lex.JOINERS | _BUT):
                index -= 1
            return self.without_the_other([*tokens[:index], *tokens[at + other.end :]])
        return tokens

    def _has_order(self, before: Sequence[Word], after: Sequence[Word]) -> bool:
        """A schedule needs a command beside it. "What happens every day?" is a question."""
        return any(
            clause.verb and clause.verb not in {Verb.REMEMBER, Verb.FORGET}
            for part in (before, after)
            for clause in self._clauses(_trim(part))
        )

    def _mentioned(self, tokens: Sequence[Word]) -> str | None:
        """The one project this sentence names, for "the backend" and "my project"."""
        found = self.things.projects.matches([word.key for word in tokens])
        return found[0].named.id if len(found) == 1 else None

    # -- clauses ------------------------------------------------------------------------------

    def _opening(self, tokens: Sequence[Word], index: int) -> tuple[Frame, Opening | None]:
        """What stands before the order at `index`, and the verb behind it if there is one."""
        plain = [word.key for word in tokens]
        around = frame(plain, index, lambda at: opening_at(plain, at, self._darija) is not None)
        return around, opening_at(plain, around.end, self._darija)

    def _clauses(self, tokens: Sequence[Word]) -> list[_Clause]:
        breaks = [after for index in range(len(tokens)) if (after := _after_break(tokens, index))]
        for at in (0, *breaks):
            # “Open YouTube, type lofi in the search bar and press Enter”: what is typed is no word of the lists.
            begins = self._opening(tokens, at)[0].end
            if typed := searching.typed(tokens[begins:], self._site_at):
                end = begins + typed.size
                around = (self._clauses(_trim(part)) if _trim(part) else [] for part in (tokens[:at], tokens[end:]))
                return [*next(around), self._clause(tokens[at:end]), *next(around)]
            if at and searching.typed_there(tokens[begins:]) and self._names_a_search(tokens[:at]):
                return [*self._clauses(_trim(tokens[:at])), *self._clauses(tokens[at:])]
        clauses: list[_Clause] = []
        start = index = 0
        _, opening = self._opening(tokens, 0)
        while index < len(tokens):
            index += 1
            if opening and (opening.verb in _TAKES_REST or self._is_dictated(tokens[start : index + 3], opening)):
                index = len(tokens)
                break
            after = _after_break(tokens, index)
            if after is None:
                continue
            _, following = self._opening(tokens, after)
            ends = tokens[index].is_break and index + 1 < len(tokens) and tokens[index].key not in {",", ":", "."}
            both = _is_whole(tokens[after:]) and (opening is not None or _is_whole(tokens[start:index]))
            if following is None and not ends and not both:
                continue
            clauses.append(self._clause(tokens[start:index]))
            start = index = after
            opening = following
        clauses.append(self._clause(tokens[start:]))
        said = [clause for clause in clauses if any(not word.is_break for word in clause.whole)]
        # "Bro," and "please" on their own ask for nothing.
        asked = [clause for clause in said if clause.verb or clause.body]
        if len(asked) > 1 and all(word.key in lex.YES_OR_NO or word.is_break for word in asked[0].whole):
            # “No, put it back”: the “no” is about what went before.
            asked.pop(0)
        return asked or said

    @staticmethod
    def _is_dictated(tokens: Sequence[Word], opening: Opening) -> bool:
        """`search for how to open a file and close it`: the words of a question are not orders."""
        if opening.verb is not Verb.SEARCH:
            return False
        plain = [word.key for word in tokens]
        return any(find_phrase(plain, keys(phrase)) >= 0 for phrase in ("for how", "how to", "comment", "kifach"))

    def _clause(self, tokens: Sequence[Word]) -> _Clause:
        whole = tuple(_trim(tokens))
        around, opening = self._opening(whole, 0)
        begin = around.end + (opening.size if opening else 0)
        rest = list(whole[begin:])
        if opening and rest and rest[0].key == "pas":
            around = Frame(around.end, around.wants, around.told, True, around.corrects, around.addressed)
            rest = rest[1:]
        verb = opening.verb if opening else None
        if verb not in _TAKES_REST:
            rest = rest[: without_tail([word.key for word in rest], dictated=verb in _DICTATED)]
        return _Clause(verb, opening.language if opening else None, around, tuple(_trim(rest)), whole)

    # -- one clause ---------------------------------------------------------------------------

    def _read_clause(self, text: str, clause: _Clause, mentioned: str | None, recent: list[Target]) -> _Read:
        source, verb = original(text, clause.whole), clause.verb
        whole = [word.key for word in clause.whole]
        project = mentioned or self.catalogue.current
        if _is_greeting(whole):
            return _Read.goal(Verb.GREET, source)
        if (which := reminding.takes_back(text, clause.whole[clause.frame.end :])) is not None:
            return _Read.goal(Verb.UNREMIND, source, text=which)
        if reminding.asks_which(clause.whole):
            return _Read.goal(Verb.AGENDA, source, text="reminders")
        file = sending.for_the_phone(clause.whole[clause.frame.end :], self.catalogue.context.on_the_phone)
        if file is not None:
            return self._send(file, source, recent)
        typed = searching.typed(clause.whole[clause.frame.end :], self._site_at)
        if typed and (looked := self._typed_there(text, typed, source, recent)):
            return looked
        opened = recent[: len(recent) - len(self.catalogue.context.recent)]
        if opened and opened[0].id in _LOOKS and (words := searching.typed_there(clause.whole[clause.frame.end :])):
            return _Read.goal(Verb.SEARCH, source, target=opened[0], text=quoted(source) or original(text, words))
        # “Is the Wi-Fi on?” turns nothing.
        if not only_asks(source) and (switch := switch_in(whole, self.catalogue.context.switched)):
            return _Read.goal(Verb.SWITCH, source, text=switch.action, destination=switch.value)
        if verb is None and _is_thanks(whole):
            return _Read.goal(Verb.GREET, source, text="thanks")
        if asked := self._of_the_day(clause):
            return _Read([_asks_of_the_day(one, source) for one in asked])
        if verb in _TAKES_REST:
            return self._dictation(text, verb, clause, source)
        if verb is not Verb.CREATE and _makes_a_folder(whole):
            return self._create(text, clause, source)
        if about := self._about(clause, whole, source, mentioned):
            return about
        if (
            verb is None
            and _RUNNING & set(whole)
            and (self.things.services.matches(whole) or _role(whole) or self.things.projects.matches(whole))
        ):
            # "Is PostgreSQL running?", "wach l-backend khddam?"
            return self._lifecycle(text, Verb.CHECK, clause, source, project, recent)
        if verb is None and (program := _asked_program(whole)) and not _role(whole):
            # "Is Chrome open?" names a program that no catalogue holds.
            program = self._program(clause.whole, program)
            target = Target(kind=Kind.PROCESS, id=program, label=program)
            return _Read.goal(Verb.CHECK, source, target=target)
        if verb is Verb.STOP and not meaningful([word.key for word in clause.body]) and not clause.body:
            return _Read.goal(Verb.CANCEL, source)
        if verb is None or verb in {Verb.CREATE, Verb.STOP, Verb.OPEN, Verb.MOVE, Verb.RESTART}:
            words = clause.whole[clause.frame.end :]
            order = control.read(spoken := original(text, words) or source)
            if order is None or order.motion != "type":  # what is typed is kept to its last word
                spoken = original(text, words[: without_tail([word.key for word in words])]) or source
                order = control.read(spoken)
            # “Close this” is about what was just opened, if anything was.
            named = order and order.motion == "close" and order.text == "this"
            before = named and self.things.meant([word.key for word in clause.body], Verb.STOP, recent)
            if order and not before and not (verb is Verb.CREATE and "note" in whole):
                return _Read.goal(Verb.CONTROL, source, text=self._window(order, spoken))
        if verb is None:
            return self._without_verb(text, clause, source, recent)
        return self._with_verb(text, verb, clause, source, project, recent)

    def _of_the_day(self, clause: _Clause) -> list[today.Asked]:
        """“Check my mail”, “show me my meetings”: such a question may begin like an order. And “and tomorrow?”, “read the
        first one”, which go on with the one that was answered just now."""
        if clause.verb not in _TAKES_REST - {Verb.ASK} and not today.tells(clause.whole):
            asked = today.questions(clause.whole) or today.questions(clause.whole[clause.frame.end :])
            if asked:
                return asked
        # “First, open Chrome” is not about the first e-mail.
        last = self.catalogue.context.day if self._is_all else None
        match last:
            case Goal(verb=Verb.MAIL):
                before = today.Asked("mail")
            case Goal(verb=Verb.AGENDA):
                before = today.Asked("agenda", last.text or "")
            case Goal(verb=Verb.WEATHER):
                before = today.Asked("weather", last.destination or "", last.text or "")
            case _:
                return []
        following = today.goes_on(clause.whole, before, self.catalogue.context.asked_for_a_city)
        return [following] if following else []

    def _about(self, clause: _Clause, whole: list[str], source: str, mentioned: str | None) -> _Read | None:
        """The sound, the machine, the time and NEXUS itself: their words may stand in any order."""
        verb = clause.verb
        if topics.automations(whole):
            return _Read.goal(Verb.ABOUT, source, text="automations")
        if power := self._power(clause, source):
            return power
        if topics.allows_the_screen(whole):
            return _Read.goal(Verb.ALLOW, source, text="screen")
        if verb is Verb.EXPLAIN or (verb is None and _names_an_error(whole)):
            on_screen = any(key in {"screen", "ecran", "l-ecran", "window", "fenetre"} for key in whole)
            return _Read.goal(Verb.EXPLAIN, source, text="screen" if on_screen else "logs", project=mentioned)
        if topics.looks_at_the_screen(whole):
            return _Read.goal(Verb.LOOK, source)
        last = self.catalogue.context.last
        played = bool(last) and last[-1].verb in {Verb.PLAY, Verb.MEDIA}
        # “Play next” was a search for a song of that name.
        if (played or verb is Verb.PLAY) and topics.next_one(whole):
            return _Read.goal(Verb.MEDIA, source, text="next")
        if on := topics.music_on(whole):
            return self._music_on(source, on == "again", bool(lex.SOME & set(whole)))
        # “Play some music tomorrow at 9” names no loudness, and neither does “in 20 minutes”.
        timed = duration(clause.whole) or today.names_a_day(" ".join(word.text for word in clause.whole))
        if (
            verb not in {Verb.CREATE, Verb.SEARCH, Verb.MOVE, Verb.DELETE}
            and (volume := topics.volume(whole))
            and not timed
        ):
            return _Read.goal(Verb.VOLUME, source, text=volume.action, minutes=volume.amount)
        if verb in {None, Verb.STOP, Verb.OPEN, Verb.PLAY, Verb.START} and (media := topics.media(whole)):
            return _Read.goal(Verb.MEDIA, source, text=media)
        if port := _port_question(whole):
            return _Read.goal(Verb.REPORT, source, target=Target(kind=Kind.PORT, id=str(port), label=f"port {port}"))
        if verb in {None, Verb.OPEN, Verb.CHECK, Verb.START, Verb.STOP} and (topic := topics.about(whole)):
            return _Read.goal(Verb.ABOUT, source, text=topic)
        if verb is Verb.PLAY and topics.about(whole) == "microphone":
            # `wach katsme3ni`: the verb of "let me hear" is also the verb of "do you hear me".
            return _Read.goal(Verb.ABOUT, source, text="microphone")
        if verb in {None, Verb.CHECK, Verb.OPEN, Verb.FIND, Verb.LIST} and (moment := topics.moment(whole)):
            return _Read.goal(Verb.REPORT, source, target=Target(kind=Kind.MACHINE, id=moment, label=str(moment)))
        if verb in {None, Verb.CHECK, Verb.LIST, Verb.OPEN, Verb.FIND} and (reading := self._reading(whole)):
            return _Read.goal(Verb.REPORT, source, target=Target(kind=Kind.MACHINE, id=reading, label=reading))
        return None

    def _power(self, clause: _Clause, source: str) -> _Read | None:
        """`shut down the computer in 20 minutes`: what to do with it, and after how long."""
        if any(first.key in _ASKS_ITSELF and then.key == "i" for first, then in pairwise(clause.whole)):
            return None
        words, wait = _without_delay(clause.whole[clause.frame.end :], self._now)
        action = topics.power(words)
        if action is None and clause.verb and topics.the_computer(_without_delay(clause.body, self._now)[0]):
            action = _POWER_BY_VERB.get(clause.verb)
        minutes = wait if action in {"shut down", "restart"} else None
        if action is None or (wait and not minutes):
            return None
        return _Read.goal(Verb.POWER, source, text=action, minutes=minutes)

    def _reading(self, whole: list[str]) -> str | None:
        """Which reading of the machine this asks for, when it is the machine that it is about."""
        found = topics.machine(whole)
        if found is None or self.things.projects.matches(whole) or self.things.services.matches(whole):
            return None
        # “Is Chrome running on my PC?” is about Chrome. “How much memory does Chrome use?” is answered by the reading.
        return None if found == "machine" and self.things.apps(whole) else found

    # -- with a verb --------------------------------------------------------------------------

    def _with_verb(
        self, text: str, verb: Verb, clause: _Clause, source: str, project: str | None, recent: list[Target]
    ) -> _Read:
        said = [word.key for word in clause.body]
        if verb in {Verb.START, Verb.OPEN} and (played := self._put_on(text, clause, source)):
            return played
        match verb:
            case Verb.PREPARE:
                return self._prepare(clause, said, source, project, recent)
            case Verb.CHECK | Verb.START | Verb.STOP | Verb.RESTART:
                return self._lifecycle(text, verb, clause, source, project, recent)
            case Verb.OPEN:
                return self._open(text, clause, source, project, recent)
            case Verb.SEARCH | Verb.FIND:
                return self._look(text, verb, clause, source, recent)
            case Verb.PLAY:
                return self._play(text, list(clause.body), source)
            case Verb.CREATE:
                return self._create(text, clause, source)
            case Verb.MOVE | Verb.DELETE | Verb.ORGANISE:
                return self._files(text, verb, clause, source, recent)
            case Verb.LIST:
                return _Read.goal(verb, source, text=_list_of(said))
            case Verb.CANCEL if set(meaningful(said)) - _WHAT_GOES_ON:
                # “Cancel the meeting tomorrow” is about a meeting, and not about what NEXUS is doing.
                return _Read.why(source, "no_target", Goal(verb=verb, source=source))
            case _:
                return _Read.goal(verb, source)

    def _dictation(self, text: str, verb: Verb | None, clause: _Clause, source: str) -> _Read:
        """The user's own words, kept as they are."""
        rest = original(text, clause.body)
        if verb is Verb.REMIND:
            return self._remind(text, clause, source)
        if verb in {Verb.REVIEW, Verb.RECALL}:
            return _Read.goal(verb, source, text=rest or None)
        if not rest or verb is None:
            return _Read.why(source, "no_target")
        if verb is Verb.REMEMBER and _MEMORY_LANE.match(source):
            return _Read.why(source, "no_action")
        return _Read.goal(verb, source, text=rest)

    # -- without a verb -----------------------------------------------------------------------

    def _without_verb(self, text: str, clause: _Clause, source: str, recent: list[Target]) -> _Read:
        """A bare name, a question, a correction, or something for a model."""
        said = [word.key for word in clause.body]
        after = self._verb_after_name(text, clause, source, recent)
        if after:
            return after
        if said and said[0] in _WHERE and _WRITES & set(said):
            # “In Notepad, write a list”, « dans le bloc-notes, écris bonjour »: a place, and then something for a model.
            return _Read.why(source, "no_action")
        if self.catalogue.context.asked or (_tells_of_himself(clause.whole) and not clause.frame.wants):
            return _Read.why(source, "no_action")
        if len(said) == 1 and (written := self.things.written(said, [word.text for word in clause.body])):
            # An address or a path, written out and nothing else: there is one thing to do with it.
            return _Read.goal(Verb.OPEN, source, target=written[0])
        found = self.things.named(said, OPENABLE | {Kind.SERVICE}) if said else None
        left = self.things.left(said, found.spent) if found else ()
        asks = _is_question(clause.whole)
        if found and (found.target or found.options or found.missing) and not left and found.score >= 87:
            goal = Goal(
                verb=self._usual(clause.frame, found.target), target=found.target, using=found.using, source=source
            )
            if found.options:
                return _Read.why(source, "ambiguous", goal, options=found.options)
            if found.missing:
                return _Read.why(source, "missing", goal, detail=found.missing)
            if self._is_meant(clause.frame, goal) or (goal.target and goal.target.kind in _OPEN_ON_SIGHT):
                return _Read([goal])
            return _Read.why(source, "bare", goal, options=(goal.target,) if goal.target else ())
        if is_environment(said) and clause.frame.wants:
            return self._prepare(clause, said, source, self.catalogue.current, recent)
        if asks:
            return _Read.goal(Verb.ASK, source, text=source)
        guess = None
        if found and found.target and found.score >= 100 and len(left) <= 2:
            guess = Goal(verb=Verb.OPEN, target=found.target, source=source)
        return _Read.why(source, "no_action", guess)

    def _verb_after_name(self, text: str, clause: _Clause, source: str, recent: list[Target]) -> _Read | None:
        """`Chrome, open it`, `YouTube 7ello liya`: the name comes first."""
        plain = [word.key for word in clause.body]
        for index in range(1, len(plain)):
            opening = opening_at(plain, index, self._darija)
            if opening is None or opening.verb not in {Verb.OPEN, Verb.START, Verb.STOP, Verb.CHECK, Verb.RESTART}:
                continue
            named = self.things.named(plain[:index])
            if named.target is None or self.things.left(plain[:index], named.spent):
                return None
            left = self.things.left(plain[index + opening.size :])
            verb = (
                Verb.OPEN if opening.verb is Verb.START and named.target.kind in {Kind.APP, Kind.SITE} else opening.verb
            )
            return _Read.goal(verb, source, left, target=named.target)
        return None

    def _usual(self, around: Frame, target: Target | None) -> Verb:
        """What is probably meant by a name alone: the same as last time after "no" and "also", else to open it."""
        last = self.catalogue.context.last
        verb = last[-1].verb if last else Verb.OPEN
        fits = {
            Verb.OPEN: OPENABLE,
            Verb.START: frozenset({Kind.PROJECT, Kind.SERVICE}),
            Verb.STOP: frozenset({Kind.APP, Kind.PROJECT, Kind.SERVICE}),
            Verb.CHECK: frozenset({Kind.PROJECT, Kind.SERVICE, Kind.APP}),
            Verb.PREPARE: frozenset({Kind.PROJECT}),
            Verb.RESTART: frozenset({Kind.PROJECT, Kind.SERVICE}),
        }
        if verb in fits and (target is None or target.kind in fits[verb]):
            return verb
        return Verb.CHECK if target and target.kind is Kind.SERVICE else Verb.OPEN

    def _is_meant(self, around: Frame, goal: Goal) -> bool:
        """Whether a bare name is an order: "I want Chrome", "no, Firefox", or one more stop on the way."""
        if goal.target and goal.target.kind is Kind.SERVICE and not self.catalogue.context.last:
            return False
        return around.wants or around.told or around.corrects or self.catalogue.context.navigating

    # -- opening ------------------------------------------------------------------------------

    def _open(self, text: str, clause: _Clause, source: str, project: str | None, recent: list[Target]) -> _Read:
        read = _Read()
        for segment in _segments(_after_correction(clause.body)) or [[]]:
            part = self._open_one(text, segment, source, project, recent)
            read.add(part)
            recent = [goal.target for goal in part.goals if goal.target] + recent
        return read

    def _open_one(
        self, text: str, segment: Sequence[Word], source: str, project: str | None, recent: list[Target]
    ) -> _Read:
        said, phrase = [word.key for word in segment], original(text, segment)
        wanted = Goal(verb=Verb.OPEN, text=phrase or None, source=source)
        if lex.MUSIC_WORDS & set(said) and not lex.FOLDER_WORDS & set(said):
            if (lex.PROGRAM_WORDS | {"player"}) & set(said) and not self.things.named(said, _PLACES).target:
                return self._music_app(phrase, wanted)
            return self._play(text, list(segment), source)
        written = self.things.written(said, [word.text for word in segment])
        if written and not self.things.projects.matches(said):
            target, at = written
            using = self.things.named(said[at + 1 :], frozenset({Kind.APP})).target if len(said) > at + 1 else None
            return _Read.goal(Verb.OPEN, source, target=target, using=using)
        role = _role(said)
        if role and role != "database":
            home = self._home(said, role, phrase, project, wanted)
            if isinstance(home, _Read):
                return home
            target = Target(kind=Kind.TASK, id=f"{home.id}:{role}", label=f"{role} of {home.label}")
            return _Read.goal(Verb.OPEN, source, target=target, project=home.id)
        found = self.things.named(said)
        if inside := self._in_a_project(said):
            return _Read.goal(Verb.OPEN, source, target=inside[1], using=inside[0])
        if found.target:
            left = self.things.left(said, found.spent)
            return _Read.goal(Verb.OPEN, source, left, target=found.target, using=found.using)
        if found.options:
            return _Read.why(phrase, "ambiguous", wanted, options=found.options)
        if found.missing:
            return _Read.why(phrase, "missing", wanted, detail=found.missing)
        if is_environment(said) and not self.things.left(said, _environment_at(said)):
            known = self.things.project(project)
            if known:
                return _Read.goal(Verb.PREPARE, source, target=known.target)
            return self._which_project(phrase, wanted.model_copy(update={"verb": Verb.PREPARE}))
        if meant := self.things.meant(said, Verb.OPEN, recent):
            return _Read.goal(Verb.OPEN, source, target=meant, using=found.using)
        if self.things.points(said):
            return _Read.why(phrase, "nowhere", wanted)
        if not meaningful(said):
            known = self.things.project(project) if set(said) & lex.PROJECT_WORDS else None
            if known:
                return _Read.goal(Verb.OPEN, source, target=known.target)
            if set(said) & lex.PROJECT_WORDS:
                return self._which_project(phrase, wanted)
            return _Read.why(source, "no_target", wanted)
        if played := self._played_there(text, segment, source):
            return played
        if name := _own_name(text, segment):
            # "My portfolio" means something to the user. NEXUS asks once what it is.
            return _Read.why(phrase, "undefined", wanted, detail=name)
        return _Read.why(phrase, "unknown_target", wanted)

    def _music_app(self, phrase: str, wanted: Goal) -> _Read:
        """“My music app”: the one that is here. NEXUS asks once when it knows none."""
        for name in ("spotify", "deezer", "youtube music", "apple music"):
            if (found := self.things.named(keys(name), frozenset({Kind.APP}))).target:
                return _Read.goal(Verb.OPEN, wanted.source, target=found.target)
        return _Read.why(phrase, "undefined", wanted, detail="music app")

    def _in_a_project(self, said: list[str]) -> tuple[Target, Target] | None:
        """`VS Code in my Canzi project`: the program comes first, and the project is what it opens."""
        for at in range(1, len(said) - 1):
            before, after = said[:at], said[at + 1 :]
            program = self.things.named(before, frozenset({Kind.APP})) if said[at] in _ON else None
            projects = self.things.projects.matches(after) if program and program.target else []
            if not program or not program.target or len(projects) != 1:
                continue
            spent = frozenset(range(projects[0].start, projects[0].end))
            if not self.things.left(before, program.spent) and not self.things.left(after, spent):
                return program.target, projects[0].named.target
        return None

    def _home(self, said: Sequence[str], role: str, phrase: str, project: str | None, goal: Goal) -> Named | _Read:
        """The project whose backend, frontend or worker is meant."""
        found = self.things.projects.matches(said)
        if len(found) == 1:
            return found[0].named
        if len(found) > 1:
            return _Read.why(phrase, "ambiguous", goal, options=_targets(found))
        if _unknown_owner(said, lex.ROLES[role]):
            return _Read.why(phrase, "unknown_target", goal)
        known = self.things.project(project)
        if known:
            return known
        holders = self._holders(role)
        return holders[0] if len(holders) == 1 else self._which_project(phrase, goal, holders)

    # -- playing and searching ----------------------------------------------------------------

    def _play(self, text: str, body: list[Word], source: str) -> _Read:
        """`play Imagine on YouTube`, `tle9 liya chi musique`."""
        colon = next((at for at, word in enumerate(body) if at and word.key == ":"), len(body))
        place, used, words = self._where([word for word in body[:colon] if word.key not in lex.TO_LISTEN])
        if place and place.kind is Kind.APP:
            place, used = None, place
        said = [word.key for word in words]
        if (place is None or place.id not in STARTS) and _is_a_game(said):
            return _Read.why(source, "no_action")
        if (name := original(text, body[colon + 1 :])) and not self._names_something(said):
            # “Play this song on YouTube: Lm3allem”
            return _Read.goal(Verb.PLAY, source, target=place, using=used, text=name)
        # « Mets la musique » and `khdem liya musique` are verbs with their object in them. In “YouTube Music” it is a name.
        music = lex.MUSIC_WORDS & {*said, *(set(keys(source)) - {word.key for word in body})}
        if (place or used) and not self.things.left(said) and not music:
            return _Read.goal(Verb.OPEN, source, target=place or used, using=used if place else None)
        # “Play some music tomorrow at 9” names no song either.
        when = moment_in(words, self._now)
        named = [key for at, key in enumerate(said) if not (when and when.exact and at in when.words)]
        if not self._names_something(named):
            if _VIDEO & set(named) and not music:
                there = place or self.things.named(["youtube"], frozenset({Kind.SITE})).target
                return _Read.goal(Verb.OPEN, source, target=there, using=used)
            return self._play_whatever(source, place, used, bool(music), bool(lex.SOME & set(named)))
        if music and _FAVOURITE & set(named):
            # What the user likes most stands in no rule. A model may have been told.
            return _Read.why(source, "no_song", Goal(verb=Verb.PLAY, target=place, using=used, source=source))
        found = self.things.named(said)
        if found.target and found.target.kind in {Kind.SITE, Kind.APP} and not self.things.left(said, found.spent):
            return _Read.goal(Verb.OPEN, source, target=found.target)
        if found.missing and not self.things.left(said, found.spent):
            return _Read.why(
                original(text, words), "missing", Goal(verb=Verb.OPEN, source=source), detail=found.missing
            )
        wanted = quoted(source) or _strip_filler(text, words, extra=lex.MUSIC_WORDS | _MADE_BY | _A_THING)
        return _Read.goal(Verb.PLAY, source, target=place, using=used, text=wanted)

    def _names_something(self, said: Sequence[str]) -> bool:
        """Whether more is said than “some music” or “this video”."""
        return bool(self.things.left([key for key in said if key not in lex.MUSIC_WORDS | lex.SOME | _VIDEO]))

    def _play_whatever(self, source: str, place: Target | None, used: Target | None, music: bool, some: bool) -> _Read:
        """No song was named. “Play the music” goes on with what was paused, “play it” with what was looked for, and “play
        some music” leaves it to NEXUS. Where it cannot start anything itself, it asks which."""
        if music and not some and self._was_paused():
            return _Read.goal(Verb.MEDIA, source, text="resume")
        before = next((goal.text for goal in reversed(self.catalogue.context.last) if goal.verb is Verb.SEARCH), None)
        if before and not some:
            return _Read.goal(Verb.PLAY, source, target=place, using=used, text=before)
        starts = (place is None or place.id in STARTS) and (used is None or self.things.is_browser(used))
        if starts and (music or some):
            return _Read.goal(Verb.PLAY, source, target=place, using=used, text=_WHATEVER)
        return _Read.why(source, "no_song", Goal(verb=Verb.PLAY, target=place, using=used, source=source))

    @staticmethod
    def _is_a_video(said: Sequence[str]) -> bool:
        """« Lance une vidéo de MrBeast », `dir liya chi video dyal MrBeast`."""
        at = next((at for at, key in enumerate(said) if key in _VIDEO), len(said))
        return at + 2 < len(said) and said[at + 1] in _MADE_BY and all(key in SMALL | lex.SOME for key in said[:at])

    def _was_paused(self) -> bool:
        last = self.catalogue.context.last
        return bool(last) and last[-1].verb is Verb.MEDIA and last[-1].text == "pause"

    def _music_on(self, source: str, again: bool, some: bool) -> _Read:
        """“Turn the music on”: the sound again after it was muted, the song again after it was paused, or else some music."""
        last = self.catalogue.context.last
        if last and last[-1].verb is Verb.VOLUME and last[-1].text == "mute":
            return _Read.goal(Verb.VOLUME, source, text="unmute", minutes=0.0)
        if again and not some:
            return _Read.goal(Verb.MEDIA, source, text="resume")
        return self._play_whatever(source, None, None, music=True, some=some)

    def _put_on(self, text: str, clause: _Clause, source: str) -> _Read | None:
        """« Mets du Coran sur YouTube », `dir liya Saad Lamjarred f YouTube`: a verb that opens anything, and there what it
        names is to be played. “Start Chrome on YouTube” names a program."""
        first = next((bones(word.key) for word in clause.whole[clause.frame.end :]), "")
        if first not in _PUTS_ON:
            return None
        place, _, words = self._where(list(clause.body))
        said = [word.key for word in words]
        if place is None and self._is_a_video(said):
            return self._play(text, list(clause.body), source)
        if place is None or place.id not in PLAYERS or not self.things.left(said):
            return None
        found = self.things.named(said)
        if found.target and found.score >= 100 and not self.things.left(said, found.spent):
            return None
        return self._play(text, list(clause.body), source)

    def _played_there(self, text: str, segment: Sequence[Word], source: str) -> _Read | None:
        """« Mets Drake sur Spotify », when nothing here goes by that name: it is to be played, whatever the verb."""
        place, _, words = self._where(list(segment))
        if place and place.id in PLAYERS and self.things.left([word.key for word in words]):
            return self._play(text, list(segment), source)
        return None

    def _played_next(self, text: str, clause: _Clause, part: _Read, before: Sequence[Goal]) -> _Read | None:
        """« Ouvre YouTube et mets Drake », “w khdem Cheb Khaled”: where music plays, a name is something to play,
        whatever the verb, unless it is exactly the name of something here."""
        opened = before[-1] if before and before[-1].verb is Verb.OPEN else None
        if opened is None or opened.target is None or opened.target.id not in PLAYERS:
            return None
        first = next((bones(word.key) for word in clause.whole[clause.frame.end :]), "")
        if clause.verb not in {Verb.START, Verb.OPEN} or first not in _PUTS_ON:
            return None
        weak = all(goal.target and goal.target.kind in {Kind.SITE, Kind.APP} for goal in part.goals)
        if not weak or {item.reason for item in part.unclear} - {"unknown_target", "ambiguous"}:
            return None
        said = [word.key for word in clause.body]
        found = self.things.named(said)
        if not self.things.left(said) or (found.score >= 100 and not self.things.left(said, found.spent)):
            return None
        return self._play(text, list(clause.body), original(text, clause.whole))

    def _look(self, text: str, verb: Verb, clause: _Clause, source: str, recent: list[Target]) -> _Read:
        """On the web, on one website, in the user's files, or for a project."""
        body = list(clause.body)
        typed = searching.typed(body, self._site_at, verb=False)
        if typed and (looked := self._typed_there(text, typed, source, recent)):
            return looked
        asked = clause.whole[clause.frame.end : len(clause.whole) - len(body)]
        place, used, words = self._where(body)
        if place is None and asked and asked[-1].key in _ON and (site := self._site_at(words)):
            # « Fais une recherche sur Google restaurants »: the verb ends where the place begins.
            place, words = site[0], words[site[1] :]
        if place is None and used is None and asked and asked[0].key.startswith("googl"):
            place = self.things.named(["google"], frozenset({Kind.SITE})).target
        said = [word.key for word in words]
        in_files = next((phrase for phrase in _OWN_FILES if find_phrase(said, phrase) >= 0), None)
        on_web = next((phrase for phrase in _WEB if find_phrase(said, phrase) >= 0), None)
        for phrase in (in_files, on_web):
            if phrase:
                at = find_phrase(said, phrase)
                words, said = words[:at] + words[at + len(phrase) :], said[:at] + said[at + len(phrase) :]
        maybe = verb is Verb.FIND or set(said) & lex.PROJECT_WORDS
        if maybe and not place and not in_files and (project := self._find_project(said, words, text, source)):
            return project
        mine = bool(said) and (said[0] in _MINE or said[-1] in _MINE_AFTER)
        if mine and len(said) > 1 and said[-1] in _MINE_AFTER:
            words = words[:-1]
        wanted = quoted(source) or _strip_filler(text, words, extra={"about", "sur", "3la"})
        if place is None and self.things.points([word.key for word in clause.whole]):
            place = next((target for target in recent if self._can_search(target)), None)
            wanted = quoted(source) or _strip_filler(text, [word for word in words if word.key not in _POINTS])
        if place and place.kind is Kind.APP:
            place, used = None, place
        if not wanted:
            if place:
                return _Read.goal(Verb.OPEN, source, target=place)
            return _Read.why(source, "no_target", Goal(verb=verb, source=source))
        opened = recent[: len(recent) - len(self.catalogue.context.recent)]
        if verb is Verb.FIND and not in_files and not mine and opened and opened[0].kind is Kind.SITE:
            verb = Verb.SEARCH  # “Go to YouTube and look for cats”
        if in_files or (verb is Verb.FIND and not place and not used and not on_web):
            return _Read.goal(Verb.FIND, source, text=wanted)
        if place or used or on_web:
            return _Read.goal(Verb.SEARCH, source, target=place, using=used, text=wanted)
        if mine:
            return _Read.goal(Verb.FIND, source, text=wanted)
        # On the way through a website, a search is meant for that website.
        here = recent[0] if (recent and self.catalogue.context.navigating) or opened else None
        if here and self._can_search(here):
            is_site = here.kind is Kind.SITE
            return _Read.goal(
                Verb.SEARCH, source, target=here if is_site else None, using=None if is_site else here, text=wanted
            )
        return _Read.goal(Verb.SEARCH, source, text=wanted)

    def _names_a_search(self, words: Sequence[Word]) -> bool:
        named = (self._site_at(words[at:]) for at in range(len(words)))
        return any(found and found[0].id in _LOOKS for found in named)

    def _site_at(self, words: Sequence[Word]) -> tuple[Target, int] | None:
        """The website that is named by the first of these words, and by how many of them."""
        for size in range(min(3, len(words)), 0, -1):
            found = self.things.named([word.key for word in words[:size]], frozenset({Kind.SITE}))
            if found.target and found.score >= 85 and found.spent == frozenset(range(size)):
                return found.target, size
        return None

    def _typed_there(self, text: str, typed: searching.Typed, source: str, recent: list[Target]) -> _Read | None:
        """The search of the site that was named, or of the one that was opened right before. Otherwise the window in front
        says which, and the planner looks at it."""
        wanted = quoted(source) or original(text, typed.words)
        if not wanted:
            return _Read.why(source, "no_target", Goal(verb=Verb.SEARCH, target=typed.site, source=source))
        opened = recent[: len(recent) - len(self.catalogue.context.recent)]
        before = opened or (recent if self.catalogue.context.navigating else [])
        place = typed.site or (before[0] if before else None)
        if place is None:
            return _Read.goal(Verb.SEARCH, source, text=wanted, destination="here")
        if place.kind is Kind.APP and not self.things.is_browser(place):
            # Spotify is a program and a site, and only the site has an address for what is looked for.
            page = self.things.named(keys(place.label), frozenset({Kind.SITE}))
            if not page.target or page.score < 95:
                return None
            place = page.target
        if place.kind not in {Kind.SITE, Kind.APP}:
            return _Read.goal(Verb.SEARCH, source, text=wanted, destination="here")
        is_site = place.kind is Kind.SITE
        return _Read.goal(
            Verb.SEARCH, source, target=place if is_site else None, using=None if is_site else place, text=wanted
        )

    def _can_search(self, target: Target) -> bool:
        return target.kind is Kind.SITE or self.things.is_browser(target)

    def _where(self, body: list[Word]) -> tuple[Target | None, Target | None, list[Word]]:
        """`cats on YouTube` → YouTube and `cats`. `YouTube for cats` says the same. With it, the browser to use."""
        used, end = self.things.used([word.key for word in body])
        if self.things.is_browser(used):
            body = body[:end]
        else:
            used = None
        said = [word.key for word in body]
        places = frozenset({Kind.SITE, Kind.APP})
        for index in range(len(said)):
            follows = said[index] in _ON and index + 1 < len(said)
            leads = index == 0 and not follows
            if not (follows or leads):
                continue
            start = index + 1 if follows else 0
            found = self.things.named(said[start:], places)
            named = [at + start for at in found.spent]
            if not found.target or not named or found.score < 85 or min(named) > start + 1:
                continue
            if found.target.kind is Kind.APP and not self.things.is_browser(found.target):
                # Spotify is a program and a site, and only the site has an address for what is looked for.
                page = self.things.named(said[start:], frozenset({Kind.SITE}))
                if not page.target or page.score < 95:
                    continue
                found = page
            end = max(named) + 1
            if (follows and end >= len(said) - 1) or (follows and index == 0):
                return found.target, used, body[:index] + body[end:]
            if leads and end < len(said) and said[end] in {"for", "pour", "3la"}:
                return found.target, used, body[end + 1 :]
        return None, used, body

    def _find_project(self, said: list[str], words: Sequence[Word], text: str, source: str) -> _Read | None:
        """`find my Sentinel AI project`, and not `find the notes about Sentinel`."""
        found = self.things.named(said, frozenset({Kind.PROJECT}))
        asked = bool(set(said) & lex.PROJECT_WORDS)
        if found.options:
            return _Read.why(source, "ambiguous", Goal(verb=Verb.FIND, source=source), options=found.options)
        if found.target and not self.things.left(said, found.spent):
            return _Read.goal(Verb.FIND, source, target=found.target)
        if asked and (name := _name_of(text, words)):
            # Not registered yet: it is looked for by its name.
            return _Read.goal(Verb.FIND, source, target=Target(kind=Kind.PROJECT, id="", label=name), text=name)
        return None

    # -- projects, services and programs ------------------------------------------------------

    def _prepare(
        self, clause: _Clause, said: list[str], source: str, project: str | None, recent: list[Target]
    ) -> _Read:
        found = self.things.projects.matches(said)
        goal = Goal(verb=Verb.PREPARE, source=source)
        if len(found) > 1:
            return _Read.why(source, "ambiguous", goal, options=_targets(found))
        if found:
            # "prepare Canzi and juggle": the second part was not understood, and that is worth saying.
            read = _Read([goal.model_copy(update={"target": found[0].named.target})])
            for segment in _segments(clause.body):
                part = [word.key for word in segment]
                if meaningful(part) and not self.things.projects.matches(part):
                    read.unclear.append(Unclear(source=" ".join(word.text for word in segment), reason="no_action"))
            return read
        if _unknown_owner(said, ()):
            return _Read.why(source, "unknown_target", goal)
        target = self.things.meant(said, Verb.PREPARE, recent) or getattr(self.things.project(project), "target", None)
        if target is None and len(self.catalogue.projects) == 1:
            target = self.catalogue.projects[0].target
        if target:
            return _Read([goal.model_copy(update={"target": target})], doubt=tuple(meaningful(said)))
        return self._which_project(source, goal)

    def _lifecycle(
        self, text: str, verb: Verb, clause: _Clause, source: str, project: str | None, recent: list[Target]
    ) -> _Read:
        body = _after_correction(clause.body)
        said = [word.key for word in body]
        if verb is Verb.STOP and _is_everything(said):
            everything = Target(kind=Kind.EVERYTHING, id="everything", label="everything NEXUS started")
            return _Read.goal(verb, source, target=everything)
        if verb is Verb.START and lex.MUSIC_WORDS & set(said):
            return self._play(text, list(body), source)
        if verb is Verb.START and is_environment(said) and not meaningful(said):
            return self._prepare(clause, said, source, project, recent)
        named = self.things.projects.matches(said)
        closes = verb is Verb.STOP and bones(clause.whole[clause.frame.end].key) in _CLOSES
        if not named and (not meaningful(said) or (closes and not self.things.left(said))):
            return self._what_is_meant(verb, said, source, project, recent, closes)
        if len(named) > 1:
            return _Read.why(source, "ambiguous", Goal(verb=verb, source=source), options=_targets(named))
        owner = named[0].named.id if named else project
        read = _Read()
        for segment in _segments(body):
            read.add(self._thing(text, verb, segment, owner, recent))
        if verb is Verb.STOP and _BY_FORCE & {word.key for word in clause.whole}:
            read.goals = [
                goal.model_copy(update={"text": "force"}) if goal.target and goal.target.kind is Kind.PROCESS else goal
                for goal in read.goals
            ]
        # "start Sentinel AI's backend": the project qualifies the backend, it is not a second goal.
        if any(goal.target and goal.target.kind is Kind.TASK for goal in read.goals):
            read.goals = [goal for goal in read.goals if goal.target and goal.target.kind is not Kind.PROJECT]
        read.goals = [goal.model_copy(update={"source": source}) for goal in read.goals]
        return read

    def _what_is_meant(
        self, verb: Verb, said: list[str], source: str, project: str | None, recent: list[Target], closes: bool = False
    ) -> _Read:
        """`start it`, `stop that`, `restart`: the thing is the one that was just talked about."""
        goal = Goal(verb=verb, source=source)
        if target := self.things.meant(said, verb, recent):
            if verb is Verb.START and target.kind is Kind.APP:
                return _Read.goal(Verb.OPEN, source, target=target)
            return _Read([goal.model_copy(update={"target": target})])
        known = self.things.project(project)
        if known and verb is not Verb.STOP:
            return _Read([goal.model_copy(update={"target": known.target})])
        if closes and said and not set(said) & lex.PROJECT_WORDS:
            if not self.things.is_here(said):
                # What is heard of “close YouTube” is “close you”. It closes nothing.
                return _Read.why(source, "unknown_target", goal)
            # “Close this”, « ferme ça », when nothing was opened: what the user is looking at.
            return _Read.goal(Verb.CONTROL, source, text="close this")
        if verb is Verb.STOP and not set(said) & lex.PROJECT_WORDS:
            return _Read.goal(Verb.CANCEL, source)
        return self._which_project(source, goal)

    def _thing(self, text: str, verb: Verb, segment: Sequence[Word], owner: str | None, recent: list[Target]) -> _Read:
        """One named thing: a service, a part of a project, a project or an application."""
        said, phrase = [word.key for word in segment], original(text, segment)
        goal = Goal(verb=verb, source=phrase)
        if (named := meaningful(said)) and set(named) <= topics.COMPUTER:
            # “The computer” is no program, whatever is asked of it.
            return _Read.why(phrase, "unknown_target", goal)
        services = self.things.services.matches(said)
        if services and services[0].score >= 90:
            return _Read.goal(verb, phrase, target=services[0].named.target)
        role = _role(said)
        projects = self.things.projects.matches(said)
        if role:
            home = self._home(said, role, phrase, owner, goal)
            if isinstance(home, _Read):
                return home
            target = Target(kind=Kind.TASK, id=f"{home.id}:{role}", label=f"{role} of {home.label}")
            return _Read.goal(verb, phrase, target=target, project=home.id)
        if projects:
            return _Read.goal(verb, phrase, target=projects[0].named.target)
        if verb is Verb.START:
            found = self.things.named(said, OPENABLE - {Kind.PATH})
            if found.target:
                left = self.things.left(said, found.spent)
                return _Read.goal(Verb.OPEN, phrase, left, target=found.target, using=found.using)
            if found.options:
                return _Read.why(phrase, "ambiguous", goal, options=found.options)
            if found.missing:
                return _Read.why(phrase, "missing", goal, detail=found.missing)
            if played := self._played_there(text, segment, phrase):
                return played
        if services:
            return _Read.goal(verb, phrase, target=services[0].named.target)
        if not meaningful(said):
            known = self.things.project(owner)
            if known:
                return _Read.goal(verb, phrase, target=known.target)
        if verb is Verb.STOP and (closed := self._closed_site(segment, phrase, recent)):
            return closed
        if verb is Verb.STOP and (role := next((id for id, called in _BY_ROLE if set(named) <= called), "")):
            return _Read.goal(verb, phrase, target=Target(kind=Kind.PROCESS, id=role, label=role))
        # “Chrome on my computer” is Chrome.
        around = topics.COMPUTER | (_RUNNING | _IS if verb is Verb.CHECK else _BY_FORCE)
        named = [key for key in named if key not in around]
        if verb in {Verb.STOP, Verb.CHECK} and named:
            # A program that is running now has no entry in a catalogue. The planner looks it up.
            wanted = self._program(segment, " ".join(named))
            return _Read.goal(verb, phrase, target=Target(kind=Kind.PROCESS, id=wanted, label=wanted))
        return _Read.why(phrase, "unknown_target", goal)

    def _closed_site(self, segment: Sequence[Word], phrase: str, recent: list[Target]) -> _Read | None:
        """“Close YouTube”, `sedd l-onglet dyal YouTube`: a website is closed like a program. Where a program has the name as
        well, such as Discord, the program is meant, unless the website was just opened."""
        said = [word.key for word in segment]
        site = self.things.named(said, frozenset({Kind.SITE}))
        # In Arabic letters a name is only a sound, and never more certain than this.
        sure = 85 if any(arabic.is_arabic(word.text) for word in segment) else 90
        if site.target is None or {said[at] for at in site.spent} <= OF_A_SITE:
            return None  # “Turn off the video” is not about Prime Video.
        a_program = any(match.score >= site.score for match in self.things.programs(said))
        if site.target not in recent and (site.score < sure or a_program):
            return None
        left = tuple(key for key in self.things.left(said, site.spent) if key not in OF_A_SITE)
        return _Read.goal(Verb.STOP, phrase, left, target=site.target)

    def _window(self, order: control.Order, spoken: str) -> str:
        """The order as it was said. A window named in Arabic letters is named again the way its title writes it."""
        if order.motion not in _FOR_A_WINDOW or not arabic.is_arabic(order.text):
            return spoken
        name = self.things.program(keys(order.text))
        return _FOR_A_WINDOW[order.motion].format(name) if name else spoken

    def _program(self, said: Sequence[Word], name: str) -> str:
        """The name a running program goes by. In Arabic letters it is only a sound: `كروم` is `chrome`. And spelled out,
        `V S Code`, it is written in pieces."""
        spelled = [word.key for word in said if len(word.key) == 1]
        if len(spelled) > 1 and len(found := self.things.apps([word.key for word in said])) == 1:
            return found[0].named.label.casefold()
        if not any(arabic.is_arabic(word.text) for word in said):
            return name
        return self.things.program(name.split()) or name

    def _holders(self, role: str) -> list[Named]:
        return [
            project for project in self.catalogue.projects if role in self.catalogue.roles.get(project.id, frozenset())
        ]

    def _which_project(self, source: str, goal: Goal, among: Iterable[Named] = ()) -> _Read:
        options = tuple(named.target for named in (tuple(among) or self.catalogue.projects))[:6]
        return _Read.why(source, "no_project", goal, options=options)

    # -- reminders, notes and files -----------------------------------------------------------

    def _remind(self, text: str, clause: _Clause, source: str) -> _Read:
        early = reminding.wakes(clause.whole)
        found = reminding.read(text, clause.body, self._now, early)
        if found.before:
            day = f"{found.at:%Y-%m-%d}" if found.at else None
            about = found.message or None
            return _Read.goal(
                Verb.REMIND, source, text=about, minutes=found.minutes, before=found.before, destination=day
            )
        language = clause.language or Language.ENGLISH
        message = found.message or (reminding.GET_UP if early else reminding.IT_IS_TIME)[language]
        if self._at_set_times:
            return _Read.goal(Verb.REMIND, source, text=message)
        if found.at:
            return _Read.goal(Verb.REMIND, source, text=message, destination=f"{found.at:%Y-%m-%dT%H:%M}")
        if found.minutes is None:
            return _Read.why(source, "no_target")
        return _Read.goal(Verb.REMIND, source, text=message, minutes=found.minutes)

    def _create(self, text: str, clause: _Clause, source: str) -> _Read:
        said = [word.key for word in clause.body]
        if lex.FOLDER_WORDS & set(said):
            position = next(index for index, key in enumerate(said) if key in lex.FOLDER_WORDS)
            name, behind = _name_after(text, clause.body[position + 1 :])
            name = quoted(source) or name
            if not name:
                return _Read.why(source, "no_target")
            # “A folder called Pictures on my desktop” is on the desktop, and “in Work, a folder called…” says so before.
            around = [word.key for word in (*clause.body[:position], *behind)]
            place = _path_in(clause.body) or _folder(around) or "documents"
            return _Read.goal(Verb.CREATE, source, target=Target(kind=Kind.PATH, id=place, label=place), text=name)
        note = quoted(source) or _strip_filler(text, clause.body, extra={"note", "called", "that", "que", ":"})
        return _Read.goal(Verb.CREATE, source, text=note) if note else _Read.why(source, "no_target")

    @staticmethod
    def _send(file: str, source: str, recent: list[Target]) -> _Read:
        """`file` is empty for “it”: the last file that was spoken about."""
        it = (thing for thing in recent if thing.kind is Kind.PATH and sending.is_file(thing.id))
        target = Target(kind=Kind.PATH, id=file, label=file) if file else next(it, None)
        return _Read.goal(Verb.SEND, source, target=target) if target else _Read.why(source, "no_target")

    def _files(self, text: str, verb: Verb, clause: _Clause, source: str, recent: list[Target]) -> _Read:
        paths = [word.text for word in clause.body if is_path(word.text)]
        said = [word.key for word in clause.body]
        folder = _folder(said)
        if verb is Verb.MOVE:
            destination = paths[1] if len(paths) > 1 else folder
            if not paths or not destination:
                return _Read.why(source, "no_target")
            origin = Target(kind=Kind.PATH, id=paths[0], label=paths[0])
            return _Read.goal(verb, source, target=origin, destination=destination)
        place = paths[0] if paths else folder if verb is Verb.ORGANISE else None
        if place is None:
            return _Read.why(source, "no_target")
        return _Read.goal(verb, source, target=Target(kind=Kind.PATH, id=place, label=place))


# -- helpers ----------------------------------------------------------------------------------


def without_wake_word(tokens: list[Word]) -> list[Word]:
    index = 0
    if tokens and tokens[0].key in {"hey", "ok", "okay", "dis", "salut", "a"} and len(tokens) > 1:
        index = 1 if tokens[1].key in lex.WAKE_WORDS else 0
    if index < len(tokens) and tokens[index].key in lex.WAKE_WORDS:
        return _behind_the_greeting(_trim(tokens[index + 1 :]))
    return _behind_the_greeting(_trim(tokens))


def _behind_the_greeting(tokens: list[Word]) -> list[Word]:
    """“Good morning, what's the weather?”, « السلام عليكم، حل كروم »: what is wanted comes after the greeting. A greeting
    with nothing behind it stays."""
    if not (size := _greeting([word.key for word in tokens])):
        return tokens
    left = without_wake_word(tokens[size:])
    return left if any(not word.is_break for word in left) else tokens


def _trim(tokens: Sequence[Word]) -> list[Word]:
    """Drop punctuation and joining words at both ends."""
    trimmed = list(tokens)
    while trimmed and (trimmed[0].is_break or trimmed[0].key in lex.JOINERS):
        trimmed.pop(0)
    while trimmed and (trimmed[-1].key in {",", ";", ":"} or trimmed[-1].key in lex.JOINERS):
        trimmed.pop()
    return trimmed


# “Make an automation that opens YouTube every day at 9” is “open YouTube every day at 9”, said the long way.
_PREAMBLE = re.compile(
    r"^\W*(?:please\s+)?(?:create|make|add|set\s+up|build|schedule|crée|cree|fais|ajoute)(?:[\s-]+(?:me|moi))?\s+"
    r"(?:an?|une?)\s+(?:automation|automatisation|routine|task|tâche|tache)\s+(?P<how>that|which|to|qui|pour)\s+(?P<verb>\w+)",
    re.IGNORECASE,
)


def _without_preamble(text: str) -> str:
    found = _PREAMBLE.match(text)
    if not found or not find_trigger(tokens_of(text, lambda _: False).words):
        return text
    verb = found["verb"]
    if found["how"].lower() in {"that", "which"}:
        # “closes” is close, and “searches” is search.
        verb = next((short for short in (verb[:-1], verb[:-2]) if begins_an_order(short.lower())), verb)
    return verb + text[found.end() :]


# What may be done once at another time. The computer itself is switched off by its own clock, and a reminder has one.
_WAITS = frozenset({Verb.OPEN, Verb.STOP, Verb.START, Verb.RESTART, Verb.PREPARE, Verb.PLAY, Verb.MEDIA})


_WHAT_GOES_ON = frozenset(
    keys(
        "everything all it that this task tasks order orders request action job operation work plan last thing things whole"
        " tout ca cela tache ordre demande travail derniere dernier action kolchi koulchi ga3 hadchi dakchi hadak dakchi lakher"
        " about you doing were are what mission now search answer download"
    )
)
_PLEASE = frozenset(
    ["please", "pls", "plait", "stp", "svp", "3afak", "3fak", "thanks", "merci", "s'il", "te", "il", "s"]
)


def _can_wait(goal: Goal, when: str) -> bool:
    """`when` is the time as it was said. “The volume at 20” is no order for eight in the evening, and “Meet Me at
    Midnight” is a song."""
    if goal.verb is Verb.POWER:
        return goal.text in {"lock", "sleep"}
    clear = bool(re.search(r"\d ?(?:[:h]|[ap]\.?m\b)|[^\W\d_]{4}|\bm3a\b|مع", when))
    if goal.verb is Verb.SWITCH:
        # “Increase the brightness by 10” is no hour.
        return goal.text != "empty recycle bin" and (clear or goal.text != "brightness")
    if goal.verb is Verb.VOLUME:
        return clear or goal.text in {"mute", "unmute"}
    return goal.verb in _WAITS and (goal.verb is not Verb.PLAY or any(sign.isdigit() for sign in when))


def _is_whole(tokens: Sequence[Word]) -> bool:
    """`turn the volume to 30`, `mute`, `lock the computer`: an order by its subject, with no verb that opens one."""
    part = [word.key for word in next(iter(_segments(tokens)), [])]
    return bool(topics.volume(part) or topics.media(part) or topics.power(part))


def _after_break(tokens: Sequence[Word], index: int) -> int | None:
    """If words are joined at `index`, the position where the next clause could begin."""
    if index >= len(tokens):
        return None
    plain = [word.key for word in tokens]
    after = index
    while after < len(tokens):
        phrase = next((p for p in lex.JOINER_PHRASES if tuple(plain[after : after + len(p)]) == p), None)
        if phrase:
            after += len(phrase)
        elif tokens[after].is_break or plain[after] in lex.JOINERS:
            after += 1
        else:
            break
    return after if after > index else None


def _segments(body: Sequence[Word]) -> list[list[Word]]:
    """`the backend and the frontend of X` → two things to act on."""
    segments: list[list[Word]] = [[]]
    for word in body:
        if word.is_break or word.key in lex.JOINERS:
            segments.append([])
        else:
            segments[-1].append(word)
    return [segment for segment in segments if segment]


# Verbs that start and open anything, and after “open YouTube and…” put on what they name.
_PUTS_ON = frozenset(
    bones(verb)
    for verb in (
        *("start", "run", "launch", "put", "lance", "lancer", "démarre", "mets", "mets-moi", "mettre"),
        *("khdem", "demarri", "lansi", "chghel", "dir", "7ot", "jib"),
    )
)
# Where something is looked for as soon as the page is open.
_LOOKS = frozenset(
    [
        *("google", "bing", "duckduckgo", "youtube", "youtube-music", "spotify", "soundcloud", "deezer", "netflix"),
        *("wikipedia", "amazon", "maps", "tiktok", "twitch", "pinterest", "reddit", "jumia"),
    ]
)
# “The browser”, « l'éditeur »: a program by what it is for.
_BY_ROLE = tuple(
    (
        role,
        frozenset(key.removeprefix("l-") for name in names for key in keys(name))
        - {"internet", "le", "l", "de", "code"},
    )
    for role, names in known.ROLES.items()
)
_PLACES = frozenset({Kind.SITE, Kind.APP})
_VIDEO = frozenset(["video", "videos", "lvideo", "l-video", "clip", "clips"])
# What is played without a sound. “Play a game of chess with me” was looked for among the songs.
_GAMES = frozenset(
    [
        *("chess", "checkers", "solitaire", "sudoku", "minesweeper", "hangman", "cards", "poker", "trivia", "quiz"),
        *("echecs", "dames", "cartes", "pendu", "demineur", "chtrenj", "karta"),
    ]
)
_A_GAME = frozenset(["game", "games", "round", "partie", "jeu", "jeux", "lo3ba", "le3ba", "lou3ba"])
_ONE_OF = frozenset(
    ["a", "another", "one", "the", "this", "some", "my", "un", "une", "le", "ce", "cette", "wa7ed", "chi"]
)
# What is looked for when somebody only wants music.
_WHATEVER = "music mix"
_A_THING = frozenset(["something", "anything", "chi", "7aja", "haja"])
_FAVOURITE = frozenset(
    ["favourite", "favorite", "favourites", "favorites", "prefere", "preferee", "preferees", "liked"]
)


def _is_a_game(said: Sequence[str]) -> bool:
    """Whether something is to be played with, and not listened to. “Game of Thrones” is a name, and “a game” is none."""
    begins = next((at for at, key in enumerate(said) if key not in _ONE_OF), len(said))
    if begins == len(said) or {"thrones", "video", "theme", "song", "soundtrack", "trailer"} & set(said):
        return False
    known = said[begins] in _GAMES or (said[begins] in _A_GAME and bool(_GAMES & set(said)))
    return known or (said[begins] in _A_GAME and (begins > 0 or begins + 1 == len(said)))


# What is said besides the name of a website that is to be closed.
OF_A_SITE = frozenset(["tab", "tabs", "onglet", "onglets", "window", "fenetre", "fenetra", "video", "lvideo"])
_CLOSES = frozenset(bones(verb) for verb in ("close", "ferme", "fermer", "fermez", "sedd", "seddi", "exit", "quitte"))
_WAIT = frozenset(["no", "non", "lla", "nope", "wait", "actually", "rather", "plutot"])
# “…, not in Edge”, « pas dans Edge », “machi f Edge”, and what may stand before the name.
_NOT = frozenset(["not", "pas", "machi", "mashi", "mchi"])
_BUT = frozenset(["but", "mais", "walakin", "wlakin", "instead"])
_BEFORE_A_NAME = frozenset(["in", "on", "with", "using", "the", "dans", "sur", "avec", "le", "la", "l", "f", "fi", "b"])


_IN_A_TAB = tuple(
    keys(phrase)
    for phrase in (
        *("in a new tab", "in another tab", "in a new window", "dans un nouvel onglet", "dans un autre onglet"),
        *("f tab jdid", "f chi tab jdid", "f onglet jdid", "f chi onglet jdid", "f tab jdida"),
    )
)


def _after_correction(body: Sequence[Word]) -> tuple[Word, ...]:
    """`Chrome, no, Firefox` → `Firefox`."""
    at = max((index for index, word in enumerate(body) if word.key in _WAIT), default=-1)
    rest = _trim(body[at + 1 :]) if 0 < at < len(body) - 1 else []
    return tuple(rest) if rest else tuple(body)


def _joined(goals: list[Goal], is_browser: Callable[[Target | None], bool]) -> list[Goal]:
    """`open YouTube and search for cats` is one page to open, not two."""
    kept: list[Goal] = []
    for goal in goals:
        before = kept[-1] if kept else None
        opened = before.target if before and before.verb is Verb.OPEN else None
        if before and opened and goal.verb in {Verb.SEARCH, Verb.PLAY} and opened in {goal.target, goal.using}:
            kept[-1] = goal.model_copy(update={"using": goal.using or before.using})
        elif before and opened and _plays_there(opened, goal):
            # “Open YouTube in Chrome and play this song”: there, and in that browser.
            there = Target(kind=Kind.SITE, id=opened.id, label=opened.label)
            kept[-1] = goal.model_copy(update={"target": there, "using": goal.using or before.using})
        elif opened and is_browser(opened) and (goal.verb is Verb.PLAY or _is_a_page(goal)):
            # “Open Chrome and play this song”, “open Chrome and go to YouTube”: it opens with the page.
            kept[-1] = goal.model_copy(update={"using": goal.using or opened})
        elif before and goal.verb is Verb.OPEN and _is_replaced(before, goal):
            kept[-1] = goal
        else:
            kept.append(goal)
    return kept


def _is_replaced(before: Goal, goal: Goal) -> bool:
    """“Find and open my project”, “open a new tab and go to YouTube”: the second says all of it."""
    found = before.verb is Verb.FIND and before.target == goal.target
    player = goal.target is not None and goal.target.id in PLAYERS
    if before.verb is Verb.PLAY and before.text == _WHATEVER and player:
        return True  # “I want to hear some music, open Spotify”
    return found or (_is_a_page(goal) and before.verb is Verb.CONTROL and _opens_a_tab(before.text or ""))


def _is_a_page(goal: Goal) -> bool:
    return goal.verb is Verb.OPEN and goal.target is not None and goal.target.kind in {Kind.SITE, Kind.ADDRESS}


def _opens_a_tab(said: str) -> bool:
    order = control.read(said)
    return order is not None and (order.motion, order.text) == ("press", "ctrl+t")


def _plays_there(place: Target, goal: Goal) -> bool:
    return goal.verb is Verb.PLAY and goal.target is None and place.id in PLAYERS


def _answered(unclear: list[Unclear], goals: list[Goal]) -> list[Unclear]:
    """`find and open my project`: the first verb has its object in the second part."""
    if not goals:
        return unclear
    return [item for item in unclear if not (item.reason == "no_target" and item.goal and item.goal.verb in _DICTATED)]


def _targets(found: Sequence[Match]) -> tuple[Target, ...]:
    return tuple(match.named.target for match in found if not match.named.id.startswith(ABSENT))[:6]


def _role(said: Sequence[str]) -> str | None:
    for role, spoken in lex.ROLES.items():
        for name in spoken:
            if find_phrase(said, keys(name)) >= 0:
                return role
    return None


def _folder(said: Sequence[str]) -> str | None:
    for folder, spoken in lex.FOLDERS.items():
        if any(find_phrase(said, keys(name)) >= 0 for name in spoken):
            return folder
    return None


def _environment_at(said: Sequence[str]) -> frozenset[int]:
    for phrase in lex.ENVIRONMENT:
        words = keys(phrase)
        if (at := find_phrase(said, words)) >= 0:
            return frozenset(range(at, at + len(words)))
    return frozenset()


def _unknown_owner(said: Sequence[str], role: Sequence[str]) -> bool:
    """`the backend of Foo` where Foo is not a known project must not act on another one."""
    known = {key for name in role for key in keys(name)}
    for index, key in enumerate(said[:-1]):
        if key in _BELONGS:
            rest = [word for word in meaningful(said[index + 1 :]) if word not in known]
            if rest:
                return True
    return False


def _is_everything(said: Sequence[str]) -> bool:
    if set(said) & (OF_A_SITE | lex.PROGRAM_WORDS | {"windows"}):
        return False  # “Close all the tabs” is not about what NEXUS has started.
    spoken = [keys(phrase) for phrase in lex.EVERYTHING]
    return any(find_phrase(said, phrase) == 0 for phrase in spoken) and len(said) <= 7


def _path_in(body: Sequence[Word]) -> str | None:
    return next((word.text for word in body if is_path(word.text)), None)


def _makes_a_folder(whole: Sequence[str]) -> bool:
    """`dir liya dossier smito Khdma`, « fais-moi un dossier appelé Factures », “new folder Photos”. The verb is the one of
    many other things, and it is the folder with a name that makes this an order for one."""
    at = next((at for at, key in enumerate(whole) if key in lex.FOLDER_WORDS), -1)
    made = next((at for at, key in enumerate(whole) if key in _MAKES), -1)
    named = lex.CALLED & set(whole[at + 1 :]) or whole[made : made + 1] in (["new"], ["nouveau"])
    return 0 <= made < at <= made + 6 and bool(named)


def _name_after(text: str, body: Sequence[Word]) -> tuple[str, Sequence[Word]]:
    """The name in `folder called Reports in Documents`, and what stands behind it."""
    skip = lex.CALLED | {"for", "pour", "l", "my", "mon", "ma", "mes", "jdid", "new", "nouveau"}
    stop = {"in", "dans", "inside", "f", "fi", "on", "sur"}
    begins = next((at for at, word in enumerate(body) if word.key not in skip), len(body))
    ends = begins
    while ends < len(body) and not (body[ends].key in stop or body[ends].is_break or is_path(body[ends].text)):
        ends += 1
    return original(text, body[begins:ends]), body[ends:]


def _name_of(text: str, words: Sequence[Word]) -> str:
    """The name in `my Sentinel AI project`, without the words around it."""
    kept = [word for word in words if not word.is_break]
    while kept and (kept[0].key in lex.FILLER or kept[0].key in lex.PROJECT_WORDS):
        kept.pop(0)
    while kept and (kept[-1].key in lex.FILLER or kept[-1].key in lex.PROJECT_WORDS):
        kept.pop()
    return original(text, kept)


def _own_name(text: str, segment: Sequence[Word]) -> str:
    """`portfolio` in `my portfolio` and in `l-portfolio dyali`. Empty when nothing says it is the user's own."""
    if not any(word.key in _MINE | _MINE_AFTER for word in segment):
        return ""
    kept = [word for word in segment if word.key not in lex.FILLER | _MINE | _MINE_AFTER and not word.is_break]
    return original(text, kept) if 1 <= len(kept) <= 4 else ""


_MADE_BY = frozenset(["of", "by", "from", "de", "du", "d", "dyal", "dial", "by", "called"])
_ARTICLES = frozenset(
    [
        "a",
        "an",
        "the",
        "for",
        "me",
        "my",
        "some",
        "un",
        "une",
        "le",
        "la",
        "les",
        "l",
        "des",
        "du",
        "de",
        "mon",
        "ma",
        "mes",
        "liya",
        "lia",
        "li",
        "3la",
        "chi",
        "had",
    ]
)


def _tells_of_himself(whole: Sequence[Word]) -> bool:
    """“I'm home” and “ana f YouTube” say where somebody is. They open nothing."""
    said = [word.key for word in whole[:2]]
    return said in (["i", "m"], ["i", "am"], ["je", "suis"]) or said[:1] == ["ana"]


def _strip_filler(text: str, body: Sequence[Word], extra: Iterable[str] = ()) -> str:
    noise = _ARTICLES | set(extra)
    kept = list(body)
    while kept and (kept[0].key in noise or kept[0].is_break):
        kept.pop(0)
    return original(text, kept)


def _list_of(said: Sequence[str]) -> str:
    listed = {
        "projects": lex.PROJECT_WORDS | {"projat", "repositories"},
        "automations": {"automation", "automations", "routines", "schedules", "rules"},
        "services": {"services", "databases"},
        "runs": {"running", "servers", "started", "runs", "lance"},
        "memory": {"memories", "notes", "souvenirs"},
    }
    return next((topic for topic, spoken in listed.items() if spoken & set(said)), "projects")


def _is_question(tokens: Sequence[Word]) -> bool:
    if not tokens:
        return False
    plain = [word.key for word in tokens]
    if plain[-1] == "?":
        return True
    return any(find_phrase(plain, phrase) == 0 for phrase, _ in lex.phrases(lex.QUESTION_CUES))


# “Should I restart it?” asks for advice, and “can you restart it?” is an order.
_ASKS_ITSELF = frozenset(["should", "do", "can", "may", "must", "shall", "could"])
_POWER_BY_VERB: dict[Verb, topics.Power] = {Verb.STOP: "shut down", Verb.RESTART: "restart"}
# What stands before a duration: “in 20 minutes”, « dans une heure », `mn b3d sa3a`.
_AFTER = frozenset(["in", "after", "dans", "apres", "mn", "b3d", "men", "from"])


def _without_delay(said: Sequence[Word], now: datetime) -> tuple[list[str], float | None]:
    """The words of an order, and apart from them the minutes it is to wait: “in 20 minutes”, or until “at 23:00”."""
    span, words = duration(said), [word.key for word in said]
    moment = moment_in(said, now) if span is None else None
    if moment and moment.exact:
        return [key for at, key in enumerate(words) if at not in moment.words], (moment.at - now).total_seconds() / 60
    if span is None:
        return words, None
    return [key for key in words[: span[1]] + words[span[2] :] if key not in _AFTER], span[0]


# “Force close Chrome”, « tue Chrome »: ended at once, whatever it has open.
_BY_FORCE = frozenset(["force", "kill", "terminate", "tue", "9tel", "qtel", "bezzez", "bzez"])
_POINTS = frozenset(
    ["there", "here", "y", "la-bas", "tmma", "temma", "tma", "hnak", "hna", "hnaya", "fih", "fiha", "3lih", "it"]
)
_GREETINGS = tuple(
    sorted(
        (
            keys(phrase)
            for phrase in (
                *(
                    "good morning",
                    "good afternoon",
                    "good evening",
                    "good day",
                    "morning",
                    "hello",
                    "hello there",
                    "hi",
                ),
                *(
                    "hi there",
                    "hey",
                    "hey there",
                    "bonjour",
                    "bonsoir",
                    "salut",
                    "coucou",
                    "salam",
                    "slm",
                    "ahlan",
                    "ahla",
                ),
                *("salam 3likom", "salam 3likoum", "salam 3alikom", "salam 3alaykom", "salam 3laykom", "salam 3likm"),
                *("salamo 3alaykom", "salamou 3alaykoum", "ahlan wa sahlan", "ahlan w sahlan", "mr7ba", "mer7ba"),
                *("sba7 lkhir", "sba7 l-khir", "sba7 l khir", "sbah lkhir", "sba7 nour", "sba7 nnour", "sba7 nor"),
                *("msa lkhir", "msa l-khir", "msa l khir", "mselkhir", "msalkhir", "msa nour", "msa nnour"),
            )
        ),
        key=len,
        reverse=True,
    )
)
_RUNNING = frozenset(
    [
        "running",
        "run",
        "up",
        "alive",
        "started",
        "online",
        "tourne",
        "tournent",
        "lance",
        "lancee",
        "demarre",
        "demarree",
        "actif",
        "khddam",
        "kheddam",
        "khdam",
        "khddama",
        "khdama",
        "open",
        "opened",
        "ouvert",
        "ouverte",
        "me7loul",
        "m7loul",
        "me7lol",
        "m7lol",
    ]
)
_ASKS_IF = frozenset(["is", "are", "wach", "est-ce"])
_IS = frozenset(["is", "are", "wach", "est-ce", "que", "qu", "that", "if", "si", "whether", "repond", "answers"])


def _asked_program(said: Sequence[str]) -> str:
    """`is node still running?` → `node`. Empty when the sentence asks something else."""
    plain = [key for key in said if key != "?"]
    if not plain or not _RUNNING & set(plain) or (plain[0] not in _ASKS_IF and plain[-1] not in _RUNNING):
        return ""
    known = _RUNNING | _IS | topics.COMPUTER
    known |= {"still", "encore", "toujours", "mazal", "you", "it", "this", "tu", "nta", "what", "who"}
    named = [key for key in meaningful(plain) if key not in known]
    return " ".join(named) if 1 <= len(named) <= 3 else ""


def _asks_of_the_day(asked: today.Asked, source: str) -> Goal:
    """In the goal, `text` is what is asked for and `destination` whose it is or when."""
    match asked.about:
        case "mail":
            what = "last" if asked.last else "today" if asked.day == "today" else "new"
            return Goal(verb=Verb.MAIL, source=source, text=what, destination=asked.name or None)
        case "letter":
            return Goal(verb=Verb.MAIL, source=source, text="read", destination=asked.name)
        case "agenda":
            return Goal(verb=Verb.AGENDA, source=source, text=asked.day)
        case _:
            return Goal(verb=Verb.WEATHER, source=source, text=asked.name or None, destination=asked.day)


def _greeting(said: Sequence[str]) -> int:
    """How many words at the beginning greet, and say nothing else."""
    return next((len(phrase) for phrase in _GREETINGS if tuple(said[: len(phrase)]) == phrase), 0)


def _is_greeting(said: Sequence[str]) -> bool:
    """`good morning nexus` with nothing else to do."""
    left = [key for key in said if key not in lex.WAKE_WORDS and key not in {",", "!", ".", "?"}]
    greeted = False
    while size := _greeting(left):
        left, greeted = left[size:], True
    return greeted and not left


_THANKS = frozenset(
    [
        "thanks",
        "thank",
        "thx",
        "merci",
        "chokran",
        "choukran",
        "bravo",
        "perfect",
        "great",
        "nice",
        "cool",
        "awesome",
        "excellent",
        "parfait",
        "super",
        "top",
    ]
)
_THANKS |= frozenset(
    ["job", "work", "genial", "tbarkellah", "tbarklah", "mezyan", "zwin", "lah", "llah", "y3tik", "sse7a", "ssa7a"]
)
_THANKS |= frozenset(
    ["tbark", "3lik", "mzyan", "mezian", "mzian", "nadi", "wa3er", "wa3ra", "amazing", "brilliant", "wow"]
)
# “Remember when we went to Paris?” is said to a friend, and is nothing to keep.
_MEMORY_LANE = re.compile(r"(?i)(?:do you )?remember when (?:i|you|he|she|it|we|they)\b(?! (?:say|write|ask|type)\b)")


def _is_thanks(said: Sequence[str]) -> bool:
    """`thank you so much bro`, `chokran khoya`: kind words that ask for nothing."""
    left = [
        key
        for key in said
        if key not in SMALL | {"much", "very", "lot", "good", "well", "done", "beaucoup", "bezzaf", "bien"}
    ]
    left = [key for key in left if key not in lex.WAKE_WORDS and re.search(r"\w", key)]
    kind = any(key in _THANKS for key in said) or list(said)[:2] in (
        ["good", "job"],
        ["well", "done"],
        ["bien", "joue"],
    )
    return kind and all(key in _THANKS for key in left) and len(said) <= 8


def _names_an_error(said: Sequence[str]) -> bool:
    words_for_error = {"error", "erreur", "l-erreur", "errors", "erreurs"}
    asks = ["explain", "explique", "chre7", "why", "pourquoi", "what", "quoi", "3lach", "chno", "read", "lis"]
    return bool(words_for_error & set(said)) and bool(set(asks) & set(said))


def _port_question(said: Sequence[str]) -> int | None:
    """`which process is using port 3000`, `qui utilise le port 5432`, `chkoun khddam f port 8000`."""
    asked = next((index for index, key in enumerate(said) if key in {"port", "ports"}), None)
    if asked is None or not (
        {"which", "what", "who", "qui", "quel", "quoi", "chkoun", "chno", "is", "using", "utilise"} & set(said)
    ):
        return None
    after = said[asked + 1 :]
    return next((int(key) for key in after if key.isdigit() and 1 <= int(key) <= 65535), None)
