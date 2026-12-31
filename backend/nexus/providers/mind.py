"""The language model NEXUS thinks with, if one is set up: which one, whether it is ready, and who stands in for it.

What a model is asked, and what it is never allowed to do by itself, is in `application/agent.py`.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

import psutil

from nexus.domain.services import SERVICES, address_of, key_name, service_at, whose
from nexus.infrastructure.downloads import PACKS, PARTS, Downloads, Pack
from nexus.providers.base import Call, LanguageModel, ModelError, Offer, Turn, Why
from nexus.providers.choice import USUAL, context_for, idle_for, sensible, suited
from nexus.providers.claude import Claude
from nexus.providers.local import LocalModel
from nexus.providers.ollama import Ollama
from nexus.providers.openai import OpenAICompatible
from nexus.security.keychain import LOCKED
from nexus.security.secrets import SecretStore
from nexus.settings import ModelChoice, SettingsStore

log = logging.getLogger(__name__)
# How long a service that could not answer is left alone. An empty purse is not filled in a minute, and the line of a
# service that is too busy is.
_LONG, _SHORT = 3600.0, 60.0
# When it is looked whether a line that was lost is back: it is used again at once, and not at the end of the minute.
_LOOKS = (2.0, 3.0, 5.0, 10.0, 15.0, 20.0)
# Who has heard that Claude cannot be reached need not hear it again at the next hole in the line.
_TOLD_FOR = 1800.0
# Two times nothing but whether an answer comes back, from a model that is given a tool as it will be later. Some
# answer in this format and use tools only in another.
_A_WORD: list[Turn] = [{"role": "user", "content": "Answer with one word: ready."}]
_A_TOOL: list[Offer] = [
    {
        "name": "time.now",
        "description": "The time on this computer.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }
]


@dataclass
class Rest:
    """The chosen service could not answer, and is left alone until then."""

    why: Why
    problem: str
    until: float
    # Whether the user has been told. That happens once for each reason, and not before every answer.
    told: bool = False


class Shut(LanguageModel):
    """In the place of a service whose key the system has not handed out yet. It says so to every request."""

    private, needs_help = False, False

    def __init__(self, called: str) -> None:
        self.label = self.called = called

    def problem(self) -> ModelError:
        return ModelError(LOCKED.format(what=f"the key of {self.called}"), "locked")

    async def ready(self) -> bool:
        return False

    async def converse(
        self, turns: list[Turn], tools: list[Offer], limit: int = 800, *, spoken: bool = False, last: bool = False
    ) -> AsyncIterator[str | Call]:
        raise self.problem()
        yield ""


class Mind:
    def __init__(
        self,
        settings: SettingsStore,
        secrets: SecretStore,
        downloads: Downloads,
        model: LanguageModel | None = None,
        spare: LanguageModel | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings, self._secrets, self._downloads, self._clock = settings, secrets, downloads, clock
        self._fixed = model  # tests hand in their own
        self.model = model
        self._spare, self._spare_pack = spare, ""
        self._rest: Rest | None = None
        # When the user was last told about each reason, and how often in a row the line was lost.
        self._told_at: dict[Why, float] = {}
        self._lost = 0
        self._looking: asyncio.Task[None] | None = None
        # Called when the chosen service can be asked again.
        self.is_back: Callable[[], None] = lambda: None
        self._chosen: tuple[object, ...] = ()
        if model is None:
            self._sort_the_old_key()
            self.configure()

    # -- which model --------------------------------------------------------------------------

    def _sort_the_old_key(self) -> None:
        """Until 0.6 there was one key, for whatever service was chosen. It goes to the service that made it.

        Somebody saved a key of Anthropic's and never the address beside it, so the key itself is asked first.
        """
        key, chosen = self._secrets.get("model_key"), self._settings.current.model
        if not key:
            return
        online = chosen.provider in {*SERVICES, "service"}
        owner = whose(key) or (chosen.provider if online else "")
        if not owner:
            return  # nobody knows whose it is, so it is sent to nobody
        if self._secrets.get(name := key_name(owner, chosen.url)) is None:
            self._secrets.set(name, key)
        self._secrets.remove("model_key")
        if online and owner != chosen.provider:
            self._settings.update({"model": {"provider": owner, "url": "", "name": ""}})

    def configure(self) -> None:
        """Follow the settings. The old model is let go by whoever calls this."""
        if self._fixed:
            return
        chosen = self._settings.current.model
        key, locked = self._key(chosen), self._locked(chosen)
        signature = (chosen.provider, chosen.url, chosen.name, chosen.embedder, key, locked)
        if signature != self._chosen:
            self._chosen, self._rest = signature, None
            self.model = self._made(chosen)
            if isinstance(self.model, Shut):
                self.gave_up(self.model.problem())

    def _key(self, chosen: ModelChoice) -> str | None:
        online = chosen.provider in {*SERVICES, "service"}
        return self._secrets.get(key_name(chosen.provider, chosen.url)) if online else None

    def _locked(self, chosen: ModelChoice) -> bool:
        online = chosen.provider in {*SERVICES, "service"}
        return online and self._secrets.locked(key_name(chosen.provider, chosen.url))

    def _made(self, chosen: ModelChoice) -> LanguageModel | None:
        key = self._key(chosen)
        if self._locked(chosen):
            known = SERVICES.get(chosen.provider)
            return Shut(known.called if known else chosen.name)
        match chosen.provider:
            case "local":
                return self._built_in(PACKS.get(chosen.name) or PACKS[suited(_memory()).pack])
            case "ollama":
                room = suited(_memory()).context
                return Ollama(chosen.url, chosen.name, chosen.embedder, context=room) if chosen.name else None
            case "claude":
                return Claude(key, chosen.name) if key else None
            case "openai" | "gemini":
                service, name = SERVICES[chosen.provider], chosen.name or USUAL[chosen.provider]
                return OpenAICompatible(service.url, name, key, called=service.called) if key else None
            case "service":
                ready = chosen.url and chosen.name
                return OpenAICompatible(chosen.url, chosen.name, key, chosen.embedder) if ready else None
            case _:
                return None

    def _built_in(self, pack: Pack) -> LocalModel | None:
        memory = _memory()
        return (
            LocalModel(
                self._downloads.path("engine"),
                self._downloads.path(pack.parts[1]),
                f"Built-in · {pack.name}",
                idle=idle_for(memory),
                context=context_for(pack.id, memory),
                kept=self._downloads.folder / "read",
            )
            if "engine" in PARTS
            else None
        )

    async def reconfigure(self) -> None:
        before = self.model
        self.configure()
        if before is not None and before is not self.model:
            await before.close()
        if self.spare is None:
            await self._drop_spare()

    async def choose(self, provider: str, key: str = "", url: str = "", name: str = "") -> dict[str, Any]:
        """Everything the card of the settings asks for, saved in one go, and then one tiny question.

        For a service NEXUS knows, that is a key. Its models are read from its own list, and the first of them that
        can work with tools is taken. What comes back says in words whether it works.
        """
        before = self._settings.current.model
        if provider == "service":
            url = address_of(url)
            provider = service_at(url)  # the address of a service it knows is that service
        url = "" if provider in SERVICES else url.strip().rstrip("/")
        if provider not in SERVICES and not name.strip():
            raise ValueError("The name of the model is missing.")
        if key.strip():
            if (owner := whose(key.strip())) and owner != provider:
                raise ValueError(f"This is a key for {SERVICES[owner].called}, so it goes to nobody else.")
            self._secrets.set(key_name(provider, url), key.strip())
        if provider in SERVICES and not self._secrets.has(key_name(provider, url)):
            raise ValueError("The key is missing.")
        kept = before.name if provider == before.provider and not key.strip() else ""
        await self._use(provider, url, name.strip() or kept)
        if provider not in SERVICES or self._settings.current.model.name:
            return self._told(await self.ask_a_word())
        try:
            candidates = sensible(provider, await self.models())[:3]
        except ModelError as error:
            if error.why not in {"request", "other"}:
                self.gave_up(error)
                return self._told(error)
            candidates = []  # it keeps no list, so the usual model is asked
        problem = None
        for candidate in candidates or [""]:
            await self._use(provider, url, candidate)
            problem = await self.ask_a_word()
            if problem is None or problem.why not in {"request", "other"}:
                break  # it works, or no other model of this service would do any better
        return self._told(problem)

    async def _use(self, provider: str, url: str, name: str) -> None:
        self._settings.update({"model": {"provider": provider, "url": url, "name": name}})
        await self.reconfigure()

    async def ask_a_word(self) -> ModelError | None:
        """Whether the chosen model answers, found out by asking it. What it says decides whether it is left alone."""
        model = self.model
        if model is None:
            return ModelError("No language model is set up.")
        try:
            async for _ in model.converse(_A_WORD, _A_TOOL, 200):
                pass
        except ModelError as error:
            self.gave_up(error)
            return error
        self.answered()
        return None

    async def again(self) -> dict[str, Any]:
        """“Try again”: somebody has bought credit, the line is back, or the system may ask for the key once more."""
        if isinstance(self.model, Shut):
            self._secrets.ask()
        return self._told(await self.ask_a_word())

    def _told(self, problem: ModelError | None) -> dict[str, Any]:
        return {
            "works": problem is None,
            "why": problem.why if problem else "",
            "problem": str(problem) if problem else "",
            "label": self.model.label if self.model else "",
        }

    async def models(self) -> list[str]:
        """The names of the models that the chosen service offers."""
        chosen = self._settings.current.model
        key, service = self._key(chosen), SERVICES.get(chosen.provider)
        if service is None or not key:
            return []
        asked = (
            Claude(key)
            if chosen.provider == "claude"
            else OpenAICompatible(service.url, "", key, called=service.called)
        )
        try:
            return await asked.models()
        finally:
            await asked.close()

    async def forget_key(self) -> None:
        """Delete the key of the chosen service. Without it the model on this computer thinks, if there is one."""
        chosen = self._settings.current.model
        self._secrets.remove(key_name(chosen.provider, chosen.url))
        if chosen.provider in SERVICES:
            here = next(iter(self._here()), None)
            self._settings.update(
                {"model": {"provider": "local" if here else "none", "url": "", "name": here.id if here else ""}}
            )
        await self.reconfigure()

    # -- who stands in for it -----------------------------------------------------------------

    @property
    def spare(self) -> LanguageModel | None:
        """The model on this computer, for when the chosen one is somewhere else and cannot answer, if the user wants that."""
        if self._fixed or self.model is None or isinstance(self.model, LocalModel):
            return self._spare if self._fixed else None
        if not self._settings.current.model.stand_in:
            return None
        pack = next(iter(self._here()), None)
        if pack is None:
            return None
        if self._spare is None or self._spare_pack != pack.id:
            self._spare, self._spare_pack = self._built_in(pack), pack.id
        return self._spare

    async def _drop_spare(self) -> None:
        spare, self._spare, self._spare_pack = self._spare, None, ""
        if spare is not None:
            await spare.close()

    @property
    def resting(self) -> Rest | None:
        """Why the chosen model is not asked at the moment, if it is not."""
        return self._rest if self._rest and self._clock() < self._rest.until else None

    @property
    def thinks(self) -> LanguageModel | None:
        """Who takes the next request."""
        return (self.spare or self.model) if self.resting else self.model

    def gave_up(self, error: ModelError) -> None:
        """The chosen service could not answer. It is left alone for a while, and not asked again at every request."""
        if self.model is None or (self.model.private and self.spare is None):
            return
        same = self._rest is not None and self._rest.told and self._rest.why == error.why
        told = same or self._clock() - self._told_at.get(error.why, float("-inf")) < _TOLD_FOR
        wait = _LONG if error.why in {"credit", "key", "locked"} else _SHORT
        self._rest = Rest(error.why, str(error), self._clock() + wait, told)
        log.info("The chosen model rests for %.0f seconds: %s", wait, error.why)
        self._lost = self._lost + 1 if error.why == "offline" else 0
        # Where the line seems to be back every time and nothing comes through, it is left alone for the whole minute.
        if 0 < self._lost <= 2:
            self._stop_looking()
            self._looking = asyncio.get_running_loop().create_task(self._look_out(self.model, self._rest))

    async def _look_out(self, model: LanguageModel, rest: Rest) -> None:
        """Wait for the line to come back."""
        for pause in _LOOKS:
            if (reached := await model.reach()) is None:
                return
            if self._rest is not rest or self.model is not model:
                return
            if reached:
                self._rest = None
                self.is_back()
                return
            await asyncio.sleep(pause)

    def _stop_looking(self) -> None:
        looking, self._looking = self._looking, None
        if looking:
            looking.cancel()

    def tell(self, rest: Rest) -> bool:
        """Whether the user is to be told about this now. It counts as told from then on."""
        if rest.told:
            return False
        rest.told, self._told_at[rest.why] = True, self._clock()
        return True

    def answered(self) -> bool:
        """The chosen model has answered. Says whether that is news."""
        before, self._rest, self._lost = self._rest, None, 0
        return before is not None

    @property
    def to_get(self) -> str | None:
        """The model to offer when a service cannot answer, to somebody who wants one on this computer to stand in."""
        wanted = self._settings.current.model.stand_in and self.spare is None and "engine" in PARTS
        return suited(_memory()).pack if wanted else None

    # -- the models on this computer ------------------------------------------------------------

    def _here(self) -> list[Pack]:
        """The models that are downloaded, the one that fits this computer first."""
        fitting = suited(_memory()).pack
        packs = [pack for pack in PACKS.values() if pack.kind == "mind" and self._downloads.ready(pack.id)]
        return sorted(packs, key=lambda pack: pack.id != fitting) if "engine" in PARTS else []

    def better(self) -> Pack | None:
        """The model that fits this computer, for somebody who still has one of an earlier NEXUS."""
        chosen = self._settings.current.model
        pack = PACKS.get(chosen.name) if chosen.provider == "local" else None
        return PACKS[suited(_memory()).pack] if pack and pack.old and "engine" in PARTS else None

    async def upgrade(self) -> bool:
        """Once the better model is here, NEXUS thinks with it, and the old one gives its space back."""
        better, before = self.better(), self._settings.current.model.name
        if better is None or not self._downloads.ready(better.id):
            return False
        self._settings.update({"model": {"name": better.id}})
        await self.reconfigure()
        await self._downloads.remove(before)
        return True

    async def let_go(self, pack: str) -> None:
        """Somebody deletes a model. While its engine runs, Windows would keep the file."""
        if self._spare_pack == pack:
            await self._drop_spare()

    def installed(self) -> list[str]:
        """The names of the models that are downloaded and ready to run on this computer."""
        return [pack.name for pack in self._here()]

    # -- what the window is told ----------------------------------------------------------------

    async def status(self) -> dict[str, Any]:
        model, better, rest, spare = self.model, self.better(), self.resting, self.spare
        chosen = self._settings.current.model
        return {
            "provider": chosen.provider,
            "label": model.label if model else "No language model",
            "private": model.private if model else True,
            "ready": await model.ready() if model else False,
            "awake": model.awake if isinstance(model, LocalModel) else None,
            # Which services have a key. The keys themselves are never told.
            "keys": [name for name, service in SERVICES.items() if self._secrets.has(service.key)],
            "key_saved": self._key(chosen) is not None or self._locked(chosen),
            # The chosen service could not answer: why, for how long it is left alone, and who answers meanwhile.
            "resting": rest
            and {"why": rest.why, "problem": rest.problem, "seconds": round(rest.until - self._clock())},
            "spare": spare.label if spare else None,
            # The built-in model that fits this computer, so that nobody has to choose one from a list.
            "suited": suited(_memory())._asdict(),
            "better": better and {"pack": better.id, "bytes": sum(PARTS[part].bytes for part in better.parts[1:])},
        }

    async def close(self) -> None:
        self._stop_looking()
        if self.model:
            await self.model.close()
        await self._drop_spare()

    # -- meaning ------------------------------------------------------------------------------

    @property
    def can_embed(self) -> bool:
        return self.model is not None and bool(self._settings.current.model.embedder)

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        return await self.model.embed(texts) if self.model else None


def _memory() -> float:
    return psutil.virtual_memory().total / 1024**3
