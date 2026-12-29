"""A file for the user's phone. It lies ready on this computer until that phone takes it, and goes nowhere else."""

import asyncio
from pathlib import Path
from typing import Any, Protocol

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.security.policy import Scope
from nexus.tools.base import ORDERED_BY, Fact, Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.files import looked_at, the_file


class Phones(Protocol):
    """Phone Link, as far as a tool needs it."""

    def takers(self) -> list[dict[str, Any]]: ...

    def hand(self, file: Path, name: str = "", id: str = "") -> str: ...


class PhoneSendParams(Params):
    path: str
    phone: str = ""


class PhoneSend(Tool[PhoneSendParams]):
    name = "phone.send"
    risk = Risk.LOW
    summary = (
        "Give a file of this computer to the user's phone, where they save it: “send me my CV on my phone”, or “send me "
        "notes.txt” in a request that came from the phone. `path` is one file; make a zip of several first. `phone` is "
        "the name of the phone, only when the user said one."
    )
    params = PhoneSendParams
    instant = True
    offered = True
    sends = True

    def available(self, box: Toolbox) -> bool:
        return box.phones is not None and bool(box.phones.takers())

    def title(self, params: PhoneSendParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name)

    def scope(self, params: PhoneSendParams, box: Toolbox) -> Scope:
        return looked_at(box, params.path)

    async def run(self, params: PhoneSendParams, box: Toolbox) -> Outcome:
        if box.phones is None:
            raise ToolError("No phone is paired with this computer. It is done in Settings, under Phone.")
        file = await asyncio.to_thread(the_file, box, params.path)
        try:
            phone = box.phones.hand(file, params.phone, ORDERED_BY.get())
        except (ValueError, OSError) as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary=f"{file.name} lies ready on {phone}",
            facts=[Fact(key="fact.for_phone", values={"name": file.name, "phone": phone})],
            data={"path": str(file)},
            told=f"{file.name} lies ready on {phone}. The user saves it there with one touch, within half an hour.",
        )
