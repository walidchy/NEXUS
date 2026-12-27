"""The language model NEXUS thinks with, if one is set up: which one, and whether it is ready.

What a model is asked, and what it is never allowed to do by itself, is in `application/agent.py`.
"""

import logging
from typing import Any

import psutil

from nexus.infrastructure.downloads import PACKS, Downloads
from nexus.providers.base import LanguageModel
from nexus.providers.choice import context_for, suited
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
                memory = psutil.virtual_memory().total / 1024**3
                pack = PACKS.get(chosen.name) or PACKS[suited(memory).pack]
                has_engine = "engine" in self._downloads_parts()
                self.model = (
                    LocalModel(
                        self._downloads.path("engine"),
                        self._downloads.path(pack.parts[1]),
                        f"Built-in · {pack.name}",
                        context=context_for(pack.id, memory),
                    )
                    if has_engine
                    else None
                )
            case "ollama":
                room = suited(psutil.virtual_memory().total / 1024**3).context
                self.model = Ollama(chosen.url, chosen.name, chosen.embedder, context=room) if chosen.name else None
            case "openai":
                self.model = OpenAICompatible(chosen.url, chosen.name, key, chosen.embedder) if chosen.name else None
            case _:
                self.model = None

    @staticmethod
    def _downloads_parts() -> set[str]:
        from nexus.infrastructure.downloads import PARTS

        return set(PARTS)

    async def reconfigure(self) -> None:
        before = self.model
        self.configure()
        if before is not None and before is not self.model:
            await before.close()

    def installed(self) -> list[str]:
        """The names of the models that are downloaded and ready to run on this computer."""
        return [pack.name for pack in PACKS.values() if pack.kind == "mind" and self._downloads.ready(pack.id)]

    async def status(self) -> dict[str, Any]:
        model = self.model
        return {
            "provider": self._settings.current.model.provider,
            "label": model.label if model else "No language model",
            "private": model.private if model else True,
            "ready": await model.ready() if model else False,
            "awake": model.awake if isinstance(model, LocalModel) else None,
            "key_saved": self._secrets.has("model_key"),
            # The built-in model that fits this computer, so that nobody has to choose one from a list.
            "suited": suited(psutil.virtual_memory().total / 1024**3)._asdict(),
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
