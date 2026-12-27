"""The language model NEXUS thinks with, if one is set up: which one, and whether it is ready.

What a model is asked, and what it is never allowed to do by itself, is in `application/agent.py`.
"""

import logging
from typing import Any

import psutil

from nexus.infrastructure.downloads import PACKS, PARTS, Downloads, Pack
from nexus.providers.base import LanguageModel
from nexus.providers.choice import context_for, idle_for, suited
from nexus.providers.local import LocalModel
from nexus.providers.ollama import Ollama
from nexus.providers.openai import OpenAICompatible
from nexus.security.secrets import SecretStore
from nexus.settings import SettingsStore

log = logging.getLogger(__name__)


class Mind:
    def __init__(
        self,
        settings: SettingsStore,
        secrets: SecretStore,
        downloads: Downloads,
        model: LanguageModel | None = None,
    ) -> None:
        self._settings, self._secrets, self._downloads = settings, secrets, downloads
        self._fixed = model  # tests hand in their own
        self.model = model
        self._key: tuple[object, ...] = ()
        if model is None:
            self.configure()

    def configure(self) -> None:
        """Follow the settings. The old model is let go by whoever calls this."""
        if self._fixed:
            return
        chosen = self._settings.current.model
        key = self._secrets.get("model_key") if chosen.provider == "openai" else None
        signature = (chosen.provider, chosen.url, chosen.name, chosen.embedder, key)
        if signature == self._key:
            return
        self._key = signature
        match chosen.provider:
            case "local":
                memory = _memory()
                pack = PACKS.get(chosen.name) or PACKS[suited(memory).pack]
                self.model = (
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
            case "ollama":
                room = suited(_memory()).context
                self.model = Ollama(chosen.url, chosen.name, chosen.embedder, context=room) if chosen.name else None
            case "openai":
                self.model = OpenAICompatible(chosen.url, chosen.name, key, chosen.embedder) if chosen.name else None
            case _:
                self.model = None

    async def reconfigure(self) -> None:
        before = self.model
        self.configure()
        if before is not None and before is not self.model:
            await before.close()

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

    def installed(self) -> list[str]:
        """The names of the models that are downloaded and ready to run on this computer."""
        return [pack.name for pack in PACKS.values() if pack.kind == "mind" and self._downloads.ready(pack.id)]

    async def status(self) -> dict[str, Any]:
        model, better = self.model, self.better()
        return {
            "provider": self._settings.current.model.provider,
            "label": model.label if model else "No language model",
            "private": model.private if model else True,
            "ready": await model.ready() if model else False,
            "awake": model.awake if isinstance(model, LocalModel) else None,
            "key_saved": self._secrets.has("model_key"),
            # The built-in model that fits this computer, so that nobody has to choose one from a list.
            "suited": suited(_memory())._asdict(),
            "better": better and {"pack": better.id, "bytes": sum(PARTS[part].bytes for part in better.parts[1:])},
        }

    async def close(self) -> None:
        if self.model:
            await self.model.close()

    # -- meaning ------------------------------------------------------------------------------

    @property
    def can_embed(self) -> bool:
        return self.model is not None and bool(self._settings.current.model.embedder)

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        return await self.model.embed(texts) if self.model else None


def _memory() -> float:
    return psutil.virtual_memory().total / 1024**3
