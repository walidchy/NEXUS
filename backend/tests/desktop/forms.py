"""The windows that the tests on a Mac work in, made with AppKit like those of any program there. `forms.cs` has the same
ones for Windows.

    python forms.py <folder> registration | preferences | sign in | binder
"""

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import AppKit
import objc
from Foundation import NSMakeRect, NSObject

folder, which = Path(sys.argv[1]), sys.argv[2]
kept: list[Any] = []  # AppKit does not hold on to what only listens


class Listener(NSObject):  # type: ignore[misc]
    """Does something when a button is pressed, or when a text has changed."""

    def initFor_(self, work: Callable[[], None]) -> "Listener":
        self = objc.super(Listener, self).init()
        self.work = work
        kept.append(self)
        return self

    def pressed_(self, _: Any) -> None:
        self.work()

    def controlTextDidChange_(self, _: Any) -> None:
        self.work()

    def textDidChange_(self, _: Any) -> None:
        self.work()


class Form:
    """One window. Places are counted from its upper left corner, as in the program for Windows."""

    def __init__(self, title: str, width: int, height: int, at: tuple[int, int] | None = None) -> None:
        style = (
            AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable | AppKit.NSWindowStyleMaskMiniaturizable
        )
        self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, width, height), style, AppKit.NSBackingStoreBuffered, False
        )
        self.window.setTitle_(title)
        self.window.setReleasedWhenClosed_(False)
        self.window.center()
        if at is not None:
            self.window.setFrameTopLeftPoint_(at)
        self.view, self.height = self.window.contentView(), height
        kept.append(self)

    def put(self, view: Any, name: str, left: int, top: int, width: int, height: int) -> Any:
        view.setFrame_(NSMakeRect(left, self.height - top - height, width, height))
        if name:
            view.setAccessibilityLabel_(name)
        self.view.addSubview_(view)
        return view

    def field(self, name: str, top: int, changed: Callable[[], None] | None = None, secret: bool = False) -> Any:
        made = (AppKit.NSSecureTextField if secret else AppKit.NSTextField).alloc().init()
        if changed:
            made.setDelegate_(Listener.alloc().initFor_(changed))
        return self.put(made, name, 24, top, 300, 24)

    def page(self, name: str, top: int, text: str, changed: Callable[[], None] | None = None) -> Any:
        around, made = AppKit.NSScrollView.alloc().init(), AppKit.NSTextView.alloc().init()
        self.put(around, "", 20, top, 380, 110)
        made.setFrame_(NSMakeRect(0, 0, 380, 110))
        made.setRichText_(False)
        made.setString_(text)
        made.setAccessibilityLabel_(name)
        if changed:
            made.setDelegate_(Listener.alloc().initFor_(changed))
        around.setDocumentView_(made)
        return made

    def button(self, title: str, left: int, top: int, work: Callable[[], None]) -> Any:
        made = AppKit.NSButton.buttonWithTitle_target_action_(title, Listener.alloc().initFor_(work), "pressed:")
        return self.put(made, "", left, top, 100, 30)

    def shown(self) -> "Form":
        self.window.makeKeyAndOrderFront_(None)
        return self


class Page(Form):
    """What lies on one page of several."""

    def __init__(self, view: Any, height: int) -> None:
        self.view, self.height = view, height
        kept.append(self)


def write(name: str, text: str) -> None:
    (folder / name).write_text(text, encoding="utf-8")


def registration() -> None:
    form = Form("Registration", 420, 220)
    name = form.field("Full name", 24)
    form.button("Keep", 24, 70, lambda: write("kept.txt", name.stringValue()))
    form.button("Send", 140, 70, lambda: write("sent.txt", name.stringValue()))
    form.shown()


def preferences() -> None:
    form = Form("Paper", 520, 420)
    pages = form.put(AppKit.NSTabView.alloc().init(), "", 10, 10, 500, 340)
    inside = {}
    for title in ("General", "Writing"):
        page = AppKit.NSTabViewItem.alloc().initWithIdentifier_(title)
        page.setLabel_(title)
        pages.addTabViewItem_(page)
        inside[title] = Page(page.view(), 290)
    box, listener = AppKit.NSButton.checkboxWithTitle_target_action_, Listener.alloc().initFor_(lambda: None)
    opens = box("Open the last document at the start", listener, "pressed:")
    opens.setState_(AppKit.NSControlStateValueOn)
    inside["General"].put(opens, "", 20, 20, 300, 24)
    writing = inside["Writing"]
    spelling = writing.put(box("Check spelling while typing", listener, "pressed:"), "", 20, 20, 300, 24)
    language = writing.put(AppKit.NSPopUpButton.alloc().init(), "Language", 20, 60, 200, 26)
    language.addItemsWithTitles_(["English", "French"])
    notes = writing.page("Notes", 100, "first line")

    def keep() -> None:
        checked = spelling.state() == AppKit.NSControlStateValueOn
        write("options.txt", f"{checked}|{language.titleOfSelectedItem()}|{notes.string()}")
        form.window.close()

    form.button("OK", 400, 370, keep)
    form.shown()


def sign_in() -> None:
    form = Form("Library", 420, 220)
    card = form.field("Card number of the library", 24, lambda: write("typed.txt", card.stringValue()))
    form.field("Password", 60, secret=True)
    form.button("Enter", 24, 100, lambda: None)
    form.shown()


def binder() -> None:
    def one(name: str, at: tuple[int, int]) -> None:
        form = Form(f"{name} - Binder", 420, 200, at)
        page = form.page("Page", 10, "", lambda: write(f"{name}.txt", page.string()))
        form.button("Details", 10, 150, details)
        form.shown()

    def details() -> None:
        form = Form("Details", 380, 140)
        title = form.field("Title", 10)

        def keep() -> None:
            write("details.txt", title.stringValue())
            form.window.close()

        form.button("Keep", 10, 60, keep)
        form.shown()

    one("second", (60, 640))
    one("first", (320, 560))


def menus(program: Any) -> None:
    """Every program has these two, and it is the menu that gives Command and A a meaning."""
    bar = AppKit.NSMenu.alloc().init()
    for title, entries in {
        "Forms": (("Quit Forms", "terminate:", "q"),),
        "Edit": (
            ("Cut", "cut:", "x"),
            ("Copy", "copy:", "c"),
            ("Paste", "paste:", "v"),
            ("Select All", "selectAll:", "a"),
        ),
    }.items():
        menu = AppKit.NSMenu.alloc().initWithTitle_(title)
        for entry in entries:
            menu.addItemWithTitle_action_keyEquivalent_(*entry)
        bar.addItemWithTitle_action_keyEquivalent_(title, None, "").setSubmenu_(menu)
    program.setMainMenu_(bar)


program = AppKit.NSApplication.sharedApplication()
program.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
menus(program)
{"registration": registration, "preferences": preferences, "binder": binder}.get(which, sign_in)()
program.activateIgnoringOtherApps_(True)
program.run()
