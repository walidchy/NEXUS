"""What is on the screen, when somebody asks, in words that are read on this computer. A model that sees is shown the window
instead (`window.see`): to read a whole screen into words keeps the processor busy for seconds, and loses how it looks.
"""

from typing import ClassVar

from nexus.application.say import say
from nexus.domain.language.text import brief
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.infrastructure.vision import VisionError
from nexus.security.policy import Scope
from nexus.security.redaction import redact
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.window import limits
from nexus.tools.window.steps import by_sight


class NoParams(Params):
    pass


class ScreenRead(Tool[NoParams]):
    name = "screen.read"
    risk = Risk.READ_ONLY
    summary = "Read the text that is on the screen right now, and the name of the window in front."
    params = NoParams
    offered = True
    alive = True
    brings = frozenset({"private"})
    limit: ClassVar[float] = 60.0

    def available(self, box: Toolbox) -> bool:
        return box.settings.current.vision and not by_sight(box)

    def title(self, params: NoParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: NoParams, box: Toolbox) -> Scope:
        off = None if box.settings.current.vision else "Screen reading is off. Turn it on in Settings"
        return Scope(key="screen", label="Your screen", forbidden=off or limits.of_the_front(box))

    async def run(self, params: NoParams, box: Toolbox) -> Outcome:
        try:
            reading = await box.vision.read()
        except VisionError as error:
            raise ToolError(str(error)) from error
        window, text = reading.window or "the screen", str(redact(reading.text))
        values = {"window": brief(window, 80), "text": brief(" ".join(text.split()), 240)}
        return Outcome(
            summary=f"Read {len(reading.lines)} lines of {window}",
            facts=[Fact(key="fact.on_screen" if values["text"] else "fact.no_text", values=values)],
            data={"window": reading.window, "lines": len(reading.lines)},
            told=f"Window in front: {window}\n{text[:6000] or '(no text was found)'}",
        )
