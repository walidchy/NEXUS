"""The tabs of the browsers: which are open, one brought to the front, one closed.

The names of the tabs come through the accessibility layer, and the keys that every browser knows do the rest. Told to select
a tab through that layer, Edge said yes and did nothing, so a tab is reached by its number.
"""

import asyncio
import contextlib
import re
import time
from dataclasses import dataclass
from typing import Literal

from pydantic import Field
from rapidfuzz import fuzz

from nexus.application.say import say
from nexus.domain.language.text import fold
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.pages import is_browser

# How long a browser is given to show another tab, or to close one. A page with a form asks first and stays.
_PATIENCE = 4.0
# What a browser writes behind the name of a page: “ - Audio playing”, “ - Memory usage - 120 MB”, “ - Part of group Work”.
_BEHIND = re.compile(
    r"\s+-\s+(?:audio (?:playing|muted)|memory usage\b|high memory|inactive|sleeping|part of group\b|"
    r"lecture (?:audio|de contenu audio)|utilisation de la mémoire\b|camera|microphone).*$",
    re.IGNORECASE,
)
_ENOUGH = 82
_MANY = 40


@dataclass(frozen=True, slots=True)
class Tab:
    window: Window
    name: str
    # Which one it is, counted from the first.
    number: int


def of(window: Window, box: Toolbox) -> list[Tab]:
    """The strip of a browser from the first tab to the last. A page may have tabs of its own further down."""
    found = [one for one in box.hands.controls(window.id) if one.role == "tab"]

    def beside(tab: Control) -> list[Control]:
        row = [one for one in found if one.top == tab.top]
        return row if len(row) > 1 else [one for one in found if one.left == tab.left]

    strip = beside(min(found, key=lambda one: (one.top, one.left))) if found else []
    strip.sort(key=lambda one: (one.top, one.left))
    return [Tab(window, _BEHIND.sub("", one.name).strip(), at) for at, one in enumerate(strip, 1)]


def every(box: Toolbox) -> list[Tab]:
    """All of them, those of the window in front first."""
    return [tab for window in box.hands.windows() if is_browser(window) for tab in of(window, box)]


def called(words: str, tabs: list[Tab]) -> list[Tab]:
    """The tabs that somebody may mean by these words, the likeliest first."""
    wanted = fold(words)
    rated = [(_likeness(wanted, fold(tab.name)), tab) for tab in tabs]
    best = max((rate for rate, _ in rated), default=0.0)
    return [tab for rate, tab in rated if rate >= max(_ENOUGH, best - 1)]


def _likeness(wanted: str, name: str) -> float:
    if not wanted or not name:
        return 0.0
    whole = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", name)
    return 100.0 if whole else float(fuzz.token_set_ratio(wanted, name))


async def shown(tab: Tab, box: Toolbox) -> Window:
    """Bring this tab to the front of its window, and the window to the front of the screen."""
    window = tab.window
    await asyncio.to_thread(box.hands.show, window.id, "focus")  # it may lie small at the bottom of the screen
    if (now := await _as_it_is(window, box)) and tab.name and tab.name in now.title:
        return now
    await asyncio.to_thread(box.hands.keys, window.id, f"ctrl+{min(tab.number, 8)}")
    for _ in range(tab.number - 8):
        await asyncio.to_thread(box.hands.keys, window.id, "ctrl+tab")
    until = time.monotonic() + _PATIENCE
    while time.monotonic() < until:
        if (now := await _as_it_is(window, box)) and tab.name in now.title:
            return now
        await asyncio.sleep(0.1)
    raise ToolError(f"The browser did not go to “{tab.name}”.")


async def closed(tab: Tab, box: Toolbox) -> bool:
    """Close this one and no other. False when it is still there: its page may be asking first."""
    window = await shown(tab, box)
    before = len(await asyncio.to_thread(of, window, box))
    await asyncio.to_thread(box.hands.keys, window.id, "ctrl+w")
    until = time.monotonic() + _PATIENCE
    while time.monotonic() < until:
        now = await _as_it_is(window, box)
        if now is None or now.title != window.title:
            return True
        # With the last tab the window goes as well, maybe while it is being read. The next look at the windows tells.
        with contextlib.suppress(HandsError):
            if len(await asyncio.to_thread(of, window, box)) < before:
                return True  # the next one is a page of the same name
        await asyncio.sleep(0.1)
    return False


async def _as_it_is(window: Window, box: Toolbox) -> Window | None:
    return next((one for one in await asyncio.to_thread(box.hands.windows) if one.id == window.id), None)


class TabParams(Params):
    do: Literal["list", "show", "close"] = Field(description="list the open tabs, go to one, or close one")
    name: str = Field(default="", max_length=200, description="words from the title of the page, or its site")
    all: bool = Field(
        default=False, description="close every tab that fits these words, when the user said all of them"
    )


class BrowserTab(Tool[TabParams]):
    name = "browser.tab"
    instant = True
    risk = Risk.LOW
    summary = (
        "The tabs that are open in the browser, like Chrome or Edge: list them, go to one, or close one by words from its "
        "title. For “close the tab about…”, “go back to the GitHub page”, “which tabs are open?”."
    )
    params = TabParams
    limit = 30.0
    offered = True
    brings = frozenset({"private"})

    def available(self, box: Toolbox) -> bool:
        return box.hands.reach

    def risk_of(self, params: TabParams) -> Risk:
        return Risk.READ_ONLY if params.do == "list" else self.risk

    def title(self, params: TabParams, box: Toolbox, language: Language) -> str:
        return say(f"tab.{params.do}", language, name=params.name or say("tab.front", language))

    def scope(self, params: TabParams, box: Toolbox) -> Scope:
        return Scope(
            key=f"tab:{params.do}", label=f"The tabs of your browser{f': {params.name}' if params.name else ''}"
        )

    async def run(self, params: TabParams, box: Toolbox) -> Outcome:
        try:
            tabs = await asyncio.to_thread(every, box)
            if not tabs:
                raise ToolError("No browser with tabs is open.")
            if params.do == "list":
                listed = "\n".join(f"- {tab.name}" for tab in tabs[:_MANY])
                return Outcome(summary=f"{len(tabs)} tabs", told=f"{len(tabs)} tabs are open:\n{listed}")
            found = (
                called(params.name, tabs) if params.name else [tab for tab in tabs if tab.name in tab.window.title][:1]
            )
            if not found:
                there = "; ".join(tab.name for tab in tabs[:_MANY])
                raise ToolError(f"No tab is called “{params.name}”. Open are: {there}")
            if params.do == "show":
                window = await shown(found[0], box)
                return _done("fact.tab_shown", found[0].name, window)
            left = [found[0]] if not params.all else found
            # From the last to the first, so that the numbers of the others stay what they are.
            gone = [await closed(tab, box) for tab in sorted(left, key=lambda tab: -tab.number)]
        except HandsError as error:
            raise ToolError(str(error)) from error
        name = found[0].name if len(left) == 1 else params.name
        return _done("fact.closed" if all(gone) else "fact.still_open", name, found[0].window)

    async def verify(self, params: TabParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        if params.do == "list":
            return []
        return [Evidence(ok=True, label=outcome.summary)]


def _done(key: str, name: str, window: Window) -> Outcome:
    words = {"fact.tab_shown": "In front: ", "fact.closed": "Closed ", "fact.still_open": "Still open: "}[key]
    return Outcome(summary=f"{words}{name[:80]}", facts=[Fact(key=key, values={"name": name[:80]})])
