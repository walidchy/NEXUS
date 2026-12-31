"""The computer itself: its colours, its picture, its radios, its power, a picture of the screen. And an e-mail to send.

A small model does not know the commands of Windows by heart, and one it half remembers does something else. So these
are given to it by name, each with one way to do it and what it may cost.
"""

import asyncio
import contextlib
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal
from urllib.parse import quote

from nexus.application.say import say
from nexus.domain.clock import now, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hosts import HostError, Turned
from nexus.infrastructure.vision import VisionError, picture_of_the_screen
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

Action = Literal[
    "dark mode",
    "light mode",
    "wallpaper",
    "brightness",
    "wifi on",
    "wifi off",
    "bluetooth on",
    "bluetooth off",
    "lock",
    "sleep",
    "shut down",
    "restart",
    "cancel shut down",
    "empty recycle bin",
    "screenshot",
]
# What may lose somebody's work or cannot come back. It is asked in every access level.
_COSTS = frozenset({"sleep", "shut down", "restart", "empty recycle bin"})
_HARMLESS = frozenset({"lock", "cancel shut down", "dark mode", "light mode", "brightness"})
_POWER_OFF = frozenset({"shut down", "restart"})
# What becomes of the programs, and of a computer that nobody sits at. Whoever says yes, also on a phone, reads this.
_AFTER: dict[str, str] = {
    "shut down": "Every program is closed, and what is not saved is lost. Only its button switches it on again",
    "restart": "Every program is closed, and what is not saved is lost. NEXUS is back once you have signed in",
    "sleep": "Programs stay as they are. It wakes by a key or its button",
    "wifi off": "What loads stops, and a phone no longer reaches this computer until Wi-Fi is on again",
}
# What is said once it is done.
_NOW: dict[str, str] = {
    "dark mode": "fact.dark_mode",
    "light mode": "fact.light_mode",
    "wifi on": "fact.wifi_on",
    "wifi off": "fact.wifi_off",
    "bluetooth on": "fact.bluetooth_on",
    "bluetooth off": "fact.bluetooth_off",
    "empty recycle bin": "fact.bin_empty",
    "cancel shut down": "fact.stays_on",
    "lock": "fact.locked",
}
_PICTURES = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp"})
# Time enough to say "cancel".
_SOON = 30


def seconds_until(value: str, moment: datetime) -> int:
    """`10` is ten minutes from now, `23:00` and `11 pm` the next time it is that late. Nothing said is soon."""
    said = value.strip().casefold()
    if not said:
        return _SOON
    if waits := re.fullmatch(r"(?:in )?(\d{1,4})(?: ?(?:m|min|mins|minutes?))?", said):
        return max(_SOON, int(waits[1]) * 60)
    if hours := re.fullmatch(r"(?:in )?(\d{1,2}) ?(?:h|hours?|heures?)", said):
        return int(hours[1]) * 3600
    clock = re.fullmatch(r"(?:at |à )?(\d{1,2})(?:[:h.](\d{2}))? ?(am|pm)?", said)
    if clock is None or int(clock[1]) > 23 or int(clock[2] or 0) > 59:
        raise ToolError(f"“{value}” is no time. Give the minutes to wait, like 10, or a time like 23:00.")
    hour = int(clock[1]) % 12 + (12 if clock[3] == "pm" else 0) if clock[3] else int(clock[1])
    at = moment.replace(hour=hour, minute=int(clock[2] or 0), second=0, microsecond=0)
    if at <= moment:
        at += timedelta(days=1)
    return int((at - moment).total_seconds())


def _when(seconds: int) -> dict[str, str]:
    """`in 30 seconds`, `à 23:00`: how long the computer stays on, in each language."""
    at = (now() + timedelta(seconds=seconds)).astimezone()
    key, values = ("when.soon", {"seconds": seconds}) if seconds < 60 else ("when.at", {"time": f"{at:%H:%M}"})
    return {language.value: say(key, language, **values) for language in Language}


class ComputerParams(Params):
    action: Action
    value: str = ""


class ComputerDo(Tool[ComputerParams]):
    name = "computer.do"
    risk = Risk.SENSITIVE
    summary = (
        "Change something of the computer itself: colours, wallpaper, brightness, Wi-Fi, Bluetooth, lock, power, "
        "recycle bin, screenshot. `value` is, for brightness, 0 to 100, or +20 and -20 for more and less; for wallpaper, "
        "the path of a picture; for "
        "shut down and restart, the minutes to wait or a time like 23:00; for screenshot, the folder it goes to."
    )
    params = ComputerParams
    offered = True
    # Only what is harmless runs at once: see `risk_of`.
    instant = True
    limit: ClassVar[float] = 60.0

    def risk_of(self, params: ComputerParams) -> Risk:
        if params.action in _COSTS:
            return Risk.DESTRUCTIVE
        return Risk.LOW if params.action in _HARMLESS else Risk.SENSITIVE

    def from_a_phone(self, params: ComputerParams) -> str:
        return "power" if params.action in _AFTER else ""

    def title(self, params: ComputerParams, box: Toolbox, language: Language) -> str:
        key, value = f"computer.{params.action.replace(' ', '_')}", params.value.strip()
        if params.action in _POWER_OFF:
            # Without a time that can be read it does nothing, and says so when it is its turn.
            with contextlib.suppress(ToolError):
                value = _when(seconds_until(value, now().astimezone()))[language.value]
        return say(key, language, value=value or "–")

    def scope(self, params: ComputerParams, box: Toolbox) -> Scope:
        label = _AFTER.get(params.action) or f"{params.action} {params.value}".strip()
        return Scope(key=f"computer:{params.action}", label=label[:120])

    async def run(self, params: ComputerParams, box: Toolbox) -> Outcome:
        action, value = params.action, params.value.strip()
        if action == "screenshot":
            return await self._screenshot(value, box)
        if action == "wallpaper":
            value = str(self._picture(value, box))
        elif action == "brightness":
            level = re.search(r"([+-]?) ?(\d{1,3})", value)
            if level is None:
                raise ToolError("Say how bright it should be with `value`, from 0 to 100, or +20 for more.")
            value = f"{level[1]}{min(100, int(level[2]))}"
        elif action in _POWER_OFF:
            value = str(seconds_until(value, now().astimezone()))
        try:
            turned = await box.host.control(action, value)
        except HostError as error:
            raise ToolError(str(error)) from error
        data: dict[str, Any] = {"seen": turned.seen}
        if action in _POWER_OFF:
            # Until then it can be taken back, and “cancel” means this.
            data["goes_down_at"] = stamp(now() + timedelta(seconds=int(value)))
        elif action == "cancel shut down":
            data["goes_down_at"] = ""
        undo = {"action": turned.before[0], "value": turned.before[1]} if turned.before else None
        return Outcome(summary=turned.said, data=data, facts=self._facts(action, value, turned), undo=undo)

    @staticmethod
    def _facts(action: str, value: str, turned: Turned) -> list[Fact]:
        if turned.seen is False:
            return []  # what was asked for is not what is there now
        if action in _POWER_OFF:
            key = "fact.shut_down" if action == "shut down" else "fact.restart"
            return [Fact(key=key, values={"when": _when(int(value))})]
        if action == "brightness" and turned.level is not None:
            return [Fact(key="fact.brightness", values={"value": turned.level})]
        if action == "wallpaper" and value:
            return [Fact(key="fact.wallpaper", values={"name": Path(value).name})]
        return [Fact(key=_NOW[action])] if action in _NOW else []

    async def verify(self, params: ComputerParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        seen = outcome.data.get("seen")
        return [] if seen is None else [Evidence(ok=bool(seen), label=outcome.summary)]

    @staticmethod
    def _picture(value: str, box: Toolbox) -> Path:
        if not value:
            raise ToolError("Say which picture with `value`, like Pictures/sea.jpg.")
        path = box.places.locate(value)
        if not path.is_file() and len(near := [found for found in box.places.named(value) if found.is_file()]) == 1:
            path = near[0]
        if not path.is_file():
            raise ToolError(f"{path} does not exist. Look for it with files.find.", absent=True)
        if path.suffix.casefold() not in _PICTURES:
            raise ToolError(f"{path.name} is not a picture that Windows can show there.")
        return path

    @staticmethod
    async def _screenshot(value: str, box: Toolbox) -> Outcome:
        path = box.places.locate(value or "Pictures/Screenshots", change=True)
        if path.suffix.casefold() != ".png":
            path = path / f"Screenshot {now().astimezone():%Y-%m-%d %H.%M.%S}.png"
        if path.exists():
            raise ToolError(f"{path.name} is there already. Choose another name.")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            await asyncio.to_thread(picture_of_the_screen, path)
        except VisionError as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary=f"Saved {path.name}",
            data={"path": str(path), "seen": path.is_file()},
            told=f"The screenshot is {path}.",
            facts=[Fact(key="fact.screenshot", values={"name": path.name, "folder": path.parent.name})],
            undo={"path": str(path)},
        )

    async def undo(self, saved: dict[str, str], box: Toolbox) -> Outcome:
        if action := saved.get("action"):
            try:
                turned = await box.host.control(action, saved.get("value", ""))
            except HostError as error:
                raise ToolError(str(error)) from error
            return Outcome(summary=turned.said, facts=self._facts(action, saved.get("value", ""), turned))
        path = box.places.locate(saved["path"], change=True)
        path.unlink(missing_ok=True)
        return Outcome(summary=f"Removed {path.name}")


class MailParams(Params):
    to: str = ""
    subject: str = ""
    text: str


class MailDraft(Tool[MailParams]):
    name = "mail.draft"
    risk = Risk.LOW
    summary = (
        "Write an e-mail for the user: it opens in their mail program, written and not sent. `to` is an address; "
        "leave it empty when you do not know it. Say afterwards that they only have to press send."
    )
    params = MailParams
    offered = True

    def available(self, box: Toolbox) -> bool:
        # With a mailbox that is connected, NEXUS sends it itself, after a yes.
        return not box.day.has_mail

    def title(self, params: MailParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, to=params.to.strip() or "…")

    def scope(self, params: MailParams, box: Toolbox) -> Scope:
        return Scope(key="mail:draft", label=params.to.strip() or params.subject.strip() or "An e-mail")

    async def run(self, params: MailParams, box: Toolbox) -> Outcome:
        to = params.to.strip()
        if to and not re.fullmatch(r"[^@\s,;?&<>\"]+@[^@\s,;?&<>\"]+\.[^@\s,;?&<>\"]+", to):
            raise ToolError(f"{to} is not an e-mail address. Leave `to` empty, and the user fills it in.")
        text = params.text.replace("\r\n", "\n").replace("\n", "\r\n")
        address = f"mailto:{quote(to, safe='@')}?subject={quote(params.subject.strip())}&body={quote(text)}"
        if len(address) > 6000:
            raise ToolError("This is too long to hand to a mail program. Write it to a file instead.")
        try:
            await box.host.open_mail(address)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary="The e-mail is written and waits in the mail program",
            told="The e-mail is open in the user's mail program. It is not sent: they read it and press send.",
        )
