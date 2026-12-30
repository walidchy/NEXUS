"""What a small model is told beside a request that is about the window of a program, and beside the opening of that program.

Asked to open Notepad, write a list and save it, a model of two billion numbers opens Notepad and then writes a file with
another tool. A sentence in its instructions or in the description of a tool did not change that. One line beside the
request does, because that is the last thing it reads: which program is meant, and with which tool to begin. Once in ten
times it then wrote “Shopping list” into a window that it had not read, and told the user that the list was there. With
the next call as the last words after the program was opened, it reads the window first, and writes all of the list.
"""

import re
from collections.abc import Iterator

from nexus.application.instructions import FIRST, SAY_IT
from nexus.domain.language.known import program_of
from nexus.domain.language.text import find_phrase, keys
from nexus.infrastructure.hands import HandsError, Window
from nexus.infrastructure.hosts import Application
from nexus.providers.base import Turn
from nexus.tools.base import Toolbox
from nexus.tools.window import ahead, limits

_ANSWER_IN = re.compile(r"Answer in ([\w ]+),")
# “How do I print in Notepad?” wants to be told, and not to be shown.
_HOW = re.compile(r"(?i)^\W*(?:how|comment|kif|kifach|kifash|kifach|كيف|كيفاش)\b")
# What is said right before the name of a program in which something is to be done, and what may stand in between.
_OPENS = frozenset(
    ["open", "launch", "start", "ouvre", "ouvrir", "lance", "lancer", "7ell", "hell", "fte7", "ftah", "lansi"]
)
_IN = _OPENS | {
    *("in", "into", "inside", "within", "on", "with", "using", "to", "of", "from", "dans", "sur", "avec", "de", "du"),
    *("f", "fi", "b", "dyal"),
}
_BETWEEN = frozenset(
    ["the", "my", "our", "le", "la", "les", "l", "mon", "ma", "notre", "had", "programme", "program", "application"]
)
_WINDOW = frozenset(["window", "fenetre", "fenetra", "l-fenetre", "l-fenetra"])
_PROGRAM = _WINDOW | {"program", "app", "application", "programme", "logiciel", "appli"}
# What else is said when a program is only to be opened: “could you open Notepad for me, please?”
_ONLY_OPENS = _OPENS | _BETWEEN | _PROGRAM
_ONLY_OPENS |= {
    *("please", "now", "for", "me", "can", "could", "you", "would", "i", "want", "to", "up", "a", "new"),
    *("s'il", "te", "plait", "peux", "tu", "moi", "pour", "maintenant", "veux", "je", "un", "une"),
    *("nouveau", "nouvelle", "3afak", "daba", "liya", "bghit", "wahed"),
}
# What these are opened for, a file or a sum, NEXUS makes better without their window.
_BETTER_WITHOUT = frozenset({"word", "excel", "powerpoint", "acrobat", "calculator", "copilot", "snipping-tool"})
# Names of programs that are also words of every day: “what is the weather” is not about the program Weather.
_EVERYDAY = frozenset(
    [
        *("photos", "music", "camera", "weather", "news", "mail", "files", "documents", "pictures", "videos", "clock"),
        *("store", "maps", "settings", "help", "run", "notes", "calendar", "people", "contacts", "messages", "phone"),
        *("games", "tips", "services"),
    ]
)


class Beside:
    """Says it for one task: the same turn gets the same line however often it is read."""

    def __init__(self, box: Toolbox) -> None:
        self._box = box
        self._said: dict[str, str] = {}
        # The request in the words the model was given, and the program it is about. A step reminds the model of the one,
        # and begins with the other when it is asked to write before it has read.
        self.asked = self.program = ""
        # What the answer is to be in: “French”, or “simple French” for a request in Darija.
        self.language = ""
        # What was said in Darija. The model is given it in French, and the name of a program may be lost on the way.
        self._in_darija = ""

    def __call__(self, turn: Turn) -> str:
        """The line for this turn, or nothing. Only the turn that holds a request has the sentence before it."""
        if turn["role"] == "tool":
            opened = turn.get("call", {}).get("name") == "app.open" and turn["content"].startswith("OK")
            return f'\nYour next call: window_read(app: "{self.program}")' if opened and self.program else ""
        content = turn["content"]
        manner, begins, asked = content.partition(FIRST)
        if not begins:
            self._in_darija = content.partition(SAY_IT)[2] or self._in_darija
            return ""
        if content not in self._said:
            self.asked = asked.strip().split("\n\n")[0]
            self.language = named[1] if (named := _ANSWER_IN.match(manner)) else ""
            self._said[content] = self._line(self.asked)
        return self._said[content]

    def _line(self, asked: str) -> str:
        if _HOW.match(asked.strip()):
            return ""
        try:
            windows = self._box.hands.windows()
        except HandsError:
            return ""
        for text in filter(None, (asked, self._in_darija)):
            said = keys(text)
            for name, program, is_open in self._programs(windows):
                if _is_meant(name, said, is_open and _written_as_a_name(name, text)):
                    if not any(word[0].isalnum() for word in {*said} - _ONLY_OPENS - {*keys(name)}):
                        return ""  # it is to be opened, and nothing is to be done in it
                    steps = "Begin with window_read." if is_open else "Begin with app_open, then window_read."
                    state = "is open on this computer" if is_open else "is a program on this computer"
                    self.program = program
                    return f"\n\n[{program} {state}. {steps}{ahead.how_to_write(asked)}]"
            if windows and _WINDOW & set(said):
                return "\n\n[This is about the window of the program in front. Begin with window_read.]"
        return ""

    def _programs(self, windows: list[Window]) -> Iterator[tuple[str, str, bool]]:
        """Every name a program goes by, what it is called here, and whether it is open. Those that are open come first."""
        running = {window.app.casefold() for window in windows}
        for window in windows:
            if (
                (name := _name_in(window))
                and not limits.of_window(window, limits.full(self._box))
                and not _browser(window.app)
            ):
                yield name, name, True
        apps = [
            (app, app.file.removesuffix(".exe") in running)
            for app in self._box.applications
            if not _elsewhere(app, limits.full(self._box))
        ]
        for app, is_open in sorted(apps, key=lambda found: not found[1]):
            yield app.name, app.name, is_open
            if known := program_of(app.file, app.package, app.name):
                # On a Windows in French it is called “Bloc-notes”, and people say “Notepad” all the same.
                yield known.name, known.name, is_open
                yield from ((name, app.name, is_open) for name in known.also)


def _name_in(window: Window) -> str:
    """“Untitled - Notepad” is the window of Notepad."""
    return re.split(r"\s[-–—|]\s", window.title)[-1].strip()


def _browser(program: str) -> bool:
    known = program_of(f"{program.casefold()}.exe", "", "")
    return known is not None and known.role == "browser"


def _elsewhere(app: Application, open_to_all: bool) -> bool:
    known = program_of(app.file, app.package, app.name)
    if known and (known.role or known.id in _BETTER_WITHOUT):
        return True
    return limits.of_window(Window(0, app.name, app.file.removesuffix(".exe") or app.name), open_to_all) is not None


def _as_one(words: tuple[str, ...]) -> tuple[str, ...]:
    """“Bloc note” is heard and written as often as “bloc-notes”."""
    return tuple(word.removesuffix("s") if len(word) > 3 else word for word in words)


def _written_as_a_name(name: str, asked: str) -> bool:
    """“Add Sara in Contacts”, with a capital letter in the middle of the sentence, and not “in my Photos folder”."""
    return name[:1].isupper() and re.search(rf"\w\S* {re.escape(name)}(?!\w| (?:folder|dossier))", asked) is not None


def _is_meant(name: str, said: tuple[str, ...], as_a_name: bool = False) -> bool:
    """Whether a request is about the window of this program, and does not only hold a word of its name."""
    words, spoken = _as_one(keys(name)), _as_one(said)
    # In Darija the article is written in front of a name as one word with it: “f lbloc-notes”.
    at = find_phrase(tuple(word[1:] if words and word == f"l{words[0]}" else word for word in spoken), words)
    if at < 0:
        return False
    around = {*said[max(0, at - 4) : at], *said[at + len(words) : at + len(words) + 2]}
    if around & _PROGRAM or _WINDOW & set(said):
        return True
    before = next((word for word in reversed(said[:at]) if word not in _BETWEEN), "")
    everyday = any(words == _as_one((word,)) for word in _EVERYDAY)
    return before in (_OPENS if everyday and not as_a_name else _IN)


__all__ = ["Beside"]
