"""Opening the microphone of this computer: which one, and what happens when the chosen one is not there."""

from typing import Any

import pytest

from nexus.infrastructure import sound
from nexus.infrastructure.sound import SoundError, SystemMicrophone

# What Windows reports: every microphone once for each of its sound systems, and the first system cuts long names.
MME, DIRECT, WASAPI = 0, 1, 2
DEVICES = [
    {"name": "Microsoft Sound Mapper - Input", "hostapi": MME, "max_input_channels": 2},
    {"name": "Microphone (Realtek(R) Audio)", "hostapi": MME, "max_input_channels": 2},
    {"name": "Headset (Buds)", "hostapi": MME, "max_input_channels": 1},
    {"name": "Speakers (Realtek(R) Audio)", "hostapi": MME, "max_input_channels": 0},
    {"name": "Microphone (Realtek(R) Audio)", "hostapi": DIRECT, "max_input_channels": 2},
    {"name": "Headset (Buds)", "hostapi": DIRECT, "max_input_channels": 1},
    {"name": "Microphone (Realtek(R) Audio)", "hostapi": WASAPI, "max_input_channels": 2},
]


class Stream:
    def __init__(self, library: "Library", **wanted: Any) -> None:
        self.library, self.wanted, self.running = library, wanted, False

    def start(self) -> None:
        device = self.wanted["device"]
        if isinstance(device, str):
            # What the library does with a name: several microphones fit it, or none does.
            fits = [d for d in DEVICES if d["max_input_channels"] and device.lower() in d["name"].lower()]
            raise ValueError(
                f"Multiple input devices found for {device!r}" if fits else f"No input device matching {device!r}"
            )
        self.running = True

    def abort(self) -> None:
        self.running = False

    def close(self) -> None:
        self.library.closed += 1


class Library:
    """As much of the sound library as NEXUS uses."""

    class PortAudioError(Exception): ...

    class default:
        hostapi = MME

    def __init__(self) -> None:
        self.streams: list[Stream] = []
        self.closed = 0

    def query_devices(self) -> list[dict[str, Any]]:
        return DEVICES

    def query_hostapis(self, number: int) -> dict[str, str]:
        return {"name": ["MME", "Windows DirectSound", "Windows WASAPI"][number]}

    def RawInputStream(self, **wanted: Any) -> Stream:
        self.streams.append(Stream(self, **wanted))
        return self.streams[-1]

    def _terminate(self) -> None: ...

    def _initialize(self) -> None: ...


@pytest.fixture
def library(monkeypatch: pytest.MonkeyPatch) -> Library:
    fake = Library()
    monkeypatch.setattr(sound, "_library", lambda: fake)
    return fake


def opened(library: Library, device: str) -> Any:
    microphone = SystemMicrophone()
    microphone.open(device, lambda block: None, lambda: None)
    assert library.streams[-1].running
    return library.streams[-1].wanted["device"]


def test_without_a_choice_the_usual_microphone_is_opened(library: Library) -> None:
    assert opened(library, "") is None


def test_the_chosen_microphone_is_found_among_its_namesakes(library: Library) -> None:
    """Windows lists it three times. Given only the name, the library refuses to choose."""
    assert opened(library, "Microphone (Realtek(R) Audio)") == 1
    assert opened(library, "Headset (Buds)") == 2


@pytest.mark.parametrize("kept", ["default", "communications", "a1b2c3d4e5f6", "Headset (unplugged)"])
def test_a_name_from_another_time_opens_the_usual_microphone(library: Library, kept: str) -> None:
    """Version 0.1 kept the word a browser uses for "the usual one". On Windows no microphone has that name."""
    assert opened(library, kept) is None


def test_a_loudspeaker_is_not_a_microphone(library: Library) -> None:
    assert opened(library, "Speakers (Realtek(R) Audio)") is None


def test_the_list_holds_each_microphone_once(library: Library) -> None:
    assert SystemMicrophone().devices() == [
        "Microsoft Sound Mapper - Input",
        "Microphone (Realtek(R) Audio)",
        "Headset (Buds)",
    ]


def test_every_microphone_of_the_list_can_be_opened(library: Library) -> None:
    for name in SystemMicrophone().devices():
        assert isinstance(opened(library, name), int)


def test_a_microphone_that_does_not_open_says_why(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: Stream) -> None:
        raise Library.PortAudioError("Error opening RawInputStream: Invalid number of channels [PaErrorCode -9998]")

    monkeypatch.setattr(Stream, "start", refuse)
    with pytest.raises(SoundError, match="No microphone is connected"):
        SystemMicrophone().open("", lambda block: None, lambda: None)
