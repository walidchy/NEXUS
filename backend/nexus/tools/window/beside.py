"""How a small model reads a request that is about the window of a program, and what comes back from its steps there.

Asked to open Notepad, write a list and save it, a model of two billion numbers opens Notepad and then writes a file with
another tool. A sentence in its instructions or in the description of a tool did not change that. One line beside the
request does, because that is the last thing it reads: which program is meant, and with which tool to begin. Once in ten
times it then wrote “Shopping list” into a window that it had not read, and told the user that the list was there. With
the next call as the last words after the program was opened, it reads the window first, and writes all of the list.

What helps it elsewhere can lead it astray here, and is then left out. Told where a file with “note” in its name is, it went
to that file for “the note that is open in Notepad”, eight times of nine.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from nexus.application.instructions import FIRST, NOW, SAY_IT, in_that_language
from nexus.domain.language.known import program_of
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.text import find_phrase, fold, keys
from nexus.domain.language.types import Language
from nexus.infrastructure.hands import HandsError, Window
from nexus.infrastructure.hosts import Application
from nexus.providers.base import Turn
from nexus.tools.base import Toolbox
from nexus.tools.window import ahead, document, limits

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
# “"notes.txt" is in Documents.”, for a request with “note” in it, and where to begin with it. See `at_hand`.
_WHERE_FILES_ARE = re.compile(r'\n\n\[(?:"[^"\n]+" is in [^"\n]+\. ?)+(?:Begin with files_\w+, path: "[^"\n]+"\.)?\]')
_A_FILE = re.compile(r'"([^"\n]+)" is in ')
# A request that goes on with the one before it: “add milk to it”, “save it on my desktop”, « ajoute-y du riz », `zid fiha`.
_GOES_ON = re.compile(
    r"\b(?:add|append|insert|put|save|ajoute\w*|rajoute\w*|mets|enregistr\w*|sauvegard\w*|sauvgard\w*|zid\w*)\b|"
    r"\b(?:in|on|to|into|from|below|under|about) (?:it|there|them)\b|\bdoes it say\b|\bdedans\b|-y\b|\bfiha?\b|"
    r"\b(?:the|this|that|my|la|le|ma|mon|cette|ce) (?:list|note|text|letter|page|form|liste|texte|lettre|formulaire)\b|"
    r"زيد|ضيف|سجل|فيها|فيه"
)
# And one that goes somewhere else: into the calendar, a project, a file with a name.
_ELSEWHERE = re.compile(
    r"\b(?:calend\w+|agenda|remind\w*|rappel\w*|e-?mails?|messages?|whatsapp|alarm\w*|timer|minuteur|proje\w+|sites?|"
    r"websites?|folders?|dossiers?|files?|fichiers?|repo\w*|git\w*|volume|musi\w+|browser|youtube|memory|memoire)\b|"
    r"\b(?:to|in|into|from|a|dans|f|l) \S+\.[a-z]\w{1,3}\b"
)
# `kteb fih lista dyal t9dya` is “write a list”. The model put it as « écris la liste des courses », and then it wrote these
# words down and nothing below them, five times of five.
_SOME_LIST = re.compile(r"\b(?:kteb|ktb|nkteb|dir|sawb|wejjed)\b(?!.*\b(?:l|la|had) ?-?list[ae]\b).*\blist[ae]\b")
_THE_LIST = re.compile(r"\bla liste d(?:es|e) ", re.IGNORECASE)
# After these the window of the program comes up. A file is only opened for one that shows it.
_OPENED_BY = frozenset({"app.open", "files.open"})
# The last words of each result, and those of a step in a window that is not the last one.
_BEFORE_AN_ANSWER = in_that_language(Language.FRENCH)
_A_CALL = re.compile(r"\bYour next call\b|\bwindow_[a-z]+\b")


class _Called(NamedTuple):
    """A program by one of its names, what it is called here, and whether it is open."""

    name: str
    program: str
    is_open: bool
    # Which one it is, when it is a known one: “Bloc-notes” is the Notepad of a Windows in French.
    id: str = ""


class Beside:
    """Reads it for one task: the same turn is read the same way however often that is."""

    def __init__(self, box: Toolbox) -> None:
        self._box = box
        self._read: dict[str, str] = {}
        # The request in the words the model was given, and the program it is about. A step reminds the model of the one,
        # and begins with the other when it is asked to write before it has read.
        self.asked = self.program = ""
        # What the answer is to be in: “French”, or “simple French” for a request in Darija.
        self.language = ""
        # The text that is to be changed in it, when one of the user's files is meant.
        self.document: document.Document | None = None
        # The window of the request before, when this one goes on there.
        self.window: Window | None = None
        # What was said in Darija. The model is given it in French, and the name of a program may be lost on the way.
        self._in_darija = ""
        self._before = ""

    def __call__(self, turn: Turn) -> str:
        """The words of this turn for a small model. Only the turn that holds a request has the sentence before it."""
        content = turn["content"]
        if turn["role"] == "tool":
            opened = turn.get("call", {}).get("name") in _OPENED_BY and content.startswith("OK")
            return _to_go_on(content, f'window_read(app: "{self.program}")' if opened and self.program else "")
        # The second time, after an answer without a tool, it is asked in other words.
        manner, begins, asked = content.partition(FIRST if FIRST in content else NOW)
        if not begins:
            _, is_darija, said = content.partition(SAY_IT)
            if is_darija:
                self._in_darija = said.strip()
            else:
                self._before = content
            return content
        if content not in self._read:
            self.asked = asked.strip().split("\n\n")[0]
            if _SOME_LIST.search(fold(self._in_darija)):
                a_list = _THE_LIST.sub("une liste de ", self.asked)
                content, self.asked = content.replace(self.asked, a_list), a_list
            self.language = named[1] if (named := _ANSWER_IN.match(manner)) else ""
            self._read[turn["content"]] = self._as_read(content)
        return self._read[turn["content"]]

    @property
    def said(self) -> str:
        """The request in the words of the user."""
        return self._in_darija or self.asked

    def _as_read(self, content: str) -> str:
        if _HOW.match(self.asked.strip()):
            return content
        try:
            windows = self._box.hands.windows()
        except HandsError:
            return content
        texts = [text for text in (self.asked, self._in_darija) if text]
        for text in texts:
            said = keys(text)
            for name, program, is_open, id in self._programs(windows):
                if _is_meant(name, said, is_open and _written_as_a_name(name, text)):
                    if not any(word[0].isalnum() for word in {*said} - _ONLY_OPENS - {*keys(name)}):
                        return content  # it is to be opened, and nothing is to be done in it
                    self.program = program
                    self.document = document.meant(texts, self._box.places) if id == "notepad" else None
                    if is_open or self.document:
                        content = self._without_files(content, text, windows)
                    return f"{content}\n\n[{self._begins(is_open, windows)}{ahead.how_to_write(self.asked)}]"
            if windows and _WINDOW & set(said):
                about = "[This is about the window of the program in front. Begin with window_read.]"
                return f"{self._without_files(content, text, windows)}\n\n{about}"
        if self._goes_on(windows):
            # “If you know the answer, say it” is no sentence for it: what was said before reads like an answer.
            content = self._without_files(content, self.asked, windows).replace(FIRST, NOW)
            about = f"This goes on in the window of {self.program}, which is still open. Begin with window_read."
            return f"{content}\n\n[{about}{ahead.how_to_write(self.asked)}]"
        return content

    def _goes_on(self, windows: list[Window]) -> bool:
        """Whether it is about the window of the request before. “Add milk to it” was answered with “I have added milk”,
        after a look at the file or without one."""
        last = self._box.hands.worked_in
        if last is None or not last.asked or not fold(with_digits(self._before)).startswith(fold(last.asked)):
            return False
        said = fold(f"{self.asked} {self._in_darija}")
        if _GOES_ON.search(said) and not _ELSEWHERE.search(said):
            self.window = next((one for one in windows if (one.id, one.app) == (last.window.id, last.window.app)), None)
            self.program = last.program if self.window else ""
        return self.window is not None

    def _begins(self, is_open: bool, windows: list[Window]) -> str:
        if self.document and not any(document.shows(window.title, self.document.file) for window in windows):
            name, path = self.document.file.name, self.document.path
            return f'{name} is not open yet. Begin with files_open, path: "{path}", then window_read.'
        if is_open:
            return f"{self.program} is open on this computer. Begin with window_read."
        return f"{self.program} is a program on this computer. Begin with app_open, then window_read."

    def _without_files(self, content: str, asked: str, windows: list[Window]) -> str:
        """The request without the places of files, as long as they are not needed: what is open is in its window, and a name
        that is only a little like what was said is not meant."""
        where = _WHERE_FILES_ARE.search(content)
        if where is None:
            return content
        known = self.document.file.name if self.document else ""
        others = (Path(name) for name in _A_FILE.findall(where[0]) if name != known)
        needed = (file for file in others if not any(document.shows(window.title, file) for window in windows))
        return content if any(fold(file.name) in fold(asked) for file in needed) else content.replace(where[0], "")

    def _programs(self, windows: list[Window]) -> Iterator[_Called]:
        """Every name a program goes by. Those that are open come first."""
        running = {window.app.casefold() for window in windows}
        for window in windows:
            if (
                (name := _name_in(window))
                and not limits.of_window(window, limits.full(self._box))
                and not _browser(window.app)
            ):
                known = program_of(f"{window.app.casefold()}.exe", "", "")
                yield _Called(name, name, True, known.id if known else "")
        apps = [
            (app, app.file.removesuffix(".exe") in running)
            for app in self._box.applications
            if not _elsewhere(app, limits.full(self._box))
        ]
        for app, is_open in sorted(apps, key=lambda found: not found[1]):
            known = program_of(app.file, app.package, app.name)
            id = known.id if known else ""
            yield _Called(app.name, app.name, is_open, id)
            if known:
                # On a Windows in French it is called “Bloc-notes”, and people say “Notepad” all the same.
                yield _Called(known.name, known.name, is_open, id)
                yield from (_Called(name, app.name, is_open, id) for name in known.also)


def _to_go_on(content: str, call: str = "") -> str:
    """What came back from a step, with the call that comes next as its last words, also when the one before went wrong. With
    “(Answer in French.)” behind it, the model said that the line is in the note, four times of six, and had not written it."""
    body = content.removesuffix(_BEFORE_AN_ANSWER).rstrip()
    if call:
        return f"{body}\nYour next call: {call}"
    return body if _A_CALL.search(body.rpartition("\n")[2]) else content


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
