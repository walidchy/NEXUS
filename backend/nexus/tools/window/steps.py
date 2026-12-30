"""What all the tools of a window have in common: when they are offered, what a model is told after them, what they touch,
and which of their steps cannot be taken back.
"""

import re
from typing import ClassVar

from nexus.domain.language.text import brief, fold
from nexus.domain.plan import Risk
from nexus.providers.local import BESIDE
from nexus.security.policy import Scope
from nexus.security.redaction import redact
from nexus.tools.base import Params, Tool, Toolbox
from nexus.tools.desktop import FINAL
from nexus.tools.window import ahead, limits, view
from nexus.tools.window.beside import Beside
from nexus.tools.window.work import TASK, Task, Work, called

# A yes to one of these questions loses something: “list.txt already exists. Do you want to replace it?”
LOSES = re.compile(
    r"\b(replace|overwrite|delete|remove|erase|discard|lose|lost|clear all|without saving|don't save|permanently|undone|"
    r"can't recover|remplacer|ecraser|supprimer|effacer|perdre|perdues?|sans enregistrer|ne pas enregistrer|definitivement|"
    r"irreversible)\b|"
    r"استبدال|حذف|فقدان"
)
_PASTES = re.compile(r"\b(?:paste|coller|collez)\b|لصق")
_IS_A_NO = re.compile(r"^\W*(no|non|cancel|annuler|keep|back|retour|لا|الغاء)\b")


class _Next:
    """What a model is told after a step, in NEXUS's own words: how to go on in the window as it stands now."""

    def __get__(self, tool: object, owner: type) -> str:
        task = TASK.get()
        return ahead.in_its_language(task.work.next, task.beside.language) if task and task.work else ""


class WindowTool[P: Params](Tool[P]):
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
        offered = _within_reach(box)
        task = Task(Beside(box))
        TASK.set(task)
        BESIDE.set(task.beside if offered else None)
        return offered and (not self.by_sight or can_see(box))

    @staticmethod
    def _off(box: Toolbox) -> str | None:
        on = box.settings.current.desktop_control
        return None if on else "Operating other applications is off. Turn it on in Settings"


def told_of(work: Work, box: Toolbox, whole: bool = False) -> str:
    """What the window says, as a list with numbers. `whole` is for whoever asked for it."""
    if work.now is None:
        return "The window is closed."
    work.told = True
    return str(redact(view.written(work.now, called(work.now, box), work.seen, work.listed, view.letters(whole))))


def _within_reach(box: Toolbox) -> bool:
    """Whether the windows of other programs may be worked in, and can be on this system."""
    return box.settings.current.desktop_control and box.hands.reach


def by_sight(box: Toolbox) -> bool:
    """Whether the model at work is offered the tools that work by a picture."""
    return _within_reach(box) and can_see(box)


def can_see(box: Toolbox) -> bool:
    """Whether the model at work may be shown a picture of a window. It leaves this computer when the model is a service,
    so it takes full access and “Read the screen”, both of which the user has chosen in so many words."""
    settings, model = box.settings.current, box.mind.thinks
    return limits.full(box) and settings.vision and model is not None and model.sees


async def shown(work: Work, box: Toolbox) -> dict[str, str] | None:
    """How the window looks after a step, for a model that works by its picture."""
    if work.look is None or work.now is None or not can_see(box):
        return None
    await work.see(box)
    return handed_on(work)


def handed_on(work: Work) -> dict[str, str] | None:
    """The last picture, as it goes to the model."""
    return {"kind": work.look.kind, "data": work.look.data} if work.look else None


class Change[P: Params](WindowTool[P]):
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
        said, program = brief(question(work), 110), called(window, box)
        return Scope(
            key=f"window:{window.app.casefold()}:{what}",
            label=" · ".join(filter(None, [program, window.title, said, what]))[:240],
            forbidden=self._off(box) or forbidden,
            within=re.sub(r"[\\/]", " ", program),
        )


def question(work: Work) -> str:
    """What a dialog asks, when it is a small one that says something and wants a button."""
    over = work.now is not None and (work.now.id != work.home.id or view.asks(work.seen))
    if not over or view.for_a_file(work.seen) or len(work.listed) > 6:
        return ""
    return " ".join(" ".join(one.name.split()) for one in work.seen if one.role == "text")


def puts_in(said: str) -> bool:
    """Whether a key, or a button by its name, puts something into the window that may come from another place: a letter, or
    what was copied there."""
    *held, key = fold(said).split("+")
    pastes = (key == "v" and "ctrl" in held) or (key == "insert" and "shift" in held)
    return pastes or (held == ["shift"] and len(key) == 1) or bool(_PASTES.search(fold(said)))


def final(work: Work, label: str, opens: bool = False) -> bool:
    """Whether a press on this cannot be taken back: by the name on it, by its window, and by what the window asks.
    `opens` is for what only shows more, like a menu."""
    window, said = work.now or work.home, fold(label)
    if FINAL.search(said) or LOSES.search(said) or limits.final(label) or limits.starts(window, label):
        return True
    if limits.weighs(window) and not opens:
        return True
    return bool(LOSES.search(fold(question(work))) and not _IS_A_NO.search(said))
