"""Whether somebody who fell silent has finished, or only looks for the next word.

Two things tell it. The voice: it falls at the end of a sentence, and hangs in the middle of one. A small network hears
that, in any language. And the words: nobody ends a sentence with “and”, “because” or “dyal”. Together they say how
long the silence has to be before NEXUS takes its turn: short after a whole order, long after half of one.

The network is Smart Turn v3.2 by Daily (BSD-2-Clause, see `models/ending.LICENSE`). It gets the last eight seconds as
the picture of sound that Whisper uses, which is made here with numpy.
"""

import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import numpy as np

from nexus.domain.language.text import fold

MODEL = Path(__file__).parent / "models" / "ending.onnx"
_RATE, _FFT, _HOP, _BANDS, _SECONDS = 16_000, 400, 160, 80, 8

# Seconds of silence after the last word. Whoever goes on before they are over is still saying the same sentence.
AT_ONCE = 0.0  # “stop”, “yes”, and what ends with “safi”: as soon as it has been read
_SURE = 0.8  # the voice has clearly come to its end
_LIKELY = 1.2
_OPEN = 2.2  # the voice hangs: the next word is being looked for
_HANGS = 2.8  # the last word asks for another one
# Without the network, what is left is the words.
_WHOLE, _UNKNOWN = 0.9, 1.5


def _slaney() -> np.ndarray:
    """The bands of the mel scale as Whisper has them: straight up to 1000 Hz, and logarithmic above."""

    def mel(hertz: np.ndarray) -> np.ndarray:
        above = 15 + np.log(np.maximum(hertz, 1e-9) / 1000) * 27 / np.log(6.4)
        height: np.ndarray = np.where(hertz < 1000, 3 * hertz / 200, above)
        return height

    def hertz(mel: np.ndarray) -> np.ndarray:
        pitch: np.ndarray = np.where(mel < 15, 200 * mel / 3, 1000 * np.exp(np.log(6.4) / 27 * (mel - 15)))
        return pitch

    edges = hertz(np.linspace(0.0, float(mel(np.array(_RATE / 2))), _BANDS + 2))
    lines = np.linspace(0, _RATE / 2, _FFT // 2 + 1)
    up = (lines[None] - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    down = (edges[2:, None] - lines[None]) / (edges[2:] - edges[1:-1])[:, None]
    bank: np.ndarray = np.maximum(0, np.minimum(up, down)) * (2 / (edges[2:] - edges[:-2]))[:, None]
    return bank.astype(np.float32)


_BANK, _WINDOW = _slaney(), np.hanning(_FFT + 1)[:-1].astype(np.float32)


def picture(sound: np.ndarray) -> np.ndarray:
    """The last eight seconds, with silence before them if there is less."""
    whole = _RATE * _SECONDS
    last = np.asarray(sound, np.float32)[-whole:]
    last = np.pad(last, (whole - len(last), 0))
    last = (last - last.mean()) / np.sqrt(last.var() + 1e-7)
    last = np.pad(last, _FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(last, _FFT)[::_HOP][: whole // _HOP]
    power = np.abs(np.fft.rfft(frames * _WINDOW, axis=1)).astype(np.float32) ** 2
    log = np.log10(np.maximum(power @ _BANK.T, 1e-10)).T
    log = np.maximum(log, log.max() - 8)
    made: np.ndarray = ((log + 4) / 4).astype(np.float32)
    return made[None]


class Ending:
    """Loaded with the first sentence of a conversation, and out of the memory after the last."""

    def __init__(self, file: Path = MODEL) -> None:
        self._file, self._net, self._lock = file, None, threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._net is not None

    def load(self) -> Any:
        if self._net is None and self._file.is_file():
            import onnxruntime

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.log_severity_level = 3
            self._net = onnxruntime.InferenceSession(str(self._file), options, providers=["CPUExecutionProvider"])
        return self._net

    def close(self) -> None:
        with self._lock:
            self._net = None

    def chance(self, sound: np.ndarray) -> float | None:
        """How likely it is, from 0 to 1, that this was the end. None in a build without the network."""
        with self._lock:
            net = self.load()
            if net is None:
                return None
            return float(net.run(None, {net.get_inputs()[0].name: picture(sound)})[0].reshape(-1)[0])


def _words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[\w']+", text))


# Words nobody ends with, in the three languages and as each hearing writes them.
_ASK_FOR_MORE = _words(
    """a an the and or but because if of than my your our their i i'm i'd i'll i've we'll we're let's um uh uhm erm hmm
    un une des du de d' l' et ou mais donc parce que qu' si mon ma mes ton ta tes ses notre votre leur ce cet cette ces au
    aux je j' tres euh heu ben
    w o u wla ola bach bash dyal d f 3la m3a mn men l li ila 7it hit 7ta had dak dik chi ya3ni
    و أو ولا باش ديال د ف في على مع من ل اللي إلا الا حيت حتى هاد داك ديك شي يعني"""
)
# Words that mostly ask for another one, and sometimes end: “turn it on”, “fais-le”, “gol liya ana”.
_MAY_ASK_FOR_MORE = _words(
    """to in at by for from into about with without as on is are was were be can could will would should when while whose
    his its he's she's you're then so
    le la les a en comme qui quand avec sans pour par dans sur sous chez vers son tu il elle on nous vous est sont puis plus
    fi wa7ed wahed ana لي واحد أنا انا"""
)
# Words with which a sentence goes on after a pause. A name that follows one keeps its capital letter.
_GOES_ON = _words(
    """called named with on in for to from of about and the a my
    appelé appelée appele appelee nommé nommée nomme nommee qui avec sur dans pour de du des le la les un une mon ma
    smito smitou smiytha b f l mn dyal"""
)
# “…, safi” says that one is done. It ends what comes before it, and is not part of the order.
_DONE = re.compile(r"(?i)[\s,.،]+(?:safi|safy|saafi|صافي|صافى)\W*$")


def without_done(text: str) -> tuple[str, bool]:
    """The sentence without the “safi” at its end, and whether there was one. Alone, or after one word, it stays."""
    if (found := _DONE.search(text)) and len(text[: found.start()].split()) >= 2:
        return text[: found.start()].rstrip(" ,،"), True
    return text, False


def hangs(text: str) -> Literal["no", "perhaps", "yes"]:
    """Whether the last word asks for another one, or the hearing itself wrote that the sentence goes on."""
    if re.search(r"(?:[,،:;–-]|\.\.\.|…)\s*$", text):
        return "yes"
    words = re.findall(r"[^\W_]+(?:'[^\W_]*)?", text.lower())
    last = {words[-1], fold(words[-1])} if words else set()
    return "yes" if last & _ASK_FOR_MORE else "perhaps" if last & _MAY_ASK_FOR_MORE else "no"


def mended(text: str, begun: Callable[[str], bool]) -> str:
    """“Create a folder. Called Work.” The hearing writes a full stop at every pause. After an order that does not say yet
    what it is about there is none: whoever paused there was still in the middle of the sentence."""
    first, *rest = re.split(r"(?<=[.!?…؟])\s+", text)
    whole = [first]
    for part in rest:
        if begun(whole[-1]):
            word = part.split()[0]
            small = word.casefold() if fold(word) in _GOES_ON else word
            whole[-1] = f"{whole[-1].rstrip(' .!?…؟')} {small}{part[len(word) :]}"
        else:
            whole.append(part)
    return " ".join(whole)


def patience(chance: float | None, text: str, whole: bool, begun: bool = False) -> float:
    """How long the silence has to be before this sentence is taken as finished. `whole` is an order that can be read
    to its last word, and `begun` one that does not say yet what it is about: “create a folder”."""
    if without_done(text)[1]:
        return AT_ONCE
    open_end = hangs(text)
    if open_end == "yes" or begun:
        return _HANGS
    if chance is None:
        return _WHOLE if whole else _OPEN if open_end == "perhaps" else _UNKNOWN
    if chance >= 0.85:
        return _SURE
    if open_end == "perhaps" and not whole:
        return _HANGS
    if chance >= 0.5:
        return _SURE if whole else _LIKELY
    return _LIKELY if whole else _OPEN
