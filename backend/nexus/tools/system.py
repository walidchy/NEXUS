"""The loudness of the computer, whatever is playing, the clock and the clipboard."""

from datetime import datetime
from typing import ClassVar, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from nexus.application.say import dates, say
from nexus.domain.clock import now
from nexus.domain.language.text import brief, fold
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure import clipboard
from nexus.infrastructure.hosts import HostError
from nexus.security.policy import Scope
from nexus.security.redaction import holds_secret, redact
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError


class VolumeParams(Params):
    action: Literal["set", "change", "mute", "unmute"]
    amount: float = 0.0


class SetVolume(Tool[VolumeParams]):
    name = "system.volume"
    instant = True
    risk = Risk.LOW
    summary = (
        "Change the computer's loudness. set: `amount` is the level from 0 to 100. "
        "change: `amount` is the step, like 10 or -10. mute and unmute need no amount."
    )
    params = VolumeParams
    offered = True

    def title(self, params: VolumeParams, box: Toolbox, language: Language) -> str:
        if params.action in {"mute", "unmute"}:
            return say(f"system.{params.action}", language)
        if params.action == "set":
            return say("system.volume_to", language, value=round(params.amount))
        return say("system.volume_up" if params.amount >= 0 else "system.volume_down", language)

    def scope(self, params: VolumeParams, box: Toolbox) -> Scope:
        return Scope(key="system:volume", label="The volume")

    async def run(self, params: VolumeParams, box: Toolbox) -> Outcome:
        try:
            now = await box.host.set_volume(params.action, params.amount)
        except HostError as error:
            raise ToolError(str(error)) from error
        if now is None:
            return Outcome(
                summary="Changed the volume", facts=[Fact(key="fact.volume_muted")] if params.action == "mute" else []
            )
        return Outcome(summary=f"Volume at {now}%", facts=[Fact(key="fact.volume", values={"value": now})])


class MediaParams(Params):
    action: Literal["pause", "resume", "next", "previous"]


class Media(Tool[MediaParams]):
    name = "system.media"
    instant = True
    risk = Risk.LOW
    summary = "Pause, resume or skip whatever is playing, with the keyboard's own media keys."
    params = MediaParams
    offered = True
    limit: ClassVar[float] = 10.0

    def title(self, params: MediaParams, box: Toolbox, language: Language) -> str:
        return say(f"media.{params.action}", language)

    def scope(self, params: MediaParams, box: Toolbox) -> Scope:
        return Scope(key="system:media", label="What is playing")

    async def run(self, params: MediaParams, box: Toolbox) -> Outcome:
        try:
            await box.host.media_key(params.action)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(summary=f"Sent {params.action}", facts=[Fact(key=f"fact.media_{params.action}")])


# -- the clock ----------------------------------------------------------------------------------


class TimeParams(Params):
    # A city or an IANA zone, like Tokyo or America/New_York. Empty is here.
    place: str = ""
    # What the user asked for, so that the answer is one sentence.
    about: Literal["time", "date"] = "time"


def _zone(place: str) -> ZoneInfo | None:
    """The zone of a city, by the name the zone list itself uses for it."""
    wanted = fold(place).replace(" ", "_")
    for name in sorted(available_timezones()):
        if fold(name) == wanted or fold(name.rsplit("/", 1)[-1]) == wanted:
            return ZoneInfo(name)
    return None


class TimeNow(Tool[TimeParams]):
    name = "time.now"
    risk = Risk.READ_ONLY
    summary = (
        "The date and time right now, here or in another city (`place`: Tokyo, Paris, America/New_York). "
        "You have no clock of your own: ask this one every time."
    )
    params = TimeParams
    offered = True

    def title(self, params: TimeParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: TimeParams, box: Toolbox) -> Scope:
        return Scope(key="clock", label="The clock")

    async def run(self, params: TimeParams, box: Toolbox) -> Outcome:
        moment: datetime = now().astimezone()
        where = "here"
        if params.place.strip():
            try:
                zone = _zone(params.place)
            except ZoneInfoNotFoundError:
                zone = None
            if zone is None:
                raise ToolError(
                    f"NEXUS does not know the time zone of {params.place}. Give a large city of that country."
                )
            moment, where = moment.astimezone(zone), str(zone)
        said = f"{moment:%A %d %B %Y, %H:%M}"
        fact = (
            Fact(key="fact.date", values={"day": dates(moment)})
            if params.about == "date"
            else Fact(key="fact.time", values={"time": f"{moment:%H:%M}"})
        )
        return Outcome(
            summary=f"{said} ({where})",
            facts=[fact],
            data={"iso": moment.isoformat(timespec="seconds"), "zone": where},
            told=f"{said}, {where}. ISO: {moment.isoformat(timespec='seconds')}",
        )


# -- the clipboard ------------------------------------------------------------------------------


class NoParams(Params):
    pass


class ClipboardRead(Tool[NoParams]):
    name = "clipboard.read"
    risk = Risk.READ_ONLY
    summary = "Read the text that was last copied."
    params = NoParams
    offered = True
    # It is the user's, and it may have been copied from any page.
    brings = frozenset({"private", "outside"})
    limit: ClassVar[float] = 15.0

    def title(self, params: NoParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: NoParams, box: Toolbox) -> Scope:
        return Scope(key="clipboard", label="The clipboard")

    async def run(self, params: NoParams, box: Toolbox) -> Outcome:
        try:
            text = await clipboard.read()
        except clipboard.ClipboardError as error:
            raise ToolError(str(error)) from error
        if holds_secret(text):
            # A password that was just copied is not handed to a model, which may be a service.
            raise ToolError("What was copied looks like a password or a key, so NEXUS leaves it alone.")
        return Outcome(
            summary=f"{len(text)} characters" if text else "The clipboard is empty",
            data={"characters": len(text)},
            told=text[:6000] or "(the clipboard is empty)",
        )


class CopyTextParams(Params):
    text: str


class ClipboardWrite(Tool[CopyTextParams]):
    name = "clipboard.write"
    risk = Risk.LOW
    summary = "Put text on the clipboard, ready to be pasted."
    params = CopyTextParams
    offered = True
    instant = True
    limit: ClassVar[float] = 15.0

    def title(self, params: CopyTextParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: CopyTextParams, box: Toolbox) -> Scope:
        return Scope(key="clipboard", label="The clipboard")

    async def run(self, params: CopyTextParams, box: Toolbox) -> Outcome:
        try:
            await clipboard.write(params.text)
        except clipboard.ClipboardError as error:
            raise ToolError(str(error)) from error
        return Outcome(summary=f"Copied {len(params.text)} characters")

    async def verify(self, params: CopyTextParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        try:
            there = (await clipboard.read()).strip() == params.text.strip()
        except clipboard.ClipboardError:
            return []
        return [
            Evidence(ok=there, label="The clipboard holds the text" if there else "The clipboard holds something else")
        ]


class ScreenRead(Tool[NoParams]):
    name = "screen.read"
    risk = Risk.READ_ONLY
    summary = "Read the text that is on the screen right now, and the name of the window in front."
    params = NoParams
    offered = True
    brings = frozenset({"private"})
    limit: ClassVar[float] = 60.0

    def available(self, box: Toolbox) -> bool:
        return box.settings.current.vision

    def title(self, params: NoParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: NoParams, box: Toolbox) -> Scope:
        off = None if box.settings.current.vision else "Screen reading is off. Turn it on in Settings"
        return Scope(key="screen", label="Your screen", forbidden=off)

    async def run(self, params: NoParams, box: Toolbox) -> Outcome:
        reading = await box.vision.read()
        window, text = reading.window or "the screen", str(redact(reading.text))
        values = {"window": brief(window, 80), "text": brief(" ".join(text.split()), 240)}
        return Outcome(
            summary=f"Read {len(reading.lines)} lines of {window}",
            facts=[Fact(key="fact.on_screen" if values["text"] else "fact.no_text", values=values)],
            data={"window": reading.window, "lines": len(reading.lines)},
            told=f"Window in front: {window}\n{text[:6000] or '(no text was found)'}",
        )
