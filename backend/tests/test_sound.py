"""The microphone and the loudspeaker of this computer: which microphone, what happens when the chosen one is not there,
and a line to the loudspeaker that stays open and knows what went through it."""

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from nexus.infrastructure import sound
from nexus.infrastructure.sound import RATE, SoundError, SystemLoudspeaker, SystemMicrophone, at_16k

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


class Line:
    """An open loudspeaker that takes its sound when a test says so."""

    latency = 0.05

    def __init__(self, library: "Library", **wanted: Any) -> None:
        self.library, self.wanted, self.active, self.heard = library, wanted, False, np.zeros(0, np.float32)

    def start(self) -> None:
        self.active = True

    def take(self, frames: int) -> np.ndarray:
        """What the device gets when it asks for so many samples."""
        out = np.full((frames, 1), 9.0, np.float32)
        try:
            self.wanted["callback"](out, frames, None, None)
        except Library.CallbackStop:
            self.active = False
            self.wanted["finished_callback"]()
        self.heard = np.concatenate([self.heard, out[:, 0]])
        return out[:, 0]

    def abort(self) -> None:
        self.active = False

    def close(self) -> None:
        self.library.closed += 1


class Library:
    """As much of the sound library as NEXUS uses."""

    class PortAudioError(Exception): ...

    class CallbackStop(Exception): ...

    class default:
        hostapi = MME

    systems = ("MME", "Windows DirectSound", "Windows WASAPI")
    usual = 7

    def __init__(self) -> None:
        self.streams: list[Stream] = []
        self.lines: list[Line] = []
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

    def OutputStream(self, **wanted: Any) -> Line:
        self.lines.append(Line(self, **wanted))
        return self.lines[-1]

    def _terminate(self) -> None:
        assert not any(line.active for line in self.lines), "the library is closed under an open loudspeaker"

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


# -- the loudspeaker --------------------------------------------------------------------------

CD = 44_100


def tone(seconds: float, rate: int, hertz: float = 440.0) -> np.ndarray:
    return np.asarray(0.5 * np.sin(2 * np.pi * hertz * np.arange(int(seconds * rate)) / rate), np.float32)


def test_two_sentences_go_through_one_line(library: Library) -> None:
    """A line that is opened anew brings each sentence back to the microphone after another time."""
    loudspeaker, over = SystemLoudspeaker(), []
    loudspeaker.play(tone(0.1, CD), CD, 1.0, lambda: over.append(1))
    line = library.lines[0]
    for _ in range(20):
        line.take(CD // 100)
    loudspeaker.play(tone(0.1, CD), CD, 1.0, lambda: over.append(2))
    for _ in range(20):
        line.take(CD // 100)
    assert (len(library.lines), over) == (1, [1, 2])


def test_a_sound_is_over_when_its_last_sample_has_left(library: Library) -> None:
    loudspeaker, over = SystemLoudspeaker(), []
    loudspeaker.play(tone(0.1, CD), CD, 1.0, lambda: over.append(1))
    for _ in range(10):
        library.lines[0].take(CD // 100)
    assert not over, "the device still holds the last twentieth of a second"
    for _ in range(6):
        library.lines[0].take(CD // 100)
    assert over == [1]


@pytest.mark.parametrize("rate", [CD, 24_000, RATE])
def test_it_tells_what_went_out_sample_by_sample(library: Library, rate: int) -> None:
    """The canceller subtracts this from the microphone, so it has to be what was heard, and not a moment beside it."""
    loudspeaker = SystemLoudspeaker()
    loudspeaker.play(tone(0.3, rate), rate, 0.8, lambda: None)
    line, told = library.lines[0], []
    for index, frames in enumerate((331, 882, 17, 1200, 640) * 12):
        line.take(frames)
        if index % 3 == 1:
            told.append(loudspeaker.sent())
        if index == 30:
            loudspeaker.play(tone(0.2, rate, 700.0), rate, 0.5, lambda: None)
    told.append(loudspeaker.sent())
    whole = np.concatenate(told)
    assert len(whole) == len(line.heard) * RATE // rate
    slower = at_16k(line.heard, rate)[: len(whole)]
    assert float(np.abs(whole - slower)[: len(slower)].max()) < 0.03
    assert len(loudspeaker.sent()) == 0, "it is told once"


def test_told_to_stop_it_is_silent_from_the_next_sample_on(library: Library) -> None:
    loudspeaker, over = SystemLoudspeaker(), []
    loudspeaker.play(tone(1.0, CD), CD, 1.0, lambda: over.append(1))
    line = library.lines[0]
    line.take(CD // 10)
    loudspeaker.stop()
    assert over == [1]
    assert not line.take(CD // 10).any()
    out = loudspeaker.sent()
    assert out[: RATE // 11].any() and not out[RATE // 10 + 1 :].any(), "what was not played is not told"
    loudspeaker.stop()
    assert over == [1], "it is over once"


def test_the_line_closes_when_nothing_more_is_said(library: Library) -> None:
    loudspeaker = SystemLoudspeaker()
    loudspeaker.play(tone(0.1, CD), CD, 1.0, lambda: None)
    line = library.lines[0]
    for second in range(64):
        if line.active:
            line.take(CD)
        # A conversation waits for the next sentence that long, and the line is the same one when it comes.
        assert line.active or second > 45
    assert not line.active
    assert len(loudspeaker.sent()) == 0
    loudspeaker.play(tone(0.1, CD), CD, 1.0, lambda: None)
    assert len(library.lines) == 2 and library.closed == 1, "the old one was put away"


def test_a_device_that_goes_away_does_not_leave_nexus_waiting(library: Library) -> None:
    loudspeaker, over = SystemLoudspeaker(), []
    loudspeaker.play(tone(1.0, CD), CD, 1.0, lambda: over.append(1))
    library.lines[0].active = False
    library.lines[0].wanted["finished_callback"]()
    assert over == [1]


def test_a_microphone_is_looked_for_with_no_line_open(library: Library) -> None:
    """The sound library finds a new headset only when it is started again, and that takes open lines with it."""
    loudspeaker = SystemLoudspeaker()
    loudspeaker.play(tone(1.0, CD), CD, 1.0, lambda: None)
    assert opened(library, "") is None
    assert not library.lines[0].active


@pytest.mark.parametrize("rate", [24_000, 44_100])
def test_on_a_mac_both_lines_ask_for_pieces_of_one_size(
    library: Library, monkeypatch: pytest.MonkeyPatch, rate: int
) -> None:
    """Measured on a Mac with one device for both: with any other size, the first sound ended the microphone."""
    monkeypatch.setattr(sound.sys, "platform", "darwin")
    opened(library, "")
    SystemLoudspeaker().play(np.zeros(rate, np.float32), rate, 1, lambda: None)
    asked = [(line.wanted["blocksize"], line.wanted["latency"]) for line in (library.streams[-1], library.lines[-1])]
    assert asked[0] == asked[1]


def test_a_sound_at_another_rate_is_neither_early_nor_late() -> None:
    slower = at_16k(tone(0.5, CD, 1000.0), CD)
    wanted = tone(0.5, RATE, 1000.0)
    assert len(slower) == len(wanted)
    assert float(np.abs(slower - wanted)[200:-200].max()) < 0.01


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


@pytest.mark.parametrize("rate", [CD, 24_000])
def test_what_follows_is_heard_without_a_gap(library: Library, rate: int) -> None:
    """A sentence comes in parts. Put together again they are the sentence, also in what is told to the canceller."""
    loudspeaker, over = SystemLoudspeaker(), []
    whole = tone(0.6, rate)
    parts = np.split(whole, [rate // 5, rate // 2])
    loudspeaker.play(parts[0], rate, 1.0, lambda: over.append(1))
    line, told = library.lines[0], []
    for index, frames in enumerate((331, 882, 17, 1200, 640) * 14):
        if index == 3:
            loudspeaker.follow(parts[1], rate, 1.0, lambda: over.append(2))
            loudspeaker.follow(parts[2], rate, 1.0, lambda: over.append(3))
        line.take(frames)
        told.append(loudspeaker.sent())
    begin = int(np.flatnonzero(line.heard)[0]) - int(np.flatnonzero(whole)[0])
    assert np.abs(line.heard[begin : begin + len(whole)] - whole).max() < 1e-6
    assert over == [1, 2, 3] and len(library.lines) == 1
    slower, out = at_16k(line.heard, rate), np.concatenate(told)
    assert float(np.sqrt(((out - slower[: len(out)])[: len(slower)] ** 2).mean())) < 0.01


def test_what_comes_too_late_begins_at_once(library: Library) -> None:
    loudspeaker, over = SystemLoudspeaker(), []
    loudspeaker.play(tone(0.1, CD), CD, 1.0, lambda: over.append(1))
    line = library.lines[0]
    for _ in range(30):
        line.take(CD // 100)
    assert over == [1]
    loudspeaker.follow(tone(0.1, CD), CD, 1.0, lambda: over.append(2))
    assert line.take(CD // 50).any()


def test_stop_ends_what_was_to_follow_as_well(library: Library) -> None:
    loudspeaker, over = SystemLoudspeaker(), []
    loudspeaker.play(tone(0.5, CD), CD, 1.0, lambda: over.append(1))
    loudspeaker.follow(tone(0.5, CD), CD, 1.0, lambda: over.append(2))
    library.lines[0].take(CD // 10)
    loudspeaker.stop()
    assert over == [1, 2] and not library.lines[0].take(CD).any()
    assert not loudspeaker.sent()[RATE // 10 + 1 :].any()
