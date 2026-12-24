"""Where data lives and what the user has chosen."""

import os
from pathlib import Path
from typing import Any, Literal

from platformdirs import user_data_path, user_log_path
from pydantic import BaseModel, ConfigDict, Field

from nexus.infrastructure.database.repositories import SettingsTable


class Paths:
    def __init__(self, home: Path | None = None) -> None:
        stated = os.environ.get("NEXUS_HOME")
        chosen = home or (Path(stated) if stated else None)
        self.data = chosen or user_data_path("NEXUS", appauthor=False)
        self.logs = (chosen / "logs") if chosen else user_log_path("NEXUS", appauthor=False)
        self.database = self.data / "nexus.sqlite3"
        self.models = self.data / "models"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Interface(_Section):
    preset: Literal["eco", "balanced", "high"] = "balanced"
    motion: Literal["system", "full", "reduced"] = "system"
    reply_in: Literal["auto", "en", "fr", "ary"] = "auto"
    name: str = Field(default="", max_length=40)


class ModelChoice(_Section):
    """An optional language model. NEXUS plans and acts without one."""

    provider: Literal["none", "local", "ollama", "openai"] = "none"
    url: str = ""
    name: str = ""
    embedder: str = ""


Speaker = Literal["vega", "nova", "mira", "lyra", "electra", "castor", "atlas", "orion", "altair", "rigel"]


class Voice(_Section):
    microphone: bool = False
    speak: bool = True
    wake_word: bool = False
    device: str = ""
    speed: float = Field(default=1.0, ge=0.6, le=1.8)
    volume: float = Field(default=0.9, ge=0, le=1)
    speaker: Speaker = "atlas"


class Alerts(_Section):
    enabled: bool = True
    cpu: float = Field(default=92, ge=10, le=100)
    memory: float = Field(default=92, ge=10, le=100)
    disk: float = Field(default=95, ge=10, le=100)
    battery: float = Field(default=15, ge=0, le=90)
    hold_seconds: int = Field(default=60, ge=5, le=3600)


class Retention(_Section):
    metrics_days: int = Field(default=7, ge=1, le=90)
    conversations_days: int = Field(default=0, ge=0, le=3650)
    memories_days: int = Field(default=180, ge=0, le=3650)


class Settings(_Section):
    interface: Interface = Field(default_factory=Interface)
    model: ModelChoice = Field(default_factory=ModelChoice)
    voice: Voice = Field(default_factory=Voice)
    alerts: Alerts = Field(default_factory=Alerts)
    retention: Retention = Field(default_factory=Retention)
    editor: str = "auto"
    project_roots: list[str] = Field(default_factory=list, max_length=20)
    file_roots: list[str] = Field(default_factory=list, max_length=40)
    # Off until the user turns them on.
    vision: bool = False
    desktop_control: bool = False
    automations_paused: bool = False


class SettingsStore:
    def __init__(self, table: SettingsTable) -> None:
        self._table = table
        self.current = Settings.model_validate(table.get("settings") or {})

    def reload(self) -> None:
        self.current = Settings.model_validate(self._table.get("settings") or {})

    def update(self, changes: dict[str, Any]) -> Settings:
        """Merge a partial change. An unknown key or a value out of range is refused as a whole."""
        merged = Settings.model_validate(_merge(self.current.model_dump(), changes))
        self._table.set("settings", merged.model_dump(mode="json"))
        self.current = merged
        return merged


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in changes.items():
        existing = merged.get(key)
        merged[key] = _merge(existing, value) if isinstance(existing, dict) and isinstance(value, dict) else value
    return merged
