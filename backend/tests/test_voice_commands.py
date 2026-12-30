import pytest

from nexus.voice.commands import _LONG, _WORDS, command_of
from nexus.voice.engine import addressed


@pytest.mark.parametrize(
    ("said", "means"),
    [
        ("Go to sleep.", "sleep"),
        ("Hey Jarvis, go to sleep", "sleep"),
        ("That's all, thank you.", "sleep"),
        ("Bonne nuit !", "sleep"),
        ("Turn off.", "away"),
        ("Jarvis, turn yourself off, please", "away"),
        ("Close the window.", "away"),
        ("Éteins-toi.", "away"),
        ("tfi", "away"),
        ("طفي راسك", "away"),
        ("سير نعس", "sleep"),
        # Said about something else, they are orders like any other. None of them may reach the computer's switch.
        ("turn off the computer", None),
        ("turn off the light", None),
        ("éteins l'ordinateur", None),
        ("close Chrome", None),
        ("shut down the server", None),
        ("tfi l pc", None),
        ("Safi, chokran.", "sleep"),
        ("Stop!", "stop"),
        ("Arrête-toi.", "stop"),
        ("Cancel that.", "stop"),
        ("Stop, cancel that.", "stop"),
        ("Stop talking.", "quiet"),
        ("Hey Jarvis, be quiet", "quiet"),
        ("Tais-toi.", "quiet"),
        ("Stop everything you started.", "halt"),
        ("Arrête tout !", "halt"),
        ("7bes kolchi", "halt"),
        ("Keep listening.", "stay"),
        ("Don't go to sleep.", "stay"),
        ("Reste avec moi.", "stay"),
        ("Repeat that.", "again"),
        ("Can you repeat that, please?", "again"),
        ("Répète.", "again"),
        ("Speak louder.", "louder"),
        ("Parle plus fort.", "louder"),
        ("Lower your voice.", "softer"),
        ("Speak more slowly.", "slower"),
        ("Parle moins vite, s'il te plaît.", "slower"),
        ("Speak faster.", "faster"),
        ("Switch to French.", "speak_fr"),
        ("Réponds en anglais.", "speak_en"),
        ("Hder b darija.", "speak_ary"),
        ("Answer in my language.", "speak_same"),
        # These are orders for the computer, or for the grammar: they are not said to NEXUS itself.
        ("louder", None),
        ("turn the volume up", None),
        ("do it again", None),
        ("switch to Chrome", None),
        ("what are you doing?", None),
        ("stop the music", None),
        ("stop everything in the kitchen", None),
        ("Mute the microphone, please.", "mute"),
        ("Coupe le micro.", "mute"),
        ("N’écoute plus", "mute"),
        ("Yes, go ahead.", "yes"),
        ("Oui, vas-y.", "yes"),
        ("Wakha, dirha.", "yes"),
        ("No, don't do it.", "no"),
        ("stop the backend", None),
        ("yes, open Chrome", None),
        ("yes, no", None),
        ("mute the music", None),
        ("remind me to go to sleep", None),
        ("", None),
    ],
)
def test_what_is_said_to_nexus_itself(said: str, means: str | None) -> None:
    assert command_of(said) == means


@pytest.mark.parametrize(
    ("heard", "means"),
    [
        ("Sto everything you started.", "halt"),  # what the hearing wrote one time in three, in the room test
        ("Stop everything you start it.", None),  # two letters and a space away: that is another sentence
        ("Speak more slowy.", "slower"),
        ("Keep listenin.", "stay"),
        ("Answer in my langage.", "speak_same"),
        ("Go to sleeep.", "sleep"),  # short, and yet guessed: it costs a call to be wrong here, and nothing is lost
        ("Stop the musik", None),
        ("Now.", None),  # one letter from “no”, and far too short to guess
        ("Yess", None),
    ],
)
def test_a_long_phrase_is_known_with_one_letter_wrong(heard: str, means: str | None) -> None:
    assert command_of(heard) == means


@pytest.mark.parametrize(
    ("said", "means"),
    [
        ("Okay, go to sleep.", "sleep"),
        ("You can go to sleep now.", "sleep"),
        ("Alright, you can go to sleep now, thank you.", "sleep"),
        ("I said go to sleep!", "sleep"),
        ("Jarvis, go to sleep now please", "sleep"),
        ("No, that's all.", "sleep"),
        ("Yes, that's all, thank you.", "sleep"),
        ("Okay goodbye.", "sleep"),
        ("D'accord, va dormir maintenant.", "sleep"),
        ("Wakha, sir tn3ess daba.", "sleep"),
        ("Okay stop.", "stop"),
        ("No, stop it, man.", "stop"),
        ("Can you just stop now?", "stop"),
        ("Okay, be quiet.", "quiet"),
        ("Well, turn off then.", "away"),
        # What the hearing wrote for “go to sleep”, said by ten voices with an accent in a room that sounds.
        ("Good to sleep.", "sleep"),
        ("Gotosley.", "sleep"),
        ("Jarvis Godosley.", "sleep"),
        ("Go to slip.", "sleep"),
        ("Got to sleep.", "sleep"),
        ("Jarvistop.", "stop"),
        ("Jarvis stopped.", "stop"),
        ("Okay, stood.", "stop"),
        # And what is something else, however near it is.
        ("Go to Slack.", None),
        ("Go to slide three.", None),
        ("Go to the next slide.", None),
        ("Go to sheet two.", None),
        ("Go to school.", None),
        ("Good to see you.", None),
        ("Yes, that's it.", None),
        ("Oui, c'est bon.", None),
        ("Okay, open Chrome.", None),
        ("Can you stop the music?", None),
        ("You should close Chrome.", None),
        ("How long did I sleep?", None),
        ("Remind me to go to sleep.", None),
        ("I want to go to sleep early tomorrow.", None),
    ],
)
def test_what_ends_a_talk_is_known_whatever_is_said_around_it(said: str, means: str | None) -> None:
    named = addressed(said)
    assert command_of(named.order if named.name == "yes" else said) == means


def test_one_wrong_letter_never_turns_a_phrase_into_another_word() -> None:
    """Every long phrase, with each of its letters left out in turn: it means what it meant, or nothing."""
    wrong = [
        (phrase, changed, command_of(changed))
        for phrase, word in _WORDS.items()
        if len(phrase) >= _LONG
        for at in range(len(phrase))
        if (changed := phrase[:at] + phrase[at + 1 :]) and command_of(changed) not in {word, None}
    ]
    assert not wrong
