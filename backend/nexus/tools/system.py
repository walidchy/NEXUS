"""The loudness of the computer, and whatever is playing. Both are easy to undo, so neither asks first."""

from typing import ClassVar, Literal

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.infrastructure.hosts import HostError
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError


class VolumeParams(Params):
    action: Literal["set", "change", "mute", "unmute"]
    amount: float = 0.0


class SetVolume(Tool[VolumeParams]):
    name = "system.volume"
    instant = True
    risk = Risk.LOW
    summary = "Raise, lower, set or mute the computer's loudness."
    params = VolumeParams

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
