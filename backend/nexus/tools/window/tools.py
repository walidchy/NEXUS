"""The four tools: read a window, write into a field of it, press something in it, and save what is open there.

Others wrote what a window says, so a task that has read one shows every change before it is made. After each change the
window is read again, and what is reported is what it says then.
"""

import asyncio
import re
import time
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Annotated, Any, ClassVar

from pydantic import BeforeValidator

from nexus.application.say import say
from nexus.domain.language.control import ANY_KEYS, ENDS_SOMETHING, SHORTCUTS
from nexus.domain.language.text import brief, fold
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.infrastructure.hands.base import CLICKABLE, WRITABLE, find_control
from nexus.providers.local import BESIDE
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.security.redaction import holds_secret, redact
from nexus.tools.base import Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.desktop import FINAL, mark
from nexus.tools.window import ahead, files, limits, texts, view
from nexus.tools.window.beside import Beside
from nexus.tools.window.work import (
    ANSWERS,
    FIRST_DIALOG,
    NOTHING_NEW,
    TASK,
    Task,
    Work,
    asked,
    asked_about,
    at_work,
    called,
)

# These show more of a window, or less, and change nothing in it. These press what the window has chosen by itself.
_HARMLESS = frozenset({"esc", "tab", "shift+tab", "pageup", "pagedown", "ctrl+n"})
_CONFIRMS = frozenset({"enter", "space", "ctrl+enter"})
_ALSO_SAID = {
    "return": "enter",
    "escape": "esc",
    "control": "ctrl",
    "del": "delete",
    "page up": "pageup",
    "page down": "pagedown",
}
_SAID = re.compile(rf"\b(?:{'|'.join(_ALSO_SAID)})\b")
# A yes to one of these questions loses something: “list.txt already exists. Do you want to replace it?”
_LOSES = re.compile(
    r"\b(replace|overwrite|delete|remove|erase|discard|lose|lost|clear all|without saving|don't save|permanently|undone|"
    r"can't recover|remplacer|ecraser|supprimer|effacer|perdre|perdues?|sans enregistrer|ne pas enregistrer|definitivement|"
    r"irreversible)\b|"
    r"استبدال|حذف|فقدان"
)
# So many new lines in a window are an answer to a button. More of them are another page.
_FEW = 3
_IS_A_NO = re.compile(r"^\W*(no|non|cancel|annuler|keep|back|retour|لا|الغاء)\b")
# A small model sends the number as a number, and sometimes the whole line of the list.
Named = Annotated[str, BeforeValidator(lambda said: str(said) if isinstance(said, int) else said)]


class _Next:
    """What a model is told after a step, in NEXUS's own words: how to go on in the window as it stands now."""

    def __get__(self, tool: object, owner: type) -> str:
        task = TASK.get()
        return ahead.in_its_language(task.work.next, task.beside.language) if task and task.work else ""


class _WindowTool[P: Params](Tool[P]):
    risk = Risk.SENSITIVE
    offered = True
    instant = True
    # What a document says is the user's own, and what a page or a message says is not. A window does not say which it is.
    brings = frozenset({"outside", "private"})
    window = True
    limit: ClassVar[float] = 45.0
    then = _Next()

    def available(self, box: Toolbox) -> bool:
        """Asked when a task begins. Beside these tools, a small model is also told when a request is one for them."""
        offered = box.settings.current.desktop_control and box.hands.reach
        task = Task(Beside(box))
        TASK.set(task)
        BESIDE.set(task.beside if offered else None)
        return offered

    @staticmethod
    def _off(box: Toolbox) -> str | None:
        on = box.settings.current.desktop_control
        return None if on else "Operating other applications is off. Turn it on in Settings"

    @staticmethod
    def _told(work: Work, box: Toolbox, whole: bool = False) -> str:
        if work.now is None:
            return "The window is closed."
        work.told = True
        shown = view.letters(whole)
        return str(redact(view.written(work.now, called(work.now, box), work.seen, work.listed, shown)))


class ReadParams(Params):
    app: str = ""


class WindowRead(_WindowTool[ReadParams]):
    name = "window.read"
    risk = Risk.READ_ONLY
    summary = (
        "Read the window of a program that is open, or the page a browser shows: what it says, and its fields, buttons, "
        "links and menus, each with a number. It is how you do in a program or on a site what the user would do there "
        "with the mouse and the keyboard: write in Notepad, fill in a form, change an option, look for somebody on a "
        "site and write to them, press what a page offers. `app` is the name of the program, like Notepad, WhatsApp or "
        "Chrome."
    )
    params = ReadParams

    def title(self, params: ReadParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, app=params.app or say("window.front", language))

    def scope(self, params: ReadParams, box: Toolbox) -> Scope:
        name = params.app.strip()
        forbidden = self._off(box) or limits.of_window(Window(0, name, name), limits.full(box))
        return Scope(key=f"window:{fold(name)}", label=name or "The window in front", forbidden=forbidden)

    async def run(self, params: ReadParams, box: Toolbox) -> Outcome:
        task = TASK.get() or Task(Beside(box))
        before, task.work = task.work, await asyncio.to_thread(Work.begin, params.app.strip(), box)
        TASK.set(task)
        work = task.work
        if before:
            work.goes_on_from(before)
        work.next = ahead.after_a_look(work.listed, box.places.home, asked(), asked_about())
        # What was read in one program can be carried into another one from here on.
        second = before is not None and before.home.app != work.home.app
        return Outcome(
            summary=f"Read the window of {called(work.home, box)}",
            data={"window": work.home.title, "listed": len(work.listed), **({"second": True} if second else {})},
            told=self._told(work, box, whole=True),
        )


class _Change[P: Params](_WindowTool[P]):
    """One change in the window that was read last."""

    # A form with five fields would be five questions. One yes can be for all of them, in this program and this task.
    spreads = "commands"

    @staticmethod
    def _never(work: Work, box: Toolbox) -> str | None:
        """Why nothing is changed in this window as it stands, whatever it would be."""
        return limits.of_window(work.now or work.home, limits.full(box)) or limits.of_page(work.seen, limits.full(box))

    def _scope(self, work: Work, what: str, forbidden: str | None, box: Toolbox) -> Scope:
        window = work.now or work.home
        # Whoever is asked for a yes to “Yes” is shown what the question is.
        said, program = brief(_question(work), 110), called(window, box)
        return Scope(
            key=f"window:{window.app.casefold()}:{what}",
            label=" · ".join(filter(None, [program, window.title, said, what]))[:240],
            forbidden=self._off(box) or forbidden,
            within=re.sub(r"[\\/]", " ", program),
        )


def _question(work: Work) -> str:
    """What a dialog asks, when it is a small one that says something and wants a button."""
    over = work.now is not None and (work.now.id != work.home.id or view.asks(work.seen))
    if not over or view.for_a_file(work.seen) or len(work.listed) > 6:
        return ""
    return " ".join(" ".join(one.name.split()) for one in work.seen if one.role == "text")


def _lines(work: Work) -> set[str]:
    """What the window says by itself, and not in a field or on a button."""
    return {one.name for one in work.seen if one.role == "text"}


def _again(control: Control, seen: Iterable[Control]) -> Control:
    """The same control in the window as it is now."""
    same = [one for one in seen if (one.role, one.name, one.key) == (control.role, control.name, control.key)]
    if not same:
        raise HandsError("That is not in the window any more. Read the window again.")
    return min(same, key=lambda one: abs(one.left - control.left) + abs(one.top - control.top))


def _by_key(keys: Collection[str], seen: Iterable[Control]) -> Control:
    """The control that Windows itself has named like this."""
    found = next((one for one in seen if one.key in keys), None)
    if found is None:
        raise HandsError("The dialog for the file is not there any more.")
    return found


def _numbered(said: str, work: Work, roles: frozenset[str]) -> Control:
    """The control with this number, or with this name: “3”, “3. button Save”, “Save”."""
    said = said.strip()
    number = re.match(r"\[?#?(\d{1,3})\b[.):\]]?", said)
    if not work.told and (number or roles is WRITABLE):
        # The model has not seen the list. Where there is one place to write, that is the one it means.
        fields = [control for control in work.listed if control.role in WRITABLE]
        if roles is WRITABLE and len(fields) == 1:
            return fields[0]
        raise ToolError("Nothing was done, because this window was not read yet. Call window_read first.")
    if number:
        if 1 <= int(number[1]) <= len(work.listed):
            return work.listed[int(number[1]) - 1]
        raise ToolError(f"There is no {number[1]} in the last list. Call window_read again.", absent=True)
    try:
        return find_control(work.listed, said, roles)
    except HandsError as error:
        raise ToolError(f"{error} Give a number of the list.", absent=True) from error


# -- writing ---------------------------------------------------------------------------------------


class WriteParams(Params):
    field: Named
    # A small model that is asked for three ideas writes one of them into one text, and says that all three are there. Into
    # a list it writes all three.
    lines: Annotated[list[str], BeforeValidator(lambda said: said.splitlines() if isinstance(said, str) else said)]

    @property
    def text(self) -> str:
        return "\n".join(self.lines).replace("\r\n", "\n")


class WindowWrite(_Change[WriteParams]):
    name = "window.write"
    summary = (
        "Write text into a field or a page of the window you have read. `field` is its number in the list. `lines` is all "
        "that belongs there, line by line: every item of a list, every line of a letter. In a field it takes the place of what is "
        "there, on a page it is added at the end. A choice takes the name of one of its entries."
    )
    params = WriteParams

    def risk_of(self, params: WriteParams) -> Risk:
        """In a terminal what is written is run, and in a window of security it changes what protects the computer."""
        task = TASK.get()
        weighs = task is not None and task.work is not None and limits.weighs(task.work.now or task.work.home)
        return Risk.DESTRUCTIVE if weighs else self.risk

    def _field(self, params: WriteParams, box: Toolbox) -> Control:
        work = at_work(box)
        fields = {number: one for number, one in enumerate(work.listed, start=1) if one.role in WRITABLE}
        page = next(iter(fields.values()), None) if len(fields) == 1 else None
        if page and page.long and re.match(r"\[?#?\d{1,3}\b", params.field.strip()):
            # Asked for five lines, the model may count the lines where the number of the field belongs.
            return page
        control = _numbered(params.field, work, WRITABLE)
        if control.role not in WRITABLE:
            here = f"The fields are {', '.join(map(str, fields))}." if fields else "There is none in this window."
            raise ToolError(f"Nothing was written, because {params.field} is no field to write in. {here}", absent=True)
        return control

    @staticmethod
    def _text(params: WriteParams, control: Control, box: Toolbox) -> str:
        """What is typed. The field for a file takes a place on this computer: “Desktop/list.txt” is one, with its folder."""
        work = at_work(box)
        if not params.text.strip():
            raise ToolError(f"Nothing was written, because there is nothing to write. {work.next}", absent=True)
        if control.key in view.FILE_FIELD:
            return str(files.place(params.text, asked(), box))
        if not control.long:
            return " ".join(params.text.split())  # Enter in a line of a form would press its button
        if reason := _why_not(params.text, control, work):
            raise ToolError(f"Nothing was written, because {reason}. {work.next}", absent=True)
        return texts.without_the_order(params.text, asked())

    def title(self, params: WriteParams, box: Toolbox, language: Language) -> str:
        work, control = at_work(box), self._field(params, box)
        try:
            text = self._text(params, control, box)
        except Forbidden:
            text = params.text  # it is refused, and shown with what was asked for
        app, text = called(work.home, box), brief(" ".join(text.split()), 60)
        if _wants_a_new_page(work, control):
            return say("window.write_new", language, text=text, app=app)
        where = brief(control.label, 60) or say("window.field", language)
        return say(self.name, language, text=text, field=where, app=app)

    def scope(self, params: WriteParams, box: Toolbox) -> Scope:
        work, control = at_work(box), self._field(params, box)
        forbidden = self._never(work, box) or limits.of_field(control)
        try:
            self._text(params, control, box)
        except Forbidden as error:
            forbidden = forbidden or str(error)
        return self._scope(work, control.label, forbidden, box)

    async def run(self, params: WriteParams, box: Toolbox) -> Outcome:
        work, control = at_work(box), self._field(params, box)
        text = self._text(params, control, box)
        if holds_secret(text):
            raise ToolError("This looks like a password or a key. The user types it.")
        work.count()
        if _wants_a_new_page(work, control):
            control = await self._on_a_new_page(work, control, box)
        mark(box, control)

        def write(window: Window, seen: list[Control]) -> None:
            fresh = _again(control, seen)
            if reason := limits.of_page(seen, limits.full(box)) or limits.of_field(fresh):
                raise HandsError(reason)
            if fresh.long:
                box.hands.fill(window.id, texts.what_is_new(text, fresh.value), fresh, after=True)
            else:
                box.hands.fill(window.id, text, fresh)

        await work.act(box, write)
        work.written.add((control.role, control.name))
        work.file = Path(text) if control.key in view.FILE_FIELD else work.file
        if control.long and texts.only_named(text, asked()):
            work.next = ahead.after_a_name(text, work.listed, asked())
        else:
            work.next = ahead.after_writing(work.listed, box.places.home, asked(), files.folder_in(asked()), work.file)
        return Outcome(
            summary=f"Wrote into “{brief(control.label, 60)}”",
            data={"window": work.home.title, "field": control.name},
            told=f"Written into “{control.label}”.\n{self._told(work, box)}",
        )

    @staticmethod
    async def _on_a_new_page(work: Work, control: Control, box: Toolbox) -> Control:
        """Notepad opens with what was left in it the last time, and something new is not mixed with that."""
        await work.act(box, lambda window, _: box.hands.keys(window.id, "ctrl+n"))
        if _question(work):
            raise ToolError(
                "Nothing was written. The page holds something that is not saved, and the program asks what to do with it. "
                "The user has to answer that."
            )
        page = next((one for one in work.listed if one.long), None)
        if page and not page.value.strip():
            return page
        # Asked for once more, it goes after what is there.
        work.written.add((control.role, control.name))
        raise ToolError(
            "Nothing was written: the page holds a text already, and this program gives no empty one. If it belongs after "
            "that text, make the same call again.",
            absent=True,
        )

    async def verify(self, params: WriteParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        """The field itself says whether the text is in it. One that says nothing has proved nothing."""
        work = at_work(box)
        text = texts.without_the_order(params.text, asked())
        wanted = texts.squeezed(str(work.file) if work.file and view.for_a_file(work.seen) else text)
        fields = (one for one in work.seen if one.role in WRITABLE and one.name == outcome.data["field"])
        if any(wanted in texts.squeezed(one.value) for one in fields):
            return [Evidence(ok=True, label="The text is in the field")]
        raise ToolError("The field does not show the text. Read the window again to see what it holds.")


def _why_not(text: str, control: Control, work: Work) -> str:
    """What is wrong with this text for a page. Next to two tabs, the model wrote their names and “Line 3, Column 1” into a
    note, another time the whole list of the window, and told the user each time that the line was there."""
    if not texts.what_is_new(text, control.value).strip() and not _wants_a_new_page(work, control):
        return "it stands there already"
    if view.lists(text) or texts.says_of_itself(text, (one.name for one in work.seen if one.role not in WRITABLE)):
        return "the window says that about itself"
    exact = texts.squeezed(fold(texts.word_for_word(asked())))
    return "" if exact in texts.squeezed(fold(f"{text}\n{control.value}")) else "it is not what the user said"


def _wants_a_new_page(work: Work, control: Control) -> bool:
    """Whether something new is written, and the page holds what this task did not write."""
    task = TASK.get()
    return bool(
        control.long
        and control.value.strip()
        and (control.role, control.name) not in work.written
        and task
        and task.beside.program
        and not ahead.goes_on(task.beside.asked)
    )


# -- pressing --------------------------------------------------------------------------------------


class PressParams(Params):
    what: Named


class WindowPress(_Change[PressParams]):
    name = "window.press"
    summary = (
        "Press something in the window you have read: a button, a menu, an entry, or a box to turn it on or off. `what` is "
        "its number in the list, or a key: enter, esc, tab, pagedown and pageup to see more of a long page, ctrl+z to undo, "
        "ctrl+n for an empty page, ctrl+f to search in it, or another key or combination that the program knows."
    )
    params = PressParams

    def _meant(self, params: PressParams, work: Work) -> Control | str:
        said = _SAID.sub(lambda found: _ALSO_SAID[found[0]], params.what.strip().casefold())
        shortcut = re.sub(r"\s*[+-]\s*", "+", said)
        if shortcut in SHORTCUTS or (work.free and ANY_KEYS.fullmatch(shortcut)):
            return shortcut
        control = _numbered(params.what, work, CLICKABLE)
        if control.choices:
            number = work.listed.index(control) + 1
            raise ToolError(
                f"That is a list to choose from. Your next call: window_write(field: {number}, lines: [the entry that is wanted])",
                absent=True,
            )
        return control

    def title(self, params: PressParams, box: Toolbox, language: Language) -> str:
        work = at_work(box)
        meant, app = self._meant(params, work), called(work.home, box)
        if isinstance(meant, str):
            return say("desktop.press", language, keys=meant.replace("+", " + ").title(), app=app)
        return say(self.name, language, name=brief(meant.label, 60), app=app)

    def risk_of(self, params: PressParams) -> Risk:
        task = TASK.get()
        if task is None or task.work is None:
            return self.risk
        try:
            meant = self._meant(params, task.work)
        except ToolError:
            return self.risk
        if isinstance(meant, str):
            loses = meant in _CONFIRMS and _LOSES.search(fold(_question(task.work)))
            # Where people write to each other, these send what was written. A message cannot be taken back.
            window = task.work.now or task.work.home
            # They also press the button that pays or signs in, and run the line in a terminal.
            sends = meant in _CONFIRMS and (
                limits.talks(window) or limits.weighs(window) or limits.asks(task.work.seen)
            )
            ends = meant in ENDS_SOMETHING
            return Risk.DESTRUCTIVE if loses or sends or ends else Risk.LOW if meant in _HARMLESS else self.risk
        if FINAL.search(fold(meant.label)) or _LOSES.search(fold(meant.label)) or limits.final(meant.label):
            return Risk.DESTRUCTIVE
        opens = meant.state in {"closed", "open"} or meant.role == "tab"
        if limits.weighs(task.work.now or task.work.home) and not opens:
            return Risk.DESTRUCTIVE
        if _LOSES.search(fold(_question(task.work))) and not _IS_A_NO.search(fold(meant.label)):
            return Risk.DESTRUCTIVE
        # A menu that opens and a page of an option window only show more of it.
        return Risk.LOW if meant.state in {"closed", "open"} or meant.role == "tab" else self.risk

    def scope(self, params: PressParams, box: Toolbox) -> Scope:
        work = at_work(box)
        meant = self._meant(params, work)
        if isinstance(meant, Control):
            return self._scope(
                work, meant.label, self._never(work, box) or limits.of_control(meant.label, limits.full(box)), box
            )
        forbidden = None if meant == "esc" else self._never(work, box)
        if meant in _CONFIRMS and not forbidden:
            # It is not known which button these press, so they press none where one is out of the question.
            buttons = [one.label for one in work.seen if one.role in {"button", "splitbutton", "link"}]
            forbidden = None if limits.full(box) else next(filter(None, map(limits.final, buttons)), None)
        return self._scope(work, meant, forbidden, box)

    async def run(self, params: PressParams, box: Toolbox) -> Outcome:
        work = at_work(box)
        meant = self._meant(params, work)
        name = meant if isinstance(meant, str) else meant.label
        work.count()
        if isinstance(meant, Control):
            mark(box, meant)

        def press(window: Window, seen: list[Control]) -> None:
            if meant != "esc" and (reason := limits.of_page(seen, limits.full(box))):
                raise HandsError(reason)
            if isinstance(meant, str):
                box.hands.keys(window.id, meant)
            else:
                box.hands.press(window.id, _again(meant, seen))

        file = work.file if view.for_a_file(work.seen) else None
        held = " ".join(one.value for one in work.listed if one.role in WRITABLE)
        answers, lines = _question(work), _lines(work)
        began = time.time()
        news = await work.act(box, press)
        if isinstance(meant, Control):
            now = next((one for one in work.seen if (one.key, one.name) == (meant.key, meant.name)), None)
            if now and now.state and now.state != meant.state:
                news = f"“{brief(name, 60)}” is {now.state} now"
        if file and not view.for_a_file(work.seen):
            work.file = None
            if saved := await asyncio.to_thread(files.comes, file, began, ANSWERS * box.hands.pace):
                news = f"{news}, and {saved} is there"
        work.pressed.add(name)
        if said := _question(work):
            work.refused = ahead.refuses(said)
        elif not answers:
            # Many programs write it into the window itself, beside the field.
            new, keeps = _lines(work) - lines, isinstance(meant, Control) and ahead.keeps(meant)
            work.refused = keeps and len(new) <= _FEW and ahead.refuses(". ".join(new))
        if work.refused:
            work.next = ahead.after_a_refusal(work.listed, asked(), held)
        elif said and len(work.listed) > 1:
            work.next = ahead.after_a_question(asked())
        else:
            work.next = ahead.after_a_press(
                work.listed, box.places.home, asked(), frozenset(work.pressed), asked_about()
            )
        if news == NOTHING_NEW:
            work.next = f"{work.next} {ahead.PRESSED}"
        return Outcome(
            summary=f"Pressed “{brief(name, 60)}”",
            data={"window": work.home.title, "pressed": name, "news": news},
            told=f"Pressed “{name}”.\n{self._told(work, box)}",
        )

    async def verify(self, params: PressParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        """What was new in the window when it was read again."""
        return [Evidence(ok=True, label=outcome.data["news"])]


# -- saving ----------------------------------------------------------------------------------------


_NOT_SHOWN = "Nothing in the window shows whether it was saved"


class SaveParams(Params):
    file: str = ""


class WindowSave(_Change[SaveParams]):
    name = "window.save"
    summary = (
        "Save what is written in the window you have read. `file` is the folder and the name for it, like "
        "Desktop/list.txt. Leave it out for something that has its name already."
    )
    params = SaveParams

    @staticmethod
    def _named(params: SaveParams, work: Work, box: Toolbox) -> str:
        """What the model calls the file. In “Notepad/monday” it takes the program for a folder."""
        said = params.file.strip().strip("\"'“”")
        folder, _, name = said.replace("\\", "/").partition("/")
        is_the_program = fold(folder) == fold(called(work.home, box)) and not (box.places.home / folder).is_dir()
        return name if is_the_program and name else said

    def _file(self, params: SaveParams, box: Toolbox) -> Path | None:
        """Where it goes. Nothing is written over, so a name that is taken is refused, unless it is that of what is open."""
        work = at_work(box)
        pages = [number for number, one in enumerate(work.listed, start=1) if one.long]
        if pages and not any(work.listed[number - 1].value.strip() for number in pages):
            # A small model saved what it only thought it had written.
            raise ToolError(
                "Nothing was saved, because nothing is written there yet. "
                f"Your next call: window_write(field: {pages[0]}, lines: […])",
                absent=True,
            )
        if not (named := self._named(params, work, box)):
            return None
        file, title = files.place(named, asked(), box), fold(work.home.title)
        if not file.parent.is_dir():
            raise ToolError(f"There is no folder {file.parent.name} there. Choose another folder, like Desktop.")
        if files.there(file) and fold(file.stem) not in title:
            free = files.free(file)
            shown = free.relative_to(box.places.home) if box.places.home in free.parents else free
            raise ToolError(
                f"There is a {file.name} already, and nothing is written over. "
                f'Your next call: window_save(file: "{shown.as_posix()}")',
                absent=True,
            )
        return file

    def _is_its_name(self, params: SaveParams, work: Work, box: Toolbox) -> bool:
        """Whether a small model gave the name that is in the title already: “monday”, or “monday - Notepad”."""
        named = self._named(params, work, box)
        return not re.search(r"[\\/]", named) and fold(Path(named).stem) in fold(work.home.title)

    def title(self, params: SaveParams, box: Toolbox, language: Language) -> str:
        app = called(at_work(box).home, box)
        try:
            file = self._file(params, box)
        except Forbidden:
            file = Path(params.file)
        if file is None:
            return say(self.name, language, app=app)
        return say("window.save_as", language, app=app, name=file.name, folder=file.parent.name)

    def scope(self, params: SaveParams, box: Toolbox) -> Scope:
        work = at_work(box)
        try:
            file, forbidden = self._file(params, box), self._never(work, box)
        except Forbidden as error:
            return self._scope(work, params.file, str(error), box)
        outside = file is not None and not box.places.own(file)
        return self._scope(work, str(file or "ctrl+s"), forbidden, box).model_copy(update={"outside": outside})

    async def run(self, params: SaveParams, box: Toolbox) -> Outcome:
        work, file = at_work(box), self._file(params, box)
        work.count()
        began, before, saved = time.time(), work.now, None
        news = _NOT_SHOWN
        if not view.for_a_file(work.seen):
            patience = FIRST_DIALOG if file and not self._is_its_name(params, work, box) else ANSWERS
            await work.act(box, lambda window, _: box.hands.keys(window.id, "ctrl+s"), patience)
        if view.saves(work.seen):
            if file is None:
                raise ToolError(
                    'It is not saved: it has no name yet. Your next call: window_save(file: "Desktop/" and a name for it)'
                )
            saved = await self._under(file, work, box, began)
            news = f"{saved} is there, {saved.stat().st_size} bytes"
        elif _question(work):
            raise ToolError("It is not saved yet: the program asks something. Call window_read to see what.")
        else:
            if before and work.now and before.title.startswith("*") and not work.now.title.startswith("*"):
                news = "The window shows it as saved, under the name that it has"
            if file and not self._is_its_name(params, work, box):
                saved = await asyncio.to_thread(files.comes, file, began, ANSWERS * box.hands.pace)
                if saved is None:
                    raise ToolError(f"There is no {file.name}. {news}.")
                news = f"{saved} is there, {saved.stat().st_size} bytes"
        work.next = ahead.after_saving(asked())
        if news == _NOT_SHOWN:
            work.next = f"{work.next} {ahead.SAVED}"
        return Outcome(
            summary=f"Saved {saved.name}" if saved else "Pressed Ctrl + S",
            data={"window": work.home.title, "news": news, **({"path": str(saved)} if saved else {})},
            told=f"{f'Saved as {saved}' if saved else news}.\n{self._told(work, box)}",
        )

    @staticmethod
    async def _under(file: Path, work: Work, box: Toolbox, began: float) -> Path:
        """Answer the dialog that asks for a name: the whole path, then its button, then a look at the disk."""

        def fill(window: Window, seen: list[Control]) -> None:
            box.hands.fill(window.id, str(file), _by_key(view.FILE_FIELD, seen))

        def go_on(window: Window, seen: list[Control]) -> None:
            box.hands.press(window.id, _by_key({view.GO_ON}, seen))

        await work.act(box, fill)
        names = [texts.squeezed(one.value) for one in work.seen if one.key in view.FILE_FIELD]
        if texts.squeezed(str(file)) not in names:
            raise ToolError("It is not saved: the program did not take the name. Call window_read to see its window.")
        await work.act(box, go_on)
        if saved := await asyncio.to_thread(files.comes, file, began, ANSWERS * box.hands.pace):
            return saved
        raise ToolError("It is not saved: the program asks something. Call window_read to see what.")

    async def verify(self, params: SaveParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        return [Evidence(ok=True, label=outcome.data["news"])]


TOOLS: tuple[Tool[Any], ...] = (WindowRead(), WindowWrite(), WindowPress(), WindowSave())
