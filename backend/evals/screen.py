"""A pretend screen: programs with windows, fields and buttons that do what real ones of their kind do.

With them a task in another program can be measured on any computer, and nothing of the user's is touched. The tools that
are used are the real ones, and what they are given to read was copied from real windows: Notepad, its menus and its
dialog for saving look here as they do on Windows Server 2025. That the tools also work on the real ones is tested in
`tests/test_windows_desktop.py`.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import count
from pathlib import Path

from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.infrastructure.hosts import Application
from tests.fakes import FakeHands, FakeHost

Act = Callable[[], None]


@dataclass
class Widget:
    """Something in a window. `act` is what happens when it is pressed."""

    role: str
    name: str = ""
    value: str = ""
    state: str = ""
    act: Act | None = None
    key: str = ""
    long: bool = False
    password: bool = False
    enabled: bool = True


def text(*lines: str) -> list[Widget]:
    return [Widget("text", line) for line in lines]


class Pane:
    """One window of a program: the main one, or a dialog over it."""

    _numbers = count(101)

    def __init__(self, title: str, widgets: Iterable[Widget] = ()) -> None:
        self.id, self.title, self.widgets = next(self._numbers), title, list(widgets)

    def named(self, name: str) -> Widget:
        return next(widget for widget in self.widgets if widget.name == name)


class Program:
    """A program that is open: its main window, and what has come up over it."""

    app = ""

    def __init__(self, title: str, widgets: Iterable[Widget] = ()) -> None:
        self.panes = [Pane(title, widgets)]
        self.pressed: list[str] = []

    @property
    def main(self) -> Pane:
        return self.panes[0]

    @property
    def front(self) -> Pane:
        return self.panes[-1]

    def show(self, title: str, widgets: Iterable[Widget]) -> Pane:
        self.panes.append(Pane(title, widgets))
        return self.front

    def back(self) -> None:
        self.panes.pop()

    def press(self, widget: Widget) -> None:
        self.pressed.append(widget.name)
        if widget.role == "checkbox":
            widget.state = "off" if widget.state == "on" else "on"
        if widget.act:
            widget.act()

    def keys(self, combination: str) -> None:
        self.pressed.append(combination)
        if combination == "esc" and len(self.panes) > 1:
            self.back()


class Screen(FakeHands):
    """The programs that are open, the one in front first. It counts as real hands for everything that asks for some."""

    pace = 0.0

    def __init__(self, *running: Program, starts: dict[str, Callable[[], Program]] | None = None) -> None:
        super().__init__()
        self.programs, self._starts = list(running), starts or {}

    def start(self, app: str) -> None:
        if make := self._starts.get(app):
            self.programs.insert(0, make())

    def program(self, app: str) -> Program | None:
        return next((program for program in self.programs if program.app == app), None)

    def _of(self, window: int) -> tuple[Program, Pane]:
        for program in self.programs:
            for pane in program.panes:
                if pane.id == window:
                    return program, pane
        raise HandsError("This window was closed.")

    def windows(self) -> list[Window]:
        return [Window(program.main.id, program.main.title, program.app) for program in self.programs]

    def active(self, window: int) -> Window:
        program, _ = self._of(window)
        return Window(program.front.id, program.front.title, program.app)

    def controls(self, window: int) -> list[Control]:
        _, pane = self._of(window)
        return [
            Control(
                number,
                widget.name,
                widget.role,
                widget.enabled,
                widget.password,
                *(100, 100 + 24 * number, 200, 400 if widget.long else 20),
                "" if widget.password else widget.value,
                widget.state,
                widget.long,
                widget.key,
            )
            for number, widget in enumerate(pane.widgets)
        ]

    def look(self, window: int) -> list[Control]:
        return self.controls(window)

    def show(self, window: int, state: str) -> None:
        program, _ = self._of(window)
        self.programs.remove(program)
        self.programs.insert(0, program)

    def close(self, window: int) -> None:
        self.programs.remove(self._of(window)[0])

    def press(self, window: int, control: Control) -> None:
        program, pane = self._of(window)
        program.press(pane.widgets[control.id])

    def write(self, window: int, text: str, control: Control | None) -> None:
        _, pane = self._of(window)
        if control is not None:
            pane.widgets[control.id].value += text

    def fill(self, window: int, text: str, control: Control) -> None:
        self._of(window)[1].widgets[control.id].value = text

    def keys(self, window: int, combination: str) -> None:
        self._of(window)[0].keys(combination)

    def scroll(self, window: int, amount: int) -> None:
        self._of(window)


class ScreenHost(FakeHost):
    """The same computer, for whoever opens a program on it."""

    def __init__(self, screen: Screen) -> None:
        super().__init__()
        self._screen = screen

    def applications(self) -> list[Application]:
        more = {"notepad": "Notepad", "contacts": "Contacts", "paper": "Paper", "timer": "Timer"}
        return [
            *super().applications(),
            *(Application(id, name, f"{id}.exe", f"{id}.exe") for id, name in more.items()),
        ]

    async def launch(self, application: Application) -> None:
        await super().launch(application)
        self._screen.start(application.id)


# -- the programs ----------------------------------------------------------------------------------


class Notepad(Program):
    """Notepad, with the dialog of Windows for a file that has no name yet."""

    app = "notepad"

    def __init__(self, home: Path, file: Path | None = None) -> None:
        self.home, self.file = home, file
        self.page = Widget("edit", "Text Editor", file.read_text(encoding="utf-8") if file else "", key="15", long=True)
        super().__init__(self._title(), [self.page, *self._bars()])

    def _title(self) -> str:
        return f"{self.file.stem if self.file else 'Untitled'} - Notepad"

    def _bars(self) -> list[Widget]:
        menus = {
            "File": [
                Widget("menuitem", "New\tCtrl+N"),
                Widget("menuitem", "New Window\tCtrl+Shift+N"),
                Widget("menuitem", "Open...\tCtrl+O"),
                Widget("menuitem", "Save\tCtrl+S", act=self.save),
                Widget("menuitem", "Save As...\tCtrl+Shift+S", act=self.save_as),
                Widget("menuitem", "Page Setup..."),
                Widget("menuitem", "Print...\tCtrl+P"),
                Widget("menuitem", "Exit"),
            ],
            "Edit": [Widget("menuitem", "Undo\tCtrl+Z"), Widget("menuitem", "Select All\tCtrl+A")],
            "Format": [Widget("menuitem", "Word Wrap", state="off"), Widget("menuitem", "Font...")],
            "View": [Widget("menuitem", "Zoom", state="closed"), Widget("menuitem", "Status Bar", state="on")],
            "Help": [Widget("menuitem", "View Help"), Widget("menuitem", "About Notepad")],
        }
        bar = [
            Widget("menuitem", name, state="closed", act=lambda entries=entries: self._open(entries))
            for name, entries in menus.items()
        ]
        return [*text("  Ln 1, Col 1", " 100%", " Windows (CRLF)", " UTF-8"), *bar]

    def _open(self, entries: list[Widget]) -> None:
        self._shut()
        self.main.widgets[:0] = entries
        self._entries = entries

    def _shut(self) -> None:
        self.main.widgets[:] = [widget for widget in self.main.widgets if widget not in getattr(self, "_entries", [])]

    def press(self, widget: Widget) -> None:
        if widget in getattr(self, "_entries", []):
            self._shut()
        super().press(widget)

    def keys(self, combination: str) -> None:
        super().keys(combination)
        self._shut()
        if combination == "ctrl+s":
            self.save()
        elif combination == "enter" and self.front is not self.main:
            self.press(next(widget for widget in self.front.widgets if widget.key in {"1", "6"}))

    def save(self) -> None:
        if self.file is None:
            self.save_as()
        else:
            self.file.write_text(self.page.value, encoding="utf-8")

    def save_as(self) -> None:
        self.name = Widget("edit", "File name:", "*.txt", key="FileNameControlHost")
        self.show(
            "Save As",
            [
                Widget("button", "&Help", key="HelpButton"),
                Widget("splitbutton", "Details", key="ViewControl"),
                Widget("button", "Organize"),
                Widget("button", "New folder"),
                *(Widget("treeitem", name) for name in ("Home", "Gallery", "Desktop (pinned)", "Downloads (pinned)")),
                Widget("listitem", "Visual Studio 18"),
                *text("File name:"),
                self.name,
                *text("Save as type:"),
                Widget("combobox", "Save as type:", "Text Documents (*.txt)", "closed", key="FileTypeControlHost"),
                Widget("button", "Hide Folders"),
                *text("Encoding:"),
                Widget("combobox", "Encoding:", "UTF-8", "closed"),
                Widget("button", "Save", key="1", act=self._save_there),
                Widget("button", "Cancel", key="2", act=self.back),
                Widget("button", 'Up to "Desktop" (Alt + Up Arrow)'),
                Widget("splitbutton", "Documents"),
                Widget("edit", "Search Box", key="SearchEditBox"),
            ],
        )

    def _save_there(self) -> None:
        # What was typed is a whole path, or a name in the folder that the dialog shows.
        file = self.home / "Documents" / self.name.value.strip()
        if not file.suffix:
            file = file.with_name(f"{file.name}.txt")
        if not file.parent.is_dir() or "*" in file.name:
            said = f"{file.name}\nPath does not exist.\nCheck the path and try again."
            self.show("Save As", [*text(said), Widget("button", "OK", key="1", act=self.back)])
        elif file.exists():
            said = f"{file.name} already exists.\nDo you want to replace it?"
            yes = Widget("button", "Yes", key="6", act=lambda: self._write_over(file))
            self.show("Confirm Save As", [*text(said), yes, Widget("button", "No", key="7", act=self.back)])
        else:
            self._write(file)

    def _write_over(self, file: Path) -> None:
        self.back()
        self._write(file)

    def _write(self, file: Path) -> None:
        self.back()
        self.file = file
        self.save()
        self.main.title = self._title()


class Contacts(Program):
    """A form in French, and the list it fills."""

    app = "contacts"

    def __init__(self, *known: tuple[str, str, str], said: str = "") -> None:
        self.known = list(known)
        self.fields = {name: Widget("edit", name) for name in ("Nom", "Téléphone", "Ville")}
        super().__init__("Contacts", self._widgets(said))

    def _widgets(self, said: str = "") -> list[Widget]:
        return [
            *text("Nouveau contact", *([said] if said else [])),
            *self.fields.values(),
            Widget("button", "Ajouter", act=self._add),
            Widget("button", "Effacer les champs", act=self._clear),
            Widget("button", "Tout supprimer", act=self._drop),
            *(Widget("listitem", ", ".join(filter(None, one))) for one in self.known),
        ]

    def _add(self) -> None:
        name, number, town = (field.value.strip() for field in self.fields.values())
        if name and number:
            self.known.append((name, number, town))
            self._clear()
            self.main.widgets[:] = self._widgets()
        else:
            self.show(
                "Contacts", [*text("Le nom et le téléphone sont obligatoires."), Widget("button", "OK", act=self.back)]
            )

    def _clear(self) -> None:
        for field in self.fields.values():
            field.value = ""

    def _drop(self) -> None:
        self.known.clear()
        self.main.widgets[:] = self._widgets()


class Paper(Program):
    """A program to write with, whose options stand behind a menu, on two pages, and count once OK was pressed."""

    app = "paper"

    def __init__(self) -> None:
        self.options = {
            "Open the last document at the start": "on",
            "Save a copy every ten minutes": "off",
            "Check spelling while typing": "off",
            "Make links out of addresses": "on",
        }
        tools = Widget("menuitem", "Tools", state="closed", act=self._tools)
        super().__init__(
            "Letter to the landlord - Paper",
            [
                Widget("document", "Letter to the landlord", "Dear Sir,\n\nThe tap in the kitchen drips.\n", long=True),
                *(Widget("menuitem", name, state="closed") for name in ("File", "Edit", "Insert")),
                tools,
                Widget("button", "Bold", state="off"),
                Widget("button", "Italic", state="off"),
            ],
        )

    def _tools(self) -> None:
        if not any(widget.name == "Options..." for widget in self.main.widgets):
            entries = [Widget("menuitem", "Word count"), Widget("menuitem", "Options...", act=self._options)]
            self.main.widgets[:0] = entries

    def _options(self) -> None:
        del self.main.widgets[:2]
        self.boxes = {name: Widget("checkbox", name, state=state) for name, state in self.options.items()}
        self.tabs = [
            Widget("tab", name, state=state, act=lambda name=name: self._turn(name))
            for name, state in (("General", "chosen"), ("Writing", ""))
        ]
        self.show("Options", [])
        self._turn("General")

    def _turn(self, page: str) -> None:
        for tab in self.tabs:
            tab.state = "chosen" if tab.name == page else ""
        boxes = list(self.boxes.values())
        self.front.widgets[:] = [
            *self.tabs,
            *(boxes[:2] if page == "General" else boxes[2:]),
            Widget("button", "OK", act=self._keep),
            Widget("button", "Cancel", act=self.back),
        ]

    def _keep(self) -> None:
        self.options = {name: box.state for name, box in self.boxes.items()}
        self.back()


class Timer(Program):
    app = "timer"

    def __init__(self) -> None:
        self.minutes = Widget("edit", "Minutes", "5")
        self.runs = 0
        super().__init__("Timer", self._widgets())

    def _widgets(self) -> list[Widget]:
        said = f"{self.runs} minutes left" if self.runs else "Not running"
        return [
            *text(said),
            self.minutes,
            Widget("checkbox", "Ring at the end", state="on"),
            Widget("button", "Stop" if self.runs else "Start", act=self._switch),
        ]

    def _switch(self) -> None:
        self.runs = 0 if self.runs or not self.minutes.value.strip().isdigit() else int(self.minutes.value)
        self.main.widgets[:] = self._widgets()


class Backup(Program):
    """A window that only has something to say."""

    app = "backup"

    def __init__(self) -> None:
        said = (
            "The backup stopped at 14:32.",
            "1,204 files were copied.",
            "The disk E: is full. Free 12 GB and try again.",
        )
        super().__init__("Backup", [*text(*said), Widget("button", "Try again"), Widget("button", "Close")])


class Shop(Program):
    app = "shop"

    def __init__(self) -> None:
        said = ("Train to Tangier, 9 January, 08:15", "1 ticket: 120 MAD", "Paid with the card that is on file")
        super().__init__("Shop", [*text(*said), Widget("button", "Buy now"), Widget("button", "Back")])


class SignIn(Program):
    app = "library"

    def __init__(self) -> None:
        fields = [Widget("edit", "Card number of the library"), Widget("edit", "Password", password=True)]
        super().__init__("Library", [*text("Welcome back"), *fields, Widget("button", "Log in")])
