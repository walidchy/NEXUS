"""What a talk leans on: what was done in it, and what is on the screen now.

“Play another one by them”, “close it”, “the same for the other folder”: whoever says this counts on somebody who was there.
A model was given the words of the conversation and nothing else, and “YouTube is open.” says neither what is playing nor
which tab was closed. So a strong model reads beside a request what was done just before it, and which window is in front.
Titles are written by anybody. They are cut, stand in quotation marks, and are named as something that was seen.
"""

import re
from collections.abc import Sequence
from datetime import timedelta

from nexus.application.say import say
from nexus.domain.clock import now, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import SATISFIED, Plan, Step
from nexus.infrastructure.hands import HandsError
from nexus.security.redaction import redact
from nexus.tools.base import Toolbox
from nexus.tools.window import limits

# So many steps of one request, so many letters of each, and so many other windows.
_STEPS, _LETTERS, _BEHIND = 6, 160, 5
# In a conversation that has just begun, what was done in the one before still counts for so long, and so many of it.
_LATELY, _FEW = timedelta(hours=12), 3
_MARKS = re.compile(r"[\[\]<>\r\n\t]+")


def noted(plan: Plan) -> str:
    """What came of a request, for whoever goes on from it. Empty when nothing was done."""
    if not plan.steps:
        return ""
    left = len(plan.steps) - _STEPS
    told = [_step(step) for step in plan.steps[-_STEPS:]]
    return f"[Done for that{f', after {left} other steps' if left > 0 else ''}: {'; '.join(told)}]"


def beside(box: Toolbox, elsewhere: Sequence[Plan] = ()) -> str:
    """The lines that stand before a request. `elsewhere` is what was done in other conversations, the newest first, for
    one that has just begun."""
    since = stamp(now() - _LATELY)
    lately = [plan for plan in elsewhere if plan.created_at > since and plan.steps][:_FEW]
    lines = [f"[A while ago I said “{_short(plan.request)}”. {noted(plan)[1:]}" for plan in reversed(lately)]
    return "\n".join(line for line in (*lines, _screen(box)) if line)


def _step(step: Step) -> str:
    facts = [say(fact["key"], Language.ENGLISH, **fact["values"]) for fact in step.data.get("facts", [])]
    if step.state in SATISFIED:
        came = " ".join(facts) or "done"
    else:
        came = f"{step.state.value}{f', {_short(step.error)}' if step.error else ''}"
    return f"{_short(step.title)} ({_short(came)})"


def _screen(box: Toolbox) -> str:
    """The windows, as far as their names go. Of a chat, a password manager or a terminal only the program is told."""
    try:
        windows = box.hands.windows() if box.hands.reach else []
    except HandsError:
        return ""
    if not windows:
        return ""
    first, *others = windows
    title = "" if limits.of_window(first, limits.full(box)) else f", “{_short(first.title)}”"
    behind = list(dict.fromkeys(one.app for one in others if one.app != first.app))[:_BEHIND]
    return f"[In front on my screen: {first.app}{title}.{f' Behind it: {", ".join(behind)}.' if behind else ''}]"


def _short(said: str) -> str:
    flat = " ".join(_MARKS.sub(" ", str(redact(said))).split())
    return flat if len(flat) <= _LETTERS else f"{flat[:_LETTERS]}…"
