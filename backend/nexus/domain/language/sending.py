"""One file for the user's own phone: “send me notes.txt”, “sift liya cv.pdf”, “send it to my phone”.

It is read only when it is all that is said. The name of a person, an address or a second order makes another request of
it, and that one is for a model.
"""

import re
from collections.abc import Sequence

from nexus.domain.language.text import Word

_SEND = frozenset(["send", "envoie", "envoyer", "envoie-moi", "sift", "sifet", "seft"])
# These say nothing of where to. “Put it on” is about something else, so the phone or its owner has to be named.
_GIVE = frozenset(
    [
        *("give", "get", "transfer", "share", "copy", "put", "donne", "transfere", "transferer", "partage", "copie"),
        *("mets", "3ti", "dowwez", "douz", "7ett", "7ot"),
    ]
)
# The verb with “me” in it, and with “it” in it.
_GIVE_ME = frozenset(["donne-moi", "3tini", "3tihali", "3tihliya"])
_SEND_IT = frozenset(["envoie-le", "envoie-la", "sifto", "siftou", "siftha", "sefto", "seftha", "sifthaliya"])
_GIVE_IT = frozenset(["donne-le", "donne-la", "mets-le", "mets-la", "copie-le", "3tih", "3tiha", "7etto", "7ottha"])
_IT = frozenset(["it", "this", "that", "le", "la", "ca", "ce", "cette", "ha", "hada", "hadi", "had"])
_A_FILE = frozenset(["file", "document", "fichier", "lfichier"])
_PHONE = frozenset(
    [
        *("phone", "iphone", "smartphone", "mobile", "cell", "telephone", "tel", "portable"),
        *("tilifoun", "telifoun", "tilifon", "telifon", "ltilifoun", "ltilifon", "ltelephone", "telefon", "ltelefon"),
    ]
)
_ME = frozenset(["me", "moi", "liya", "lia"])
_SMALL = frozenset(
    [
        *("the", "a", "an", "my", "to", "on", "onto", "over", "here", "please", "now", "au", "sur", "vers", "ici"),
        *("mon", "ma", "stp", "svp", "s'il", "te", "plait", "l", "f", "fi", "3la", "dak", "dyali", "dyal", "hna"),
        *("3afak", "daba", "wa7ed", ",", ".", "!", "?"),
    ]
)
_FILE = re.compile(
    r"(?i)[^.\s]\.(pdf|docx?|odt|rtf|txt|md|xlsx?|ods|csv|pptx?|odp|epub|jpe?g|png|gif|webp|bmp|svg|heic|tiff?|mp3|wav|"
    r"flac|ogg|m4a|mp4|mov|mkv|avi|webm|zip|rar|7z|tar|gz|json|xml|ya?ml|html?|css|jsx?|tsx?|py|java|php|sql|c|cpp|ipynb)$"
)


def is_file(text: str) -> bool:
    """Whether this is written like the name of a file."""
    return bool(_FILE.search(text))


def for_the_phone(words: Sequence[Word], on_the_phone: bool) -> str | None:
    """The file that is asked for, by the name that was said, or empty for “it”. None when the sentence is no such order.

    Who writes on the phone means that phone with “send me”. At the desk the phone has to be named.
    """
    verb = words[0].key if words else ""
    if verb not in _SEND | _GIVE | _GIVE_ME | _SEND_IT | _GIVE_IT:
        return None
    files = [word.text for word in words[1:] if is_file(word.text)]
    said = {word.key for word in words[1:] if not is_file(word.text)}
    if len(files) > 1 or not said <= _IT | _A_FILE | _PHONE | _ME | _SMALL:
        return None
    to_me = verb in _SEND | _SEND_IT | _GIVE_ME or bool(said & _ME)
    if not (said & _PHONE or (on_the_phone and to_me)):
        return None
    if files:
        return files[0]
    pointed = verb in _SEND_IT | _GIVE_IT | {"3tihali", "3tihliya"} or bool(said & (_IT | _A_FILE))
    return "" if pointed else None
