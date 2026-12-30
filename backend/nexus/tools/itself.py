"""What NEXUS does with itself, and not with the computer."""

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.security.policy import Scope
from nexus.tools.base import Outcome, Params, Tool, Toolbox


class RestParams(Params):
    away: bool = False


class Rest(Tool[RestParams]):
    """The words that everybody uses for it are known without a model (`voice/commands.py`). Nobody can list them all: told
    “you may leave us for tonight”, a model wished a good night, and NEXUS went on listening."""

    name = "nexus.rest"
    risk = Risk.READ_ONLY
    summary = (
        "End this conversation: afterwards you listen only for your name. Use it when the user says in any words that "
        "this is all for now, wishes you a good night, or sends you to sleep, and then answer in three words. `away` also "
        "closes your windows, for “turn off”, “hide” or “leave me”. It is about you, and never about the computer."
    )
    params = RestParams
    offered = True

    def title(self, params: RestParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: RestParams, box: Toolbox) -> Scope:
        return Scope(key="nexus:rest", label="NEXUS itself")

    async def run(self, params: RestParams, box: Toolbox) -> Outcome:
        # The voice hears it, says what is still to be said, and rests.
        box.bus.publish("nexus.rest", {"away": params.away})
        return Outcome(summary="The conversation ends with your answer")
