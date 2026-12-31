"""Where data lives and what the user has chosen."""

import copy
import os
import sys
from pathlib import Path
from typing import Any, Literal

from platformdirs import user_data_path
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nexus.domain.plan import Trust
from nexus.domain.services import service_at
from nexus.infrastructure.database.repositories import SettingsTable

# On Windows, programs of one user are installed in the same place as their data. This name keeps the two apart:
# an update replaces the program and never touches the data, and the uninstaller removes it only when asked.
_FOLDER = "com.walidchyboub.nexus" if os.name == "nt" else "NEXUS"


class Paths:
    """One folder holds everything NEXUS keeps: the database, its backups, the models and the logs."""

    def __init__(self, home: Path | None = None) -> None:
        stated = os.environ.get("NEXUS_HOME")
        chosen = home or (Path(stated) if stated else None)
        self.data = chosen or user_data_path(_FOLDER, appauthor=False)
        self.logs = self.data / "logs"
        self.database = self.data / "nexus.sqlite3"
        self.models = self.data / "models"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Interface(_Section):
    reply_in: Literal["auto", "en", "fr", "ary"] = "auto"
    name: str = Field(default="", max_length=40)


class ModelChoice(_Section):
    """An optional language model. NEXUS plans and acts without one."""

    provider: Literal["none", "local", "ollama", "claude", "openai", "gemini", "service"] = "none"
    # Of Ollama and of another service. NEXUS knows where the others are.
    url: str = ""
    name: str = ""
    embedder: str = ""
    # Whether the model on this computer answers when the chosen service cannot. Whoever gave NEXUS a key chose who
    # thinks, so nobody else does until they say so.
    stand_in: bool = False


Speaker = Literal["george", "atlas", "castor", "vega", "nova"]
# The voices there were until 0.8, and the one that comes nearest to each among those that stayed.
_NEAREST = {"mira": "vega", "electra": "vega", "lyra": "nova", "orion": "atlas", "rigel": "atlas", "altair": "castor"}


Hears = Literal["european", "darija"]
WakePhrase = Literal["hey_jarvis", "wake_up_jarvis", "fi9_jarvis", "hey_nexus"]


# What a new installation of 0.3 listened for.
_THREE_PHRASES = ["hey_jarvis", "wake_up_jarvis", "hey_nexus"]
# Which generation of defaults this version writes its settings with. See `readable`.
_WRITTEN = 9


class Voice(_Section):
    # Off means that nothing opens the microphone. Everything below needs it.
    microphone: bool = False
    speak: bool = True
    wake_word: bool = False
    # The ways people call it by its first name, in English and in Darija. None was heard by mistake in three hours of
    # music, television and rooms (`scripts/wake`).
    phrases: tuple[WakePhrase, ...] = Field(default=("hey_jarvis", "wake_up_jarvis", "fi9_jarvis"), max_length=8)
    # Turned on together with the name, when the user says yes to hands-free.
    claps: bool = False
    greeting: bool = True
    chime: bool = True
    device: str = ""
    speed: float = Field(default=1.0, ge=0.6, le=1.8)
    volume: float = Field(default=0.9, ge=0, le=1)
    # George speaks English only. What is said in another language, and all of it until his part is here, says Atlas.
    speaker: Speaker = "george"
    # What the user speaks: English or French, or Darija with both of them in it. Each has a hearing of its own.
    hears: Hears = "european"
    # The window that comes when NEXUS is called: the small one over any application, or the whole one.
    shows: Literal["small", "full"] = "small"


class Alerts(_Section):
    enabled: bool = True


class Retention(_Section):
    # Days a conversation is kept after its last word, with the plans that came from it. 0 keeps it until the
    # user deletes it.
    conversations_days: int = Field(default=30, ge=0, le=3650)


class Home(_Section):
    """The place whose weather is meant when none is named."""

    name: str = Field(default="", max_length=80)
    latitude: float = Field(default=0, ge=-90, le=90)
    longitude: float = Field(default=0, ge=-180, le=180)


class CalendarName(_Section):
    """A calendar that is connected. Its secret address is in the keyring, under this id."""

    id: str = Field(max_length=16)
    name: str = Field(max_length=80)


class YourDay(_Section):
    # The address of the mailbox, and its server where the address does not say it. The password is in the keyring.
    mail: str = Field(default="", max_length=254)
    mail_server: str = Field(default="", max_length=253)
    calendars: tuple[CalendarName, ...] = Field(default=(), max_length=6)
    place: Home = Field(default_factory=Home)


# On a Mac, Control and Option with the space bar change the language of the keyboard.
_HELD = "Option+Shift" if sys.platform == "darwin" else "Ctrl+Alt"


class Settings(_Section):
    interface: Interface = Field(default_factory=Interface)
    model: ModelChoice = Field(default_factory=ModelChoice)
    voice: Voice = Field(default_factory=Voice)
    day: YourDay = Field(default_factory=YourDay)
    alerts: Alerts = Field(default_factory=Alerts)
    retention: Retention = Field(default_factory=Retention)
    editor: str = "auto"
    shortcut: str = Field(default=f"{_HELD}+Space", max_length=40)
    # The emergency stop, from any application: every plan ends, and NEXUS stops talking.
    stop_shortcut: str = Field(default=f"{_HELD}+Backspace", max_length=40)
    start_with_system: bool = False
    project_roots: list[str] = Field(default_factory=list, max_length=20)
    file_roots: list[str] = Field(default_factory=list, max_length=40)
    # Off until the user turns them on.
    vision: bool = False
    desktop_control: bool = False
    # For a trial of the voice: until this moment, at most a day ahead, the words NEXUS hears are written to its
    # log next to what it did with them, with three seconds of sound around every call. Empty, they never are.
    keep_heard_until: str = Field(default="", max_length=40)
    automations_paused: bool = False
    # How much is done without asking first. The rules are in `nexus.security.policy`.
    trust: Trust = "ask"
    # Whether the user ever made that choice. Somebody who did not is offered it once, where NEXUS asks.
    trust_chosen: bool = False
    # Every setting is saved with the others, chosen or not. This says what the ones nobody chose were at the time.
    written: int = _WRITTEN


class SettingsStore:
    def __init__(self, table: SettingsTable) -> None:
        self._table = table
        self.current = readable(table.get("settings") or {})

    def reload(self) -> None:
        self.current = readable(self._table.get("settings") or {})

    def update(self, changes: dict[str, Any]) -> Settings:
        """Merge a partial change. An unknown key or a value out of range is refused as a whole."""
        merged = Settings.model_validate(_merge(self.current.model_dump(), changes))
        self._table.set("settings", merged.model_dump(mode="json"))
        self.current = merged
        return merged


def readable(saved: dict[str, Any]) -> Settings:
    """Settings written by any version. What this one does not accept takes its default, and the rest is kept."""
    kept = copy.deepcopy(saved)
    voice, model = kept.get("voice"), kept.get("model")
    before = written if isinstance(written := kept.get("written"), int) else 0
    if isinstance(model, dict) and before < 8 and model.get("provider") == "openai":
        # Until 0.6 there was one choice, "A service", for whatever address stood beside it. None was OpenAI's.
        url = str(model.get("url") or "")
        model["provider"] = service_at(url) if url else "openai"
        if model["provider"] != "service":
            model["url"] = ""
    if isinstance(voice, dict) and before < 7:
        if voice.get("phrases") == ["hey_jarvis"]:
            # What 0.4 to 0.6 listened for by themselves. “Wake up Jarvis” and “Fi9 Jarvis” came with 0.7.
            del voice["phrases"]
        if voice.get("wake_word") is True and voice.get("claps") is False:
            # Whoever said yes to hands-free was never offered the claps, and wondered why nothing happened.
            voice["claps"] = True
    if isinstance(voice, dict) and before < 9 and voice.get("speaker") == "atlas":
        # The voice of a new installation until 0.7. Where nobody chose another one, George took his place.
        del voice["speaker"]
    if isinstance(voice, dict) and voice.get("speaker") in _NEAREST:
        voice["speaker"] = _NEAREST[voice["speaker"]]
    if kept:
        kept["written"] = _WRITTEN
    if isinstance(voice, dict) and voice.get("phrases") == _THREE_PHRASES:
        # Every setting is saved with the others, so these hold the three phrases of 0.3 although nobody chose
        # them: they were only what a new installation listened for at the time.
        del voice["phrases"]
    retention = kept.get("retention")
    if isinstance(retention, dict) and "metrics_days" in retention and retention.get("conversations_days") == 0:
        # Written before 0.6, where 0 was what a new installation held and nothing was ever deleted. Nobody
        # chose it, so it becomes the thirty days of today. "Until I delete them" can be chosen in Settings.
        del retention["conversations_days"]
    if kept and "trust_chosen" not in kept and kept.get("trust") in {"trusted", "full"}:
        # Written by 0.2.0, which did not record the choice. Nobody is asked less without having chosen it.
        kept["trust_chosen"] = True
    if kept.get("trust") == "trusted":
        # Until 0.4 there were two levels above asking. They are one now: everything runs, and what cannot
        # be undone is asked once. That is what "trusted" meant, and less than the old "full" allowed.
        kept["trust"] = "full"
    while True:
        try:
            return Settings.model_validate(kept)
        except ValidationError as error:
            # From the end, so that removing one item of a list does not move the next one.
            places = {problem["loc"] for problem in error.errors()}
            ordered = sorted(places, key=lambda place: [str(step).rjust(8) for step in place], reverse=True)
            removed = [_remove(kept, place) for place in ordered]
            if not any(removed):
                return Settings()


def _remove(kept: Any, place: tuple[int | str, ...]) -> bool:
    for step in place[:-1]:
        try:
            kept = kept[step]
        except (KeyError, IndexError, TypeError):
            return False
    try:
        del kept[place[-1]]
    except (KeyError, IndexError, TypeError):
        return False
    return True


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in changes.items():
        existing = merged.get(key)
        merged[key] = _merge(existing, value) if isinstance(existing, dict) and isinstance(value, dict) else value
    return merged
