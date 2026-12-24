"""Reads an order without a model.

The sentence is cut into clauses, each clause gives one verb, and the rest of the clause is
matched to things that exist. Whatever cannot be read is returned as unclear, so the user sees
what was left out instead of finding out later.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from nexus.domain.language import control
from nexus.domain.language import lexicon as lex
from nexus.domain.language.names import Match, Named, Names, service_names
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.text import Word, find_phrase, keys, original, quoted, words
from nexus.domain.language.types import (
    Goal,
    Kind,
    Language,
    Target,
    Trigger,
    Unclear,
    Understanding,
    Verb,
)
from nexus.domain.language.when import duration, find_trigger

# The rest of the sentence belongs to these verbs: "remember that I start at 9 and stop at 5".
_TAKES_REST = {Verb.REMEMBER, Verb.FORGET, Verb.RECALL, Verb.REMIND, Verb.ASK, Verb.REVIEW}
_LIFECYCLE = {Verb.CHECK, Verb.START, Verb.STOP, Verb.RESTART}
_BELONGS = frozenset({"of", "for", "de", "du", "pour", "dyal", "in", "dans", "l", "f"})
_ADDRESS = re.compile(r"^(https?://\S+|(?:[\w-]+\.)+(?:com|org|net|dev|io|ma|fr|app|ai|co)(?:/\S*)?)$")
_PORT = re.compile(r"^\d{2,5}$")


@dataclass(frozen=True, slots=True)
class Catalogue:
    """What exists on this machine, as far as language is concerned."""

    projects: tuple[Named, ...] = ()
    apps: tuple[Named, ...] = ()
    # Parts each project has: {"sentinel-ai": {"backend", "frontend"}}.
    roles: dict[str, frozenset[str]] = field(default_factory=dict)
    current: str | None = None


@dataclass(frozen=True, slots=True)
class _Clause:
    verb: Verb | None
    language: Language | None
    body: tuple[Word, ...]
    whole: tuple[Word, ...]


class Grammar:
    def __init__(self, catalogue: Catalogue) -> None:
        self.catalogue = catalogue
        self._projects = Names(catalogue.projects)
        self._apps = Names(catalogue.apps)
        self._services = service_names()
        self._labels = {project.id: project for project in catalogue.projects}

    # -- reading ------------------------------------------------------------------------------

    def read(self, text: str) -> Understanding:
        said, text = text, with_digits(text)
        tokens = _without_wake_word(words(text))
        language = _language(tokens)
        trigger: Trigger | None = None
        found = find_trigger(tokens)
        if found and self._has_order(tokens[: found.start], tokens[found.end :]):
            trigger = found.trigger
            tokens = _trim(tokens[: found.start]) + _trim(tokens[found.end :])
        goals: list[Goal] = []
        unclear: list[Unclear] = []
        mentioned = self._mentioned(tokens)
        for clause in self._clauses(tokens):
            language = clause.language or language
            read, missed = self._goals(text, clause, mentioned)
            goals += read
            unclear += missed
        return Understanding(
            text=said,
            language=_language(words(text), fallback=language),
            goals=tuple(dict.fromkeys(goals)),
            unclear=tuple(unclear),
            trigger=trigger,
        )

    def _has_order(self, before: Sequence[Word], after: Sequence[Word]) -> bool:
        """A schedule needs a command beside it. "What happens every day?" is a question."""
        return any(
            clause.verb and clause.verb not in {Verb.REMEMBER, Verb.FORGET}
            for part in (before, after)
            for clause in self._clauses(_trim(part))
        )

    def _mentioned(self, tokens: Sequence[Word]) -> str | None:
        """The one project this sentence names, for "the backend" and "my project"."""
        found = self._projects.matches([word.key for word in tokens])
        return found[0].named.id if len(found) == 1 else None

    # -- clauses ------------------------------------------------------------------------------

    def _clauses(self, tokens: Sequence[Word]) -> list[_Clause]:
        clauses: list[_Clause] = []
        start = 0
        index = 0
        opening = _opening(tokens, 0)
        while index < len(tokens):
            index += 1
            if opening and opening[1] in _TAKES_REST:
                index = len(tokens)
                break
            after = _after_break(tokens, index)
            if after is None:
                continue
            following = _opening(tokens, after)
            if following is None and not tokens[index].is_break:
                continue
            if following is None and (index + 1 >= len(tokens) or tokens[index].key in {",", ":", "."}):
                continue
            clauses.append(_clause(tokens[start:index], opening))
            start = index = after
            opening = following
        clauses.append(_clause(tokens[start:], opening))
        return [clause for clause in clauses if any(not word.is_break for word in clause.whole)]

    # -- goals --------------------------------------------------------------------------------

    def _goals(self, text: str, clause: _Clause, mentioned: str | None) -> tuple[list[Goal], list[Unclear]]:
        source = original(text, clause.whole)
        said = [word.key for word in clause.body]
        project = mentioned or self.catalogue.current
        verb = clause.verb

        whole = [word.key for word in clause.whole]
        if _is_greeting(whole):
            return [Goal(verb=Verb.GREET, source=source)], []
        if verb is Verb.EXPLAIN or (verb is None and _names_an_error(whole)):
            on_screen = any(key in {"screen", "ecran", "l-ecran", "window", "fenetre"} for key in whole)
            return [
                Goal(
                    verb=Verb.EXPLAIN,
                    text="screen" if on_screen else "logs",
                    project=mentioned,
                    source=source,
                )
            ], []
        if (
            verb is None
            and _RUNNING & set(whole)
            and (self._services.matches(said) or _role(said) or self._projects.matches(said))
        ):
            # "Is PostgreSQL running?", "wach l-backend khddam?"
            return self._lifecycle(text, Verb.CHECK, clause, source, project)
        if verb is None and (program := _asked_program(whole)) and not _role(said):
            # "Is Chrome open?" names a program that no catalogue holds.
            target = Target(kind=Kind.PROCESS, id=program, label=program)
            return [Goal(verb=Verb.CHECK, target=target, source=source)], []
        if verb is Verb.STOP and not said:
            return [Goal(verb=Verb.CANCEL, source=source)], []
        port = None if verb in _TAKES_REST else _port_question(whole)
        if port:
            target = Target(kind=Kind.PORT, id=str(port), label=f"port {port}")
            return [Goal(verb=Verb.REPORT, target=target, source=source)], []
        if verb is None or verb in {Verb.CREATE, Verb.STOP, Verb.OPEN, Verb.MOVE}:
            order = control.read(source)
            if order and not (verb is Verb.CREATE and "note" in whole):
                return [Goal(verb=Verb.CONTROL, text=source, source=source)], []

        if verb is None or verb in {Verb.CHECK, Verb.LIST, Verb.OPEN, Verb.FIND}:
            reading = self._reading(clause, said, verb)
            if reading:
                return [Goal(verb=Verb.REPORT, target=reading, source=source)], []
        if verb is None:
            question = _is_question(clause.whole)
            if question:
                return [Goal(verb=Verb.ASK, text=source, source=source)], []
            return [], [Unclear(source=source, reason="no_action")]

        rest = original(text, clause.body)
        match verb:
            case Verb.PREPARE:
                return self._prepare(clause, said, source, project)
            case Verb.CHECK | Verb.START | Verb.STOP | Verb.RESTART:
                return self._lifecycle(text, verb, clause, source, project)
            case Verb.OPEN:
                return self._open(text, clause, source, project)
            case Verb.REMIND:
                return self._remind(text, clause, source)
            case Verb.CREATE:
                return self._create(text, clause, source)
            case Verb.MOVE | Verb.DELETE | Verb.ORGANISE:
                return self._files(text, verb, clause, source)
            case Verb.LIST:
                return [Goal(verb=verb, text=_list_of(said), source=source)], []
            case Verb.UNDO | Verb.REPEAT | Verb.CANCEL | Verb.HELP | Verb.BRIEF:
                return [Goal(verb=verb, source=source)], []
            case Verb.FIND:
                wanted = quoted(source) or _strip_filler(text, clause.body)
                if not wanted:
                    return [], [Unclear(source=source, reason="no_target")]
                return [Goal(verb=verb, text=wanted, source=source)], []
            case Verb.REVIEW | Verb.RECALL:
                return [Goal(verb=verb, text=rest or None, source=source)], []
            case _:
                if not rest:
                    return [], [Unclear(source=source, reason="no_target")]
                return [Goal(verb=verb, text=rest, source=source)], []

    def _reading(self, clause: _Clause, said: list[str], verb: Verb | None) -> Target | None:
        """`how much RAM is free`, `check the battery`: a reading of the machine."""
        whole = [word.key for word in clause.whole]
        cue = any(find_phrase(whole, phrase) >= 0 for phrase, _ in lex.phrases(lex.REPORT_CUES))
        if verb is None and not cue:
            return None
        if self._projects.matches(said) or self._services.matches(said):
            return None
        if any(key in _SLOW for key in whole):
            return Target(kind=Kind.MACHINE, id="slow", label="slow")
        for reading, spoken in lex.MACHINE.items():
            for name in spoken:
                if find_phrase(whole, keys(name)) >= 0:
                    return Target(kind=Kind.MACHINE, id=reading, label=reading)
        return None

    def _prepare(
        self, clause: _Clause, said: list[str], source: str, project: str | None
    ) -> tuple[list[Goal], list[Unclear]]:
        found = self._projects.matches(said)
        if len(found) > 1:
            return [], [_ambiguous(source, found)]
        if found:
            # "prepare Canzi and juggle": the second part was not understood, and that is worth saying.
            extra = [
                Unclear(source=" ".join(word.text for word in segment), reason="no_action")
                for segment in _segments(clause.body)
                if (keys_said := [word.key for word in segment])
                and _meaningful(keys_said)
                and not self._projects.matches(keys_said)
            ]
            return [Goal(verb=Verb.PREPARE, target=found[0].named.target, source=source)], extra
        leftover = _unknown_owner(said, ())
        if leftover:
            return [], [self._unknown(source)]
        known = self._labels.get(project or "")
        if known:
            return [Goal(verb=Verb.PREPARE, target=known.target, source=source)], []
        return [], [self._which_project(source)]

    def _lifecycle(
        self, text: str, verb: Verb, clause: _Clause, source: str, project: str | None
    ) -> tuple[list[Goal], list[Unclear]]:
        said = [word.key for word in clause.body]
        if verb is Verb.STOP and _is_everything(said):
            everything = Target(kind=Kind.EVERYTHING, id="everything", label="everything NEXUS started")
            return [Goal(verb=verb, target=everything, source=source)], []
        if not _meaningful(said) and verb is not Verb.STOP:
            known = self._labels.get(project or "")
            if known is None:
                return [], [self._which_project(source)]
            return [Goal(verb=verb, target=known.target, source=source)], []

        goals: list[Goal] = []
        unclear: list[Unclear] = []
        named = self._projects.matches(said)
        if len(named) > 1:
            return [], [_ambiguous(source, named)]
        owner = named[0].named.id if named else project
        for segment in _segments(clause.body):
            part = [word.key for word in segment]
            goal, missed = self._thing(text, verb, part, segment, owner)
            goals += goal
            unclear += missed
        # "start Sentinel AI's backend": the project qualifies the backend, it is not a second goal.
        if any(goal.target and goal.target.kind is Kind.TASK for goal in goals):
            goals = [goal for goal in goals if goal.target and goal.target.kind is not Kind.PROJECT]
        return [goal.model_copy(update={"source": source}) for goal in goals], unclear

    def _thing(
        self, text: str, verb: Verb, said: list[str], segment: Sequence[Word], owner: str | None
    ) -> tuple[list[Goal], list[Unclear]]:
        """One named thing: a service, a part of a project, a project or an application."""
        phrase = original(text, segment)
        services = self._services.matches(said)
        if services and services[0].score >= 90:
            return [Goal(verb=verb, target=services[0].named.target)], []
        role = _role(said)
        projects = self._projects.matches(said)
        if role:
            if not projects and _unknown_owner(said, lex.ROLES[role]):
                return [], [self._unknown(phrase)]
            home = projects[0].named.id if projects else owner
            if home is None:
                holders = self._holders(role)
                if len(holders) != 1:
                    return [], [self._which_project(phrase, holders)]
                home = holders[0].id
            label = f"{role} of {self._labels[home].label}"
            return [
                Goal(
                    verb=verb,
                    target=Target(kind=Kind.TASK, id=f"{home}:{role}", label=label),
                    project=home,
                )
            ], []
        if projects:
            return [Goal(verb=verb, target=projects[0].named.target)], []
        apps = self._apps.matches(said)
        if verb is Verb.START and len(apps) == 1:
            return [Goal(verb=Verb.OPEN, target=apps[0].named.target)], []
        if services:
            return [Goal(verb=verb, target=services[0].named.target)], []
        if not _meaningful(said):
            known = self._labels.get(owner or "")
            if known:
                return [Goal(verb=verb, target=known.target)], []
        wanted = " ".join(key for key in _meaningful(said) if verb is not Verb.CHECK or key not in _RUNNING | _IS)
        if verb in {Verb.STOP, Verb.CHECK} and wanted:
            # A program that is running now has no entry in a catalogue. The planner looks it up.
            return [Goal(verb=verb, target=Target(kind=Kind.PROCESS, id=wanted, label=wanted))], []
        return [], [self._unknown(phrase)]

    def _holders(self, role: str) -> list[Named]:
        return [
            project for project in self.catalogue.projects if role in self.catalogue.roles.get(project.id, frozenset())
        ]

    def _open(self, text: str, clause: _Clause, source: str, project: str | None) -> tuple[list[Goal], list[Unclear]]:
        goals: list[Goal] = []
        unclear: list[Unclear] = []
        for segment in _segments(clause.body) or [list(clause.body)]:
            said = [word.key for word in segment]
            target = self._place(text, said, segment, project)
            if isinstance(target, Unclear):
                unclear.append(target)
            else:
                home = target.id.split(":")[0] if target.kind is Kind.TASK else None
                goals.append(Goal(verb=Verb.OPEN, target=target, project=home, source=source))
        return goals, unclear

    def _place(self, text: str, said: list[str], segment: Sequence[Word], project: str | None) -> Target | Unclear:
        phrase = original(text, segment)
        for index, word in enumerate(segment):
            if _ADDRESS.match(word.text) and not self._projects.matches(said):
                address = word.text if "://" in word.text else f"https://{word.text}"
                return Target(kind=Kind.ADDRESS, id=address, label=word.text)
            if word.key == "localhost" or word.key.startswith("localhost:"):
                port = next((later.key for later in segment[index + 1 :] if _PORT.match(later.key)), "")
                address = f"http://{word.key}" + (f":{port}" if port else "")
                return Target(kind=Kind.ADDRESS, id=address, label=address.removeprefix("http://"))
            if _is_path(word.text):
                return Target(kind=Kind.PATH, id=word.text, label=word.text)
        found = self._projects.matches(said)
        role = _role(said)
        if role and role != "database":
            home = found[0].named.id if len(found) == 1 else project
            if home is None and not found:
                holders = self._holders(role)
                if len(holders) != 1:
                    return self._which_project(phrase, holders)
                home = holders[0].id
            if home:
                label = f"{role} of {self._labels[home].label}"
                return Target(kind=Kind.TASK, id=f"{home}:{role}", label=label)
        if len(found) > 1:
            return _ambiguous(phrase, found)
        if found:
            return found[0].named.target
        folder = _folder(said)
        if folder:
            return Target(kind=Kind.PATH, id=folder, label=folder)
        apps = self._apps.matches(said)
        if len(apps) == 1:
            return apps[0].named.target
        if len(apps) > 1:
            return _ambiguous(phrase, apps)
        if not _meaningful(said):
            known = self._labels.get(project or "")
            return known.target if known else self._which_project(phrase)
        return self._unknown(phrase)

    def _remind(self, text: str, clause: _Clause, source: str) -> tuple[list[Goal], list[Unclear]]:
        span = duration(clause.body)
        if span is None:
            return [], [Unclear(source=source, reason="no_target")]
        minutes, start, end = span
        before = [word for word in clause.body[:start] if word.key not in {"in", "dans", "for", "de", "mn", "b3d", "f"}]
        after = list(clause.body[end:])
        while after and (after[0].is_break or after[0].key in {"to", "that", "de", "que", "d", "bach", "belli"}):
            after.pop(0)
        message = original(text, after) or original(text, before)
        return [Goal(verb=Verb.REMIND, minutes=minutes, text=message or None, source=source)], []

    def _create(self, text: str, clause: _Clause, source: str) -> tuple[list[Goal], list[Unclear]]:
        said = [word.key for word in clause.body]
        folder_words = {"folder", "directory", "dossier", "repertoire", "dosi", "dossi"}
        if folder_words & set(said):
            position = next(index for index, key in enumerate(said) if key in folder_words)
            name = quoted(source) or _name_after(text, clause.body[position + 1 :])
            if not name:
                return [], [Unclear(source=source, reason="no_target")]
            place = _path_in(clause.body) or _folder(said) or "documents"
            target = Target(kind=Kind.PATH, id=place, label=place)
            return [Goal(verb=Verb.CREATE, target=target, text=name, source=source)], []
        note = quoted(source) or _strip_filler(text, clause.body, extra={"note", "called", "that", "que", ":"})
        if not note:
            return [], [Unclear(source=source, reason="no_target")]
        return [Goal(verb=Verb.CREATE, text=note, source=source)], []

    def _files(self, text: str, verb: Verb, clause: _Clause, source: str) -> tuple[list[Goal], list[Unclear]]:
        paths = [word.text for word in clause.body if _is_path(word.text)]
        said = [word.key for word in clause.body]
        folder = _folder(said)
        if verb is Verb.MOVE:
            destination = paths[1] if len(paths) > 1 else folder
            if not paths or not destination:
                return [], [Unclear(source=source, reason="no_target")]
            origin = Target(kind=Kind.PATH, id=paths[0], label=paths[0])
            return [Goal(verb=verb, target=origin, destination=destination, source=source)], []
        place = paths[0] if paths else folder if verb is Verb.ORGANISE else None
        if place is None:
            return [], [Unclear(source=source, reason="no_target")]
        return [Goal(verb=verb, target=Target(kind=Kind.PATH, id=place, label=place), source=source)], []

    # -- what could not be read ---------------------------------------------------------------

    def _unknown(self, source: str) -> Unclear:
        return Unclear(source=source, reason="unknown_target")

    def _which_project(self, source: str, among: Iterable[Named] = ()) -> Unclear:
        options = tuple(named.target for named in (tuple(among) or self.catalogue.projects))[:6]
        return Unclear(source=source, reason="no_project", options=options)


# -- helpers ----------------------------------------------------------------------------------


def _without_wake_word(tokens: list[Word]) -> list[Word]:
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


_POLITE = tuple(sorted((keys(phrase) for phrase in lex.POLITE), key=len, reverse=True))
_LEAD_IN = frozenset({"then", "also", "just", "now", "puis", "ensuite", "aussi", "maintenant", "daba", "o", "w"})


def _opening(tokens: Sequence[Word], index: int) -> tuple[int, Verb, Language, int] | None:
    """The verb that begins at `index`, skipping politeness: where it is, what it is, where it ends."""
    plain = [word.key for word in tokens]
    moved = True
    while moved and index < len(plain):
        moved = False
        for phrase in _POLITE:
            if tuple(plain[index : index + len(phrase)]) == phrase:
                index += len(phrase)
                moved = True
                break
        if index < len(plain) and (plain[index] in _LEAD_IN or tokens[index].is_break):
            index += 1
            moved = True
    for phrase, verb, language in lex.OPENINGS:
        if tuple(plain[index : index + len(phrase)]) == phrase:
            return index, verb, language, index + len(phrase)
    return None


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


def _clause(tokens: Sequence[Word], opening: tuple[int, Verb, Language, int] | None) -> _Clause:
    whole = tuple(_trim(tokens))
    if opening is None:
        return _Clause(None, None, whole, whole)
    # Positions in `opening` refer to the full sentence, so find the verb again inside the clause.
    local = _opening(whole, 0)
    if local is None:
        return _Clause(None, None, whole, whole)
    return _Clause(local[1], local[2], tuple(_trim(whole[local[3] :])), whole)


def _segments(body: Sequence[Word]) -> list[list[Word]]:
    """`the backend and the frontend of X` → two things to act on."""
    segments: list[list[Word]] = [[]]
    for word in body:
        if word.is_break or word.key in lex.JOINERS:
            segments.append([])
        else:
            segments[-1].append(word)
    return [segment for segment in segments if segment]


def _meaningful(said: Sequence[str]) -> list[str]:
    pronouns = {key for phrase in lex.THIS_PROJECT for key in keys(phrase)}
    noise = lex.FILLER | pronouns | {key for phrase in lex.ENVIRONMENT for key in keys(phrase)}
    return [key for key in said if key not in noise and key not in {",", ".", "!", "?", ":", ";"}]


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


def _unknown_owner(said: Sequence[str], role: Sequence[str]) -> bool:
    """`the backend of Foo` where Foo is not a known project must not act on another one."""
    known = {key for name in role for key in keys(name)}
    for index, key in enumerate(said[:-1]):
        if key in _BELONGS:
            rest = [word for word in _meaningful(said[index + 1 :]) if word not in known]
            if rest:
                return True
    return False


def _is_everything(said: Sequence[str]) -> bool:
    spoken = [keys(phrase) for phrase in lex.EVERYTHING]
    return any(find_phrase(said, phrase) == 0 for phrase in spoken) and len(said) <= 7


def _is_path(text: str) -> bool:
    return bool(re.match(r"^([A-Za-z]:\\|~|\.{0,2}/)", text)) and text not in {"/", "."}


def _path_in(body: Sequence[Word]) -> str | None:
    return next((word.text for word in body if _is_path(word.text)), None)


def _name_after(text: str, body: Sequence[Word]) -> str:
    """The name in `folder called Reports in Documents`."""
    skip = {"called", "named", "appele", "nomme", "smito", "smitou"}
    stop = {"in", "dans", "inside", "f", "fi", "on", "sur"}
    kept: list[Word] = []
    for word in body:
        if word.key in skip and not kept:
            continue
        if word.key in stop or word.is_break or _is_path(word.text):
            break
        kept.append(word)
    return original(text, kept)


def _strip_filler(text: str, body: Sequence[Word], extra: set[str] | None = None) -> str:
    noise = {
        "a",
        "an",
        "the",
        "for",
        "me",
        "my",
        "un",
        "une",
        "le",
        "la",
        "les",
        "l",
        "mon",
        "ma",
        "mes",
        "liya",
    }
    noise |= extra or set()
    kept = list(body)
    while kept and (kept[0].key in noise or kept[0].is_break):
        kept.pop(0)
    return original(text, kept)


def _list_of(said: Sequence[str]) -> str:
    topics = {
        "projects": {"project", "projects", "projet", "projets", "projat", "repos", "repositories"},
        "automations": {"automation", "automations", "routines", "schedules", "rules"},
        "services": {"services", "databases"},
        "runs": {"running", "servers", "started", "runs", "lance"},
        "memory": {"memories", "notes", "souvenirs"},
    }
    for topic, spoken in topics.items():
        if spoken & set(said):
            return topic
    return "projects"


def _is_question(tokens: Sequence[Word]) -> bool:
    if not tokens:
        return False
    plain = [word.key for word in tokens]
    if plain[-1] == "?":
        return True
    return any(find_phrase(plain, phrase) == 0 for phrase, _ in lex.phrases(lex.QUESTION_CUES))


_GREETINGS = frozenset(
    ["hello", "hi", "hey", "bonjour", "bonsoir", "salut", "salam", "slm", "coucou", "morning", "evening", "good"]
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
    ]
)
_ASKS_IF = frozenset(["is", "are", "wach", "est-ce"])
_IS = frozenset(["is", "are", "wach", "est-ce", "que", "qu", "that", "if", "si", "whether", "repond", "answers"])
_SLOW = frozenset(
    ["slow", "slowly", "lagging", "lent", "lente", "lente", "rame", "ramer", "lagge", "t9il", "t9ila", "tqil"]
)


def _asked_program(said: Sequence[str]) -> str:
    """`is node still running?` → `node`. Empty when the sentence asks something else."""
    plain = [key for key in said if key != "?"]
    if not plain or not _RUNNING & set(plain) or (plain[0] not in _ASKS_IF and plain[-1] not in _RUNNING):
        return ""
    known = _RUNNING | _IS | {"still", "encore", "toujours", "mazal", "you", "it", "this", "tu", "nta", "what", "who"}
    named = [key for key in _meaningful(plain) if key not in known]
    return " ".join(named) if 1 <= len(named) <= 3 else ""


def _is_greeting(said: Sequence[str]) -> bool:
    """`good morning nexus` with nothing else to do."""
    left = [
        key for key in said if key not in lex.WAKE_WORDS and key not in {",", "!", ".", "?", "sba7", "lkhir", "l-khir"}
    ]
    return bool(left or "sba7" in said) and all(key in _GREETINGS for key in left)


def _names_an_error(said: Sequence[str]) -> bool:
    words_for_error = {"error", "erreur", "l-erreur", "errors", "erreurs"}
    asks = {
        "explain",
        "explique",
        "chre7",
        "why",
        "pourquoi",
        "what",
        "quoi",
        "3lach",
        "chno",
        "read",
        "lis",
    }
    return bool(words_for_error & set(said)) and bool(asks & set(said))


def _port_question(said: Sequence[str]) -> int | None:
    """`which process is using port 3000`, `qui utilise le port 5432`, `chkoun khddam f port 8000`."""
    asked = next((index for index, key in enumerate(said) if key in {"port", "ports"}), None)
    if asked is None or not (
        {"which", "what", "who", "qui", "quel", "quoi", "chkoun", "chno", "is", "using", "utilise"} & set(said)
    ):
        return None
    after = said[asked + 1 :]
    return next((int(key) for key in after if key.isdigit() and 1 <= int(key) <= 65535), None)


def _ambiguous(source: str, found: Sequence[Match]) -> Unclear:
    return Unclear(source=source, reason="ambiguous", options=tuple(match.named.target for match in found)[:6])


def language_of(text: str) -> Language:
    return _language(words(text))


def _language(tokens: Sequence[Word], fallback: Language = Language.ENGLISH) -> Language:
    """The language of the sentence: verbs count most, then the small words around them."""
    plain = [word.key for word in tokens]
    votes = dict.fromkeys(Language, 0.0)
    for language, hints in lex.HINTS.items():
        votes[language] += sum(1.0 for key in plain if key in hints)
    for phrase, _, language in lex.OPENINGS:
        if find_phrase(plain, phrase) >= 0:
            votes[language] += 2.0 if len("".join(phrase)) > 3 else 1.0
    for table in (lex.REPORT_CUES, lex.QUESTION_CUES):
        for phrase, language in lex.phrases(table):
            if find_phrase(plain, phrase) >= 0:
                votes[language] += 1.5
    # "prépare" and "prepare" fold to the same word. The accent tells them apart.
    votes[Language.FRENCH] += 2.0 * any(re.search("[àâçéèêëîïôùûœ]", word.text.lower()) for word in tokens)
    # Digits inside words (7ell, 3afak, d9i9a) are how Darija is typed in Latin letters.
    votes[Language.DARIJA] += sum(
        2.0
        for key in plain
        if re.search(r"[a-z][379]|[379][a-z]", key) and not re.match(r"^\d+(h|am|pm|min|mn|s|gb|mb)\d*$", key)
    )
    best = max(votes.values())
    if best == 0:
        return fallback
    leaders = [language for language, count in votes.items() if count == best]
    return fallback if fallback in leaders else leaders[0]
