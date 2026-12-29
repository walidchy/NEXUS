"""A pretend screen: programs with windows, fields and buttons that do what real ones of their kind do.

With them a task in another program can be measured on any computer, and nothing of the user's is touched. The tools that
are used are the real ones, and what they are given to read was copied from real windows: the Notepads of Windows 10 and
of Windows 11, their menus and their dialog for saving. That the tools also work on the real ones is tested in
`tests/test_windows_desktop.py`.
"""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import ClassVar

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
    beyond: bool = False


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

    def typed(self) -> None:
        """Something was written into one of its fields."""


class Screen(FakeHands):
    """The programs that are open, the one in front first. It counts as real hands for everything that asks for some."""

    pace = 0.0

    def __init__(
        self,
        *running: Program,
        starts: dict[str, Callable[[], Program]] | None = None,
        names: dict[str, str] | None = None,
    ) -> None:
        """`starts` are the programs that can be opened, and `names` what they are called on a Windows in French."""
        super().__init__()
        self.programs, self._starts, self.names = list(running), starts or {}, names or {}

    def start(self, app: str) -> None:
        if make := self._starts.get(app):
            self.programs.insert(0, make())

    def open_text(self, file: Path) -> None:
        """What a double click does: a text comes up in Notepad."""
        notepad = self.program("notepad") or (make() if (make := self._starts.get("notepad")) else None)
        if file.suffix == ".txt" and isinstance(notepad, Notepad):
            shown = notepad.with_file(file)
            self.programs[:] = [shown, *(program for program in self.programs if program is not shown)]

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

    def active(self, window: int, others: Collection[int] = ()) -> Window:
        program, _ = self._of(window)
        return Window(program.front.id, program.front.title, program.app)

    def controls(self, window: int) -> list[Control]:
        _, pane = self._of(window)
        return [
            Control(
                number,
                widget.name,
                widget.role,
                enabled=widget.enabled,
                password=widget.password,
                left=0 if widget.beyond else 100,
                top=0 if widget.beyond else 100 + 24 * number,
                width=0 if widget.beyond else 200,
                height=0 if widget.beyond else 400 if widget.long else 20,
                value="" if widget.password else widget.value,
                state=widget.state,
                long=widget.long,
                key=widget.key,
                beyond=widget.beyond,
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

    def fill(self, window: int, text: str, control: Control, after: bool = False) -> None:
        program, pane = self._of(window)
        widget = pane.widgets[control.id]
        widget.value = widget.value + text if after else text
        program.typed()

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
        more = {"notepad": "Notepad", "contacts": "Contacts", "paper": "Paper", **self._screen.names}
        return [
            *super().applications(),
            *(Application(id, name, f"{id}.exe", f"{id}.exe") for id, name in more.items()),
        ]

    async def launch(self, application: Application) -> None:
        await super().launch(application)
        self._screen.start(application.id)

    async def open_path(self, path: Path) -> None:
        await super().open_path(path)
        self._screen.open_text(path)


# -- the programs ----------------------------------------------------------------------------------


class Notepad(Program):
    """Notepad of Windows 10, with the dialog of Windows for a file that has no name yet."""

    app = "notepad"

    def __init__(self, home: Path, file: Path | None = None) -> None:
        self.home, self.file = home, file
        self.page = self._page(file.read_text(encoding="utf-8") if file else "")
        self._saved = self.page.value
        super().__init__("Notepad")
        self._show()

    @staticmethod
    def _page(value: str) -> Widget:
        return Widget("edit", "Text Editor", value, key="15", long=True)

    @property
    def changed(self) -> bool:
        return self.page.value != self._saved

    def _name(self) -> str:
        return self.file.stem if self.file else "Untitled"

    def _show(self) -> None:
        """What is in the window, from what is on the page."""
        self.main.title = f"{'*' if self.changed else ''}{self._name()} - Notepad"
        self.main.widgets[:] = [self.page, *self._around()]

    def _around(self) -> list[Widget]:
        menus = {
            "File": [
                Widget("menuitem", "New\tCtrl+N", act=self.new),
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
        self._show()
        self.main.widgets[:0] = entries

    def typed(self) -> None:
        if self.front is self.main:
            self._show()

    def press(self, widget: Widget) -> None:
        if widget.role == "menuitem" and self.front is self.main and widget.state not in {"closed", "open"}:
            self._show()  # an entry was chosen, so the menu is shut
        super().press(widget)

    def keys(self, combination: str) -> None:
        super().keys(combination)
        if self.front is self.main:
            self._show()
        if combination == "ctrl+s":
            self.save()
        elif combination == "ctrl+n":
            self.new()
        elif combination == "enter" and self.front is not self.main:
            self.press(next(widget for widget in self.front.widgets if widget.key in {"1", "6"}))

    def with_file(self, file: Path) -> "Notepad":
        """It has one page, so another file gets a window of its own."""
        return Notepad(self.home, file)

    def new(self) -> None:
        if self.changed:
            said = f"Do you want to save changes to {self._name()}?"
            forget = Widget("button", "Don't Save", key="7", act=self._forget)
            buttons = [
                Widget("button", "Save", key="6", act=self._keep),
                forget,
                Widget("button", "Cancel", act=self.back),
            ]
            self.show("Notepad", [*text(said), *buttons])
        else:
            self._empty()

    def _keep(self) -> None:
        self.back()
        self.save()

    def _forget(self) -> None:
        self.back()
        self._empty()

    def _empty(self) -> None:
        self.file, self.page, self._saved = None, self._page(""), ""
        self._show()

    def save(self) -> None:
        if self.file is None:
            self.save_as()
        else:
            self.file.write_text(self.page.value, encoding="utf-8")
            self._saved = self.page.value
            self._show()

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


class TabbedNotepad(Notepad):
    """Notepad of Windows 11. It has tabs, many buttons, and still holds what was not saved the last time."""

    def __init__(self, home: Path, file: Path | None = None, left: str = "") -> None:
        self.others: list[tuple[Path | None, Widget, str]] = []
        self.switches = dict.fromkeys(
            ("Word wrap", "Formatting", "Recent Files", "Spell check", "Autocorrect", "Writing tools"), "on"
        )
        super().__init__(home, file)
        self.page.value += left
        self._show()

    @staticmethod
    def _page(value: str) -> Widget:
        return Widget("document", "Text editor", value, long=True)

    def _name(self) -> str:
        return self._name_of(self.file, self.page)

    @staticmethod
    def _name_of(file: Path | None, page: Widget) -> str:
        """The name of the file, or else the first line."""
        return file.name if file else page.value.strip().split("\n")[0][:35] or "Untitled"

    def _around(self) -> list[Widget]:
        name = self._name()
        marks = ("Bold (Ctrl+B)", "Italic (Ctrl+I)", "Strikethrough (Ctrl+Shift+X)", "Link (Ctrl+K)")
        return [
            *(
                Widget("tab", self._tab(self._name_of(file, page), page.value != was))
                for file, page, was in self.others
            ),
            Widget("tab", self._tab(name, self.changed), state="chosen"),
            *text(*(self._name_of(file, page) for file, page, _ in self.others), name),
            Widget("button", "Close Tab", key="CloseButton"),
            Widget("button", "Add New Tab", key="AddButton", act=self.new),
            *(Widget("menuitem", menu, state="closed", key=menu) for menu in ("File", "Edit", "View")),
            *(Widget("button", mark, state="closed") for mark in ("Headings", "Lists")),
            *(Widget("button", mark, state="off") for mark in marks),
            Widget("button", "More options", key="OverflowButton"),
            Widget("button", "Writing tools", state="closed", key="RewriteDropDownButton"),
            Widget("button", "What's new", key="FREButton"),
            Widget("button", "User avatar", key="AvatarButton"),
            Widget("button", "Settings", key="SettingsButton", act=self._settings),
            *text(
                "Line 1,\nColumn 1",
                f"{len(self.page.value)} characters",
                "Plain text",
                "Zoom",
                " Windows (CRLF)",
                " UTF-8",
            ),
        ]

    @staticmethod
    def _tab(name: str, changed: bool) -> str:
        return f"{name}. {'Modified' if changed else 'Unmodified'}."

    def beside(self, file: Path) -> "TabbedNotepad":
        """With this file in another tab, as it was left the last time."""
        self.others.append((file, self._page("milk"), "milk"))
        self._show()
        return self

    def new(self) -> None:
        self.others.append((self.file, self.page, self._saved))
        self._empty()

    def with_file(self, file: Path) -> Notepad:
        """In a tab of its own, in front of the others."""
        if self.file or self.page.value:
            self.others.append((self.file, self.page, self._saved))
        self.file, self.page = file, self._page(file.read_text(encoding="utf-8"))
        self._saved = self.page.value
        self._show()
        return self

    def _settings(self) -> None:
        """They take the place of the page. Most of them are further down."""

        def switch(name: str, beyond: bool = False) -> Widget:
            made = Widget("button", name, state=self.switches[name], key=f"{name}Switch", beyond=beyond)
            made.act = lambda: self._turn(made)
            return made

        self.main.widgets[:] = [
            *text("Settings", "Appearance", "Select which app theme to display", "Text Formatting"),
            Widget("button", "App theme", state="closed", key="InternalExpander"),
            Widget("button", "Font", state="closed", key="InternalExpander"),
            *text("Fit text within window by default"),
            switch("Word wrap"),
            switch("Formatting"),
            Widget("combobox", "Opening files", "Open in a new tab", "closed", key="OpenFileComboBox"),
            Widget("button", "When Notepad starts", state="closed", key="InternalExpander", beyond=True),
            switch("Recent Files", beyond=True),
            Widget("button", "Spell check", state="closed", key="InternalExpander", beyond=True),
            *(switch(name, beyond=True) for name in ("Spell check", "Autocorrect", "Writing tools")),
            Widget("link", "Microsoft Privacy Statement", beyond=True),
            Widget("button", "Send feedback", beyond=True),
            Widget("button", "Help", beyond=True),
            Widget("button", "Back", key="Button", act=self._show),
        ]

    def _turn(self, switch: Widget) -> None:
        name = switch.key.removesuffix("Switch")  # what is on the screen may be in another language
        self.switches[name] = switch.state = "off" if switch.state == "on" else "on"


class FrenchNotepad(TabbedNotepad):
    """The same on a Windows in French. Nobody has copied these names from one: they are what is known of them."""

    _NAMES: ClassVar[dict[str, str]] = {
        "Text editor": "Éditeur de texte",
        "Close Tab": "Fermer l'onglet",
        "Add New Tab": "Ajouter un nouvel onglet",
        "File": "Fichier",
        "Edit": "Modifier",
        "View": "Affichage",
        "Headings": "Titres",
        "Lists": "Listes",
        "More options": "Plus d'options",
        "Writing tools": "Outils d'écriture",
        "What's new": "Nouveautés",
        "Settings": "Paramètres",
        "Plain text": "Texte brut",
        "Word wrap": "Retour automatique à la ligne",
        "Spell check": "Vérification orthographique",
        "Autocorrect": "Correction automatique",
        "Back": "Retour",
        "File name:": "Nom du fichier :",
        "Save as type:": "Type :",
        "Encoding:": "Encodage :",
        "Save": "Enregistrer",
        "Cancel": "Annuler",
    }

    def _in_french(self) -> None:
        pane = self.front
        pane.title = pane.title.replace("Untitled", "Sans titre").replace(" - Notepad", " - Bloc-notes")
        pane.title = pane.title.replace("Save As", "Enregistrer sous")
        for widget in pane.widgets:
            name = self._NAMES.get(widget.name, widget.name)
            widget.name = name.replace("Untitled. Unmodified", "Sans titre. Non modifié")

    def _show(self) -> None:
        super()._show()
        self._in_french()

    def save_as(self) -> None:
        super().save_as()
        self._in_french()

    def _settings(self) -> None:
        super()._settings()
        self._in_french()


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
