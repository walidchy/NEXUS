"""What a talk leans on: what was done in it, and what is on the screen now.

“Play another one by them”, “close it”, “the same for the other folder”: whoever says this counts on somebody who was there.
A model was given the words of the conversation and nothing else, and “YouTube is open.” says neither what is playing nor
which tab was closed. So a strong model reads beside a request what was done just before it, and which window is in front.
Titles are written by anybody. They are cut, stand in quotation marks, and are named as something that was seen.
"""

import re
from collections.abc import Callable, Collection, Iterable, Sequence
from datetime import timedelta

from nexus.application.say import say
from nexus.domain.clock import now, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import SATISFIED, Plan, Risk, Step
from nexus.infrastructure.hands import HandsError
from nexus.security.redaction import redact
from nexus.tools.base import Toolbox
from nexus.tools.window import limits

# So many steps of one request, so many letters of each, and so many other windows.
_STEPS, _LETTERS, _BEHIND = 6, 160, 5
# In a conversation that has just begun, what was done in the one before still counts for so long, and so many of it.
_LATELY, _FEW = timedelta(hours=12), 3
_MARKS = re.compile(r"[\[\]<>\r\n\t]+")
# Of what was read for a request, so many letters of one look and of all of them go on to the next request.
_READ, _READ_ALL = 1200, 3000
# Stands beside what was read of the user's own files, mail and windows, and names the program when it was a window. With it
# in front of a model, nothing is sent away without a yes once text of strangers is there as well.
_OWN = re.compile(r"\(the user's own(?:, in ([^()]{1,60}))?\)")


def noted(plan: Plan) -> str:
    """What came of a request, for whoever goes on from it. Empty when nothing was done."""
    if not plan.steps:
        return ""
    left = len(plan.steps) - _STEPS
    told = [_step(step) for step in plan.steps[-_STEPS:]]
    return f"[Done for that{f', after {left} other steps' if left > 0 else ''}: {'; '.join(told)}]"


def kept(plan: Plan, brings: Callable[[Step], Collection[str]], quote: Callable[[str], str]) -> str:
    """What was read for a request, for whoever is asked the next thing. “And the second one?”, “what else did it say?”:
    an answer that was spoken is two sentences long, and what it was made from was gone with it. `brings` says whose
    words a step read, and `quote` marks those of strangers. Empty when nothing was read."""
    lines, room = [], _READ_ALL
    for step in plan.steps:
        read = str(redact(step.told)).strip()
        if step.state not in SATISFIED or step.risk is not Risk.READ_ONLY or not read or room <= 0:
            continue
        text = read[: min(_READ, room)]
        room -= len(text)
        text += " […]" if len(text) < len(read) else ""
        kinds = brings(step)
        lines.append(
            f"— {_short(step.title)}{_own(step) if 'private' in kinds else ''}:\n"
            f"{quote(text) if 'outside' in kinds else text}"
        )
    return "[Read for that, and still in front of you:\n" + "\n".join(lines) + "]" if lines else ""


def _own(step: Step) -> str:
    program = re.sub(r"[()]", " ", str(step.data.get("program") or ""))
    return f" (the user's own{f', in {program}' if program else ''})"


def owned(said: Iterable[str]) -> list[str]:
    """Where the data of the user comes from that stands in these lines: the programs whose windows were read, and nothing
    for each other place."""
    return [program for text in said for program in _OWN.findall(text)]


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
