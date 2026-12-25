import pytest

from nexus.voice.commands import command_of


@pytest.mark.parametrize(
    ("said", "means"),
    [
        ("Go to sleep.", "sleep"),
        ("Hey Jarvis, go to sleep", "sleep"),
        ("That's all, thank you.", "sleep"),
        ("Bonne nuit !", "sleep"),
        ("Safi, chokran.", "sleep"),
        ("Stop!", "stop"),
        ("Arrête-toi.", "stop"),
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
