"""How George says what is written: figures, short forms, names of programs, and words that are in no list."""

from pathlib import Path

import pytest

from nexus.voice.george import _AT_ONCE, _in_breaths
from nexus.voice.pronounce import Pronunciation, by_its_spelling, in_words, written_out

# As in the real list, which has 190,000 of them.
LISTED = """\
open ˈ Q p ᵊ n
file f ˈ I l
read ɹ ˈ iː d
reader ɹ ˈ iː d ə
i ˈ I
have h a v
it ɪ t
end ˈ ɛ n d
back b ˈ a k
start s t ˈ ɑ ː t
save s ˈ A v
stop s t ˈ ɒ p
story s t ˈ ɔ ː ɹ i
box b ˈ ɒ k s
store s t ˈ ɔ ː
cut k ˈ ʌ t
gigabyte ɡ ˈ ɪ ɡ ə b I t
code k ˈ Q d
warning w ˈ ɔ ː n ɪ ŋ
close k l ˈ Q s
will w ɪ l
"""


@pytest.fixture
def say(tmp_path: Path) -> Pronunciation:
    listed = tmp_path / "words.txt"
    listed.write_text(LISTED, encoding="utf-8", newline="\n")  # as it comes, on Windows too
    return Pronunciation(listed)


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("It is 16:10.", "It is sixteen ten."),
        ("At 4:05 PM", "At four oh five PM"),
        ("at 10:00", "at ten o'clock"),
        ("On 28 December 2026", "On the twenty eighth of December twenty twenty six"),
        ("December 28, 2026", "December twenty eighth twenty twenty six"),
        (
            "since 1999, in 2005 and in 1900",
            "since nineteen ninety nine, in two thousand and five and in nineteen hundred",
        ),
        ("in 2048 files", "in two thousand and forty eight files"),
        ("1,250 lines", "one thousand two hundred and fifty lines"),
        ("the 1st, 2nd, 12th and 21st", "the first, second, twelfth and twenty first"),
        ("3.14 and 6 point 25", "three point one four and six point two five"),
        ("version 0.8.1", "version zero point eight point one"),
        ("0612345678", "zero six one two three four five six seven eight"),
        ("port 54 32", "port fifty four thirty two"),
        ("19°C, 120 km/h, 30 s", "nineteen degrees, one hundred and twenty kilometres an hour, thirty seconds"),
        ("$5 and €12", "five dollars and twelve euros"),
        ("index.html", "index dot html"),
        ("e.g. the U.S. etc.", "for example the US and so on"),
        ("Dr. No vs. Mr. Smith", "doctor No versus mister Smith"),
        ("VS Code", "VS Code"),
        ("I may go", "I may go"),
    ],
)
def test_figures_and_short_forms_are_written_out(written: str, said: str) -> None:
    assert written_out(written) == said


def test_numbers_are_said_as_in_britain() -> None:
    numbers = {0: "zero", 13: "thirteen", 40: "forty", 101: "one hundred and one", 1001: "one thousand and one"}
    numbers |= {15_300_000: "fifteen million three hundred thousand", 2 * 10**9: "two billion"}
    assert {number: in_words(number) for number in numbers} == numbers


@pytest.mark.parametrize(
    ("word", "sounds"),
    [
        ("open", "ˈQpᵊn"),
        # A word of the list, and what is behind it.
        ("opened", "ˈQpᵊnd"),
        ("stopped", "stˈɒpt"),
        ("saving", "sˈAvɪŋ"),
        ("storing", "stˈɔːɹɪŋ"),
        ("cutting", "kˈʌtɪŋ"),
        ("boxes", "bˈɒksɪz"),
        ("stories", "stˈɔːɹiz"),
        ("gigabytes", "ɡˈɪɡəbIts"),
        ("file's", "fˈIlz"),
        # Two words in one, whether it is seen or not.
        ("backend", "bˈakˌɛnd"),
        ("FileReader", "fˈIl ɹˈiːdə"),
        # Letter by letter, and a word that somebody shouts.
        ("HTML", "ˌAʧ tˌiː ˌɛm ˈɛl"),
        ("CPU", "sˌiː pˌiː jˈuː"),
        ("WARNING", "wˈɔːnɪŋ"),
        ("npm", "ˌɛn pˌiː ˈɛm"),
        # Names that nobody would guess.
        ("GitHub", "ɡˈɪthʌb"),
        ("GitHub's", "ɡˈɪthʌbz"),
        ("Walid", "wəlˈiːd"),
        ("Rachid", "ɹaʃˈiːd"),
        # And the rest by its spelling.
        ("Canzi", "kˈanzi"),
        ("Bensouda", "bɛnsˈuːdə"),
        ("Zoé", "zˈQ"),
    ],
)
def test_a_word_that_is_in_no_list_is_put_together(say: Pronunciation, word: str, sounds: str) -> None:
    assert say.word(word) == sounds


def test_small_words_are_said_by_what_follows_them(say: Pronunciation) -> None:
    assert say("The end. The start. A file.") == "ði ˈɛnd. ðə stˈɑːt. ɐ fˈIl."
    assert say("I read it, I have read it.") == "ˌI ɹˈiːd ɪt, ˌI hav ɹˈɛd ɪt."
    assert say("I will close it") == "ˌI wɪl klˈQz ɪt"
    assert say("Open VS Code…") == "ˈQpᵊn vˌiː ˈɛs kˈQd."
    assert say("") == "" == say("—").strip("—")


@pytest.mark.parametrize("word", ["Zorblat", "Xyzzy", "Tikitaka", "Aïcha", "Ngoma", "Chtouka", "Bhghrt"])
def test_whatever_is_written_has_a_sound_and_one_place_that_is_loud(word: str) -> None:
    sounds = by_its_spelling(word.lower())
    assert sounds.count("ˈ") >= 1 and sounds.isprintable()


def test_a_long_sentence_is_said_in_breaths_that_end_where_a_speaker_rests() -> None:
    sentence = "wˈʌn tˈuː θɹˈiː fˈɔː, " * 60
    parts = _in_breaths(sentence)
    assert all(len(part) <= _AT_ONCE for part in parts) and " ".join(parts) == sentence.strip()
    assert all(part.endswith(",") for part in parts)
    assert [len(part) for part in _in_breaths("a" * 1000)] == [_AT_ONCE, _AT_ONCE, 1000 - 2 * _AT_ONCE]
    assert _in_breaths("") == []
