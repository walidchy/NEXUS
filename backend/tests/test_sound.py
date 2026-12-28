"""Opening the microphone of this computer: which one, and what happens when the chosen one is not there."""

from types import SimpleNamespace
from typing import Any

import numpy as np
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
    {"name": "Speakers (Realtek(R) Audio)", "hostapi": WASAPI, "max_input_channels": 0},
    {"name": "Microphone (Realtek(R) Audio)", "hostapi": WASAPI, "max_input_channels": 2},
    {"name": "Microphone Array (Intel® Smart Sound Technology)", "hostapi": WASAPI, "max_input_channels": 4},
    {"name": "Microphone Array (Intel® Smart ", "hostapi": MME, "max_input_channels": 4},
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

    systems = ("MME", "Windows DirectSound", "Windows WASAPI")
    usual = 7

    def __init__(self) -> None:
        self.streams: list[Stream] = []
        self.closed = 0

    def query_devices(self, number: int | None = None) -> Any:
        return DEVICES if number is None else DEVICES[number]

    def query_hostapis(self, number: int | None = None) -> Any:
        systems = [{"name": name, "default_input_device": self.usual} for name in self.systems]
        return systems if number is None else systems[number]

    def WasapiSettings(self, auto_convert: bool) -> SimpleNamespace:
        assert auto_convert, "the device has a rate of its own"
        return SimpleNamespace(_streaminfo=SimpleNamespace(streamOption=0))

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
        "Microphone Array (Intel® Smart ",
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


# -- the same microphone, before the computer cleans its sound ----------------------------------------------------


def opened_twice(device: str = "") -> tuple[SystemMicrophone, bool, list[Any]]:
    heard: list[Any] = []
    microphone = SystemMicrophone()
    return microphone, microphone.open(device, lambda block: None, lambda: None, heard.append), heard


@pytest.mark.parametrize(
    ("chosen", "number"),
    [("", 7), ("Microphone (Realtek(R) Audio)", 7), ("Microphone Array (Intel® Smart ", 8), ("Headset (gone)", 7)],
)
def test_the_microphone_is_opened_a_second_time_without_its_cleaning(
    library: Library, chosen: str, number: int
) -> None:
    """In the newer sound system of Windows, where the names are whole, and at the rate the detectors need."""
    microphone, there, heard = opened_twice(chosen)
    assert there
    _, plain = library.streams
    assert (plain.wanted["device"], plain.wanted["samplerate"], plain.running) == (number, 16_000, True)
    assert plain.wanted["extra_settings"]._streaminfo.streamOption == 1, "without the effects of the driver"
    plain.wanted["callback"](np.arange(4, dtype=np.int16).tobytes(), 4, None, None)
    assert heard[0].tolist() == [0, 1, 2, 3]
    microphone.close()
    assert not any(stream.running for stream in library.streams) and library.closed == 2


def test_without_such_a_line_the_microphone_is_open_all_the_same(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A headset that the newer system does not know: another microphone is not listened to instead.
    assert not opened_twice("Headset (Buds)")[1]
    # A driver that refuses.
    begin = Stream.start

    def refuse(self: Stream) -> None:
        if "extra_settings" in self.wanted:
            raise Library.PortAudioError("Unanticipated host error [PaErrorCode -9999]")
        begin(self)

    monkeypatch.setattr(Stream, "start", refuse)
    microphone, there, _ = opened_twice()
    assert not there and library.streams[-2].running
    microphone.close()
    # Linux and macOS have no such system, and a computer may have it and no microphone in it.
    monkeypatch.setattr(Library, "usual", -1)
    assert not opened_twice()[1]
    monkeypatch.setattr(Library, "systems", ("ALSA", "JACK", "PulseAudio"))
    assert not opened_twice()[1]
