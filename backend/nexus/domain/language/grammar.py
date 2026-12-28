"""Reads an order without a model.

The sentence is cut into clauses. In each one, the words around the order are set aside, one verb is found, and the
rest is matched to things that exist or were mentioned a moment ago. Whatever has a meaning and was not used is kept
as doubt: with any doubt the reading may miss the point, and somebody else is asked.
"""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from nexus.domain.language import arabic, control, sending, today, topics
from nexus.domain.language import lexicon as lex
from nexus.domain.language.frame import SMALL, Frame, frame, without_tail
from nexus.domain.language.known import PLAYERS
from nexus.domain.language.names import Match, Named
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.sounds import bones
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
from nexus.domain.language.types import Goal, Kind, Language, Reason, Target, Trigger, Unclear, Understanding, Verb
from nexus.domain.language.verbs import Opening, begins_an_order, opening_at
from nexus.domain.language.when import duration, find_trigger

__all__ = ["Catalogue", "Context", "Grammar", "language_of"]

# The rest of the sentence belongs to these verbs: "remember that I start at 9 and stop at 5".
_TAKES_REST = {Verb.REMEMBER, Verb.FORGET, Verb.RECALL, Verb.REMIND, Verb.ASK, Verb.REVIEW}
_DICTATED = {Verb.SEARCH, Verb.FIND, Verb.PLAY, Verb.CREATE}
_BELONGS = frozenset({"of", "for", "de", "du", "pour", "dyal", "in", "dans", "l", "f"})
_ON = frozenset(["on", "in", "sur", "dans", "f", "fi", "3la", "at", "with", "using", "via", "avec", "b"])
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

    # -- reading ------------------------------------------------------------------------------

    def read(self, text: str) -> Understanding:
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
        for clause in self._clauses(tokens):
            language = clause.language or language
            part = self._read_clause(text, clause, mentioned, recent)
            if played := self._played_next(text, clause, part, whole.goals):
                part = played
            if clause.frame.refuses and part.goals:
                refused += part.goals
                continue
            whole.add(part)
            recent = [goal.target for goal in reversed(part.goals) if goal.target] + recent
        return Understanding(
            text=said,
            language=language_in(read.words, fallback=language),
            goals=tuple(_joined(list(dict.fromkeys(whole.goals)), self.things.is_browser)),
            unclear=tuple(_answered(whole.unclear, whole.goals)),
            doubt=tuple(dict.fromkeys(whole.doubt)),
            refused=tuple(refused),
            trigger=trigger,
        )

    def without_the_other(self, tokens: list[Word]) -> list[Word]:
        """`open YouTube in Chrome, not in Edge`: the program that is not wanted is no part of the order."""
        said = [word.key for word in tokens]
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
        file = sending.for_the_phone(clause.whole[clause.frame.end :], self.catalogue.context.on_the_phone)
        if file is not None:
            return self._send(file, source, recent)
        if verb is None and _is_thanks(whole):
            return _Read.goal(Verb.GREET, source, text="thanks")
        if asked := self._of_the_day(clause):
            return _Read([_asks_of_the_day(one, source) for one in asked])
        if verb in _TAKES_REST:
            return self._dictation(text, verb, clause, source)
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
        if verb is None or verb in {Verb.CREATE, Verb.STOP, Verb.OPEN, Verb.MOVE}:
            spoken = original(text, clause.whole[clause.frame.end :]) or source
            order = control.read(spoken)
            if order and not (verb is Verb.CREATE and "note" in whole):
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
        last = self.catalogue.context.day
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
        if verb not in {Verb.CREATE, Verb.SEARCH, Verb.MOVE, Verb.DELETE} and (volume := topics.volume(whole)):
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

    @staticmethod
    def _power(clause: _Clause, source: str) -> _Read | None:
        """`shut down the computer in 20 minutes`: what to do with it, and after how long."""
        if any(first.key in _ASKS_ITSELF and then.key == "i" for first, then in pairwise(clause.whole)):
            return None
        words, wait = _without_delay(clause.whole[clause.frame.end :])
        action = topics.power(words)
        if action is None and clause.verb and topics.the_computer(_without_delay(clause.body)[0]):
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
        if self.catalogue.context.asked:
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
        if lex.MUSIC_WORDS & set(said):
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
        place, used, words = self._where([word for word in body if word.key not in lex.TO_LISTEN])
        if place and place.kind is Kind.APP:
            place, used = None, place
        said = [word.key for word in words]
        if (place or used) and not self.things.left(said):
            return _Read.goal(Verb.OPEN, source, target=place or used, using=used if place else None)
        if not self.things.left([key for key in said if key not in lex.MUSIC_WORDS | {"chi", "some", "something"}]):
            before = next(
                (goal.text for goal in reversed(self.catalogue.context.last) if goal.verb is Verb.SEARCH), None
            )
            if before:
                return _Read.goal(Verb.PLAY, source, target=place, using=used, text=before)
            return _Read.why(source, "no_song", Goal(verb=Verb.PLAY, target=place, using=used, source=source))
        found = self.things.named(said)
        if found.target and found.target.kind in {Kind.SITE, Kind.APP} and not self.things.left(said, found.spent):
            return _Read.goal(Verb.OPEN, source, target=found.target)
        wanted = quoted(source) or _strip_filler(text, words, extra=lex.MUSIC_WORDS | _MADE_BY)
        return _Read.goal(Verb.PLAY, source, target=place, using=used, text=wanted)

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
        place, used, words = self._where(body)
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
        if in_files or (verb is Verb.FIND and not place and not used and not on_web):
            return _Read.goal(Verb.FIND, source, text=wanted)
        if place or used or on_web:
            return _Read.goal(Verb.SEARCH, source, target=place, using=used, text=wanted)
        if said and said[0] in _MINE:
            return _Read.goal(Verb.FIND, source, text=wanted)
        # On the way through a website, a search is meant for that website.
        here = (
            recent[0]
            if (recent and self.catalogue.context.navigating)
            or recent[: len(recent) - len(self.catalogue.context.recent)]
            else None
        )
        if here and self._can_search(here):
            is_site = here.kind is Kind.SITE
            return _Read.goal(
                Verb.SEARCH, source, target=here if is_site else None, using=None if is_site else here, text=wanted
            )
        return _Read.goal(Verb.SEARCH, source, text=wanted)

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
        if not meaningful(said) and not named:
            return self._what_is_meant(verb, said, source, project, recent)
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
        self, verb: Verb, said: list[str], source: str, project: str | None, recent: list[Target]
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
        if verb is Verb.STOP and (site := self.things.named(said, frozenset({Kind.SITE}))).target in recent:
            return _Read.goal(verb, phrase, self.things.left(said, site.spent), target=site.target)
        # “Chrome on my computer” is Chrome.
        around = topics.COMPUTER | (_RUNNING | _IS if verb is Verb.CHECK else _BY_FORCE)
        named = [key for key in named if key not in around]
        if verb in {Verb.STOP, Verb.CHECK} and named:
            # A program that is running now has no entry in a catalogue. The planner looks it up.
            wanted = self._program(segment, " ".join(named))
            return _Read.goal(verb, phrase, target=Target(kind=Kind.PROCESS, id=wanted, label=wanted))
        return _Read.why(phrase, "unknown_target", goal)

    def _window(self, order: control.Order, spoken: str) -> str:
        """The order as it was said. A window named in Arabic letters is named again the way its title writes it."""
        if order.motion not in _FOR_A_WINDOW or not arabic.is_arabic(order.text):
            return spoken
        name = self.things.program(keys(order.text))
        return _FOR_A_WINDOW[order.motion].format(name) if name else spoken

    def _program(self, said: Sequence[Word], name: str) -> str:
        """The name a running program goes by. In Arabic letters it is only a sound: `كروم` is `chrome`."""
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
        span = duration(clause.body)
        if span is None and not self._at_set_times:
            return _Read.why(source, "no_target")
        minutes, start, end = span or (None, 0, 0)
        before = [word for word in clause.body[:start] if word.key not in {"in", "dans", "for", "de", "mn", "b3d", "f"}]
        after = list(clause.body[end:])
        while after and (after[0].is_break or after[0].key in {"to", "that", "de", "que", "d", "bach", "belli"}):
            after.pop(0)
        message = original(text, after) or original(text, before)
        if not message and minutes is None:
            return _Read.why(source, "no_target")
        return _Read.goal(Verb.REMIND, source, minutes=minutes, text=message or None)

    def _create(self, text: str, clause: _Clause, source: str) -> _Read:
        said = [word.key for word in clause.body]
        if lex.FOLDER_WORDS & set(said):
            position = next(index for index, key in enumerate(said) if key in lex.FOLDER_WORDS)
            name = quoted(source) or _name_after(text, clause.body[position + 1 :])
            if not name:
                return _Read.why(source, "no_target")
            place = _path_in(clause.body) or _folder(said) or "documents"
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
        return _trim(tokens[index + 1 :])
    return _trim(tokens)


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
        *("start", "run", "launch", "put", "lance", "lancer", "démarre", "mets", "mets-moi"),
        *("khdem", "demarri", "lansi", "chghel", "dir", "7ot", "jib"),
    )
)
_WAIT = frozenset(["no", "non", "lla", "nope", "wait", "actually", "rather", "plutot"])
# “…, not in Edge”, « pas dans Edge », “machi f Edge”, and what may stand before the name.
_NOT = frozenset(["not", "pas", "machi", "mashi", "mchi"])
_BUT = frozenset(["but", "mais", "walakin", "wlakin", "instead"])
_BEFORE_A_NAME = frozenset(["in", "on", "with", "using", "the", "dans", "sur", "avec", "le", "la", "l", "f", "fi", "b"])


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
        elif opened and goal.verb is Verb.PLAY and is_browser(opened):
            # “Open Chrome and play this song” opens it with the page.
            kept[-1] = goal.model_copy(update={"using": goal.using or opened})
        elif goal.verb is Verb.OPEN and before and before.verb is Verb.FIND and before.target == goal.target:
            kept[-1] = goal
        else:
            kept.append(goal)
    return kept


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
    spoken = [keys(phrase) for phrase in lex.EVERYTHING]
    return any(find_phrase(said, phrase) == 0 for phrase in spoken) and len(said) <= 7


def _path_in(body: Sequence[Word]) -> str | None:
    return next((word.text for word in body if is_path(word.text)), None)


def _name_after(text: str, body: Sequence[Word]) -> str:
    """The name in `folder called Reports in Documents`."""
    skip = {"called", "named", "appele", "nomme", "smito", "smitou"}
    stop = {"in", "dans", "inside", "f", "fi", "on", "sur"}
    kept: list[Word] = []
    for word in body:
        if word.key in skip and not kept:
            continue
        if word.key in stop or word.is_break or is_path(word.text):
            break
        kept.append(word)
    return original(text, kept)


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
    if not any(word.key in _MINE | {"dyali", "dyalna"} for word in segment):
        return ""
    kept = [word for word in segment if word.key not in lex.FILLER | _MINE | {"dyali", "dyalna"} and not word.is_break]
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


def _without_delay(said: Sequence[Word]) -> tuple[list[str], float | None]:
    """The words of an order, and apart from them the minutes it is to wait."""
    span, words = duration(said), [word.key for word in said]
    if span is None:
        return words, None
    return [key for key in words[: span[1]] + words[span[2] :] if key not in _AFTER], span[0]


# “Force close Chrome”, « tue Chrome »: ended at once, whatever it has open.
_BY_FORCE = frozenset(["force", "kill", "terminate", "tue", "9tel", "qtel", "bezzez", "bzez"])
_POINTS = frozenset(
    ["there", "here", "y", "la-bas", "tmma", "temma", "tma", "hnak", "hna", "hnaya", "fih", "fiha", "3lih", "it"]
)
_GREETINGS = frozenset(
    [
        "hello",
        "hi",
        "hey",
        "bonjour",
        "bonsoir",
        "salut",
        "salam",
        "slm",
        "coucou",
        "morning",
        "evening",
        "good",
        "afternoon",
    ]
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


def _is_greeting(said: Sequence[str]) -> bool:
    """`good morning nexus` with nothing else to do."""
    left = [
        key for key in said if key not in lex.WAKE_WORDS and key not in {",", "!", ".", "?", "sba7", "lkhir", "l-khir"}
    ]
    return bool(left or "sba7" in said) and all(key in _GREETINGS for key in left)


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
