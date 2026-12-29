"""Which text a request is about that is to be changed in Notepad: “add milk to my shopping list in Notepad”.

It may not be the one in the window. The model wrote “milk” below whatever note was open, or on an empty page, and told the
user twelve times of twelve that it is on the shopping list. The names of the user's files say which text is meant.
"""

import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

from nexus.application.at_hand import at_hand
from nexus.domain.language.text import fold
from nexus.security.places import Forbidden, Places

# What something is added to, or what is to be opened, up to the word that goes on after it.
_DOCUMENT = re.compile(
    r"\b(?:(?:add|append|insert|put|ajoute\w*|rajoute\w*|insere\w*|mets|mettre|zid\w*)\b.{1,200}? "
    r"(?:to|into|in|a|au|aux|dans|l|f)|open|edit|ouvre\w*|ouvrir|modifie\w*|7ell|hell|fte7|ftah) "
    r"((?:(?:the|my|our|la|le|les|ma|mon|mes|notre) |l')[^,;:!?\n]{1,60}?|[^\s,;:!?]+\.[a-z]{2,5})"
    r"(?= (?:in|on|with|and|then|that|which|dans|sur|avec|et|puis|qui|que|f|w|li)\b|\.?\W*$|[,;:!?]|\. )"
)
_THE_PROGRAM = re.compile(r"\bnotepad\b|\bbloc[- ]?notes?\b")
# “The note that is open” is in the window, whatever it is called.
_IS_OPEN = re.compile(
    r"\b(?:is|are|already|currently|the|my) open\b(?! (?:the|my)\b)|'s open\b|\bouverte?s?\b|"
    r"\bm[ea]?7loul\w*|\bm[ea]?ftou7\w*"
)
# The way `at_hand` says where a file is.
_WHERE = re.compile(r'"([^"\n]+)" is in ([^"\n]+)\.(?= "|\]| Begin)')
# What a double click opens in Notepad.
_ITS_OWN = frozenset({".txt", ".log"})


class Document(NamedTuple):
    file: Path
    # The way a tool is given it: “Desktop/shopping list.txt”.
    path: str


def meant(asked: Iterable[str], places: Places) -> Document | None:
    """The file that is to be changed, by the request in the words that the model was given and in those of the user."""
    said = [fold(words) for words in asked]
    if any(_IS_OPEN.search(words) for words in said):
        return None
    return next((found for words in said for found in _named(words, places)), None)


def _named(said: str, places: Places) -> Iterator[Document]:
    for found in _DOCUMENT.finditer(said):
        if _THE_PROGRAM.search(found[1]):
            continue
        for name, folder in _WHERE.findall(at_hand(places, (), [found[1]]).line):
            if Path(name).suffix.casefold() in _ITS_OWN:
                try:
                    yield Document(places.locate(f"{folder}/{name}"), f"{folder}/{name}")
                except Forbidden:
                    continue


def shows(title: str, file: Path) -> bool:
    """Whether a window with this title has the file open: “*monday.txt - Notepad”, or “monday - Notepad” where Windows
    leaves the ending out. “Last monday” and “monday (2)” are others."""
    name = re.escape(fold(file.stem))
    return re.search(rf"(?:^|[*\\/“\"(]|[-–—|:•] ){name}(?!\w| \(\d)", fold(title)) is not None
