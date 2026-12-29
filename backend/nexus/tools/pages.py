"""Which website a browser shows, as far as the title of its window tells: “lofi - YouTube - Google Chrome”."""

import re

from nexus.domain.language.known import PROGRAMS, SITES, Site
from nexus.domain.language.text import fold
from nexus.infrastructure.hands import Window

_BROWSERS = frozenset(
    file.removesuffix(".exe") for program in PROGRAMS if program.role == "browser" for file in program.files
)
_APART = re.compile(r"\s+[-–—|·•:]+\s+")
# “(3) YouTube”: so many messages wait there. “YouTube and 2 more pages”, « YouTube et 2 pages de plus »: so many tabs are
# beside it, which only Edge says.
_COUNTED = re.compile(r"^\(\d+\+?\)\s*|\s+\S{1,3}\s+\d+\s+\S.*$")
_LOOKS_ON_GOOGLE = re.compile(r"\b(?:google search|recherche google|buscar con google)\b|بحث google")
_BY_NAME = {fold(called): site for site in reversed(SITES) for called in (site.name, *site.also)}


def is_browser(window: Window) -> bool:
    return window.app.casefold().removesuffix(".exe") in _BROWSERS


def site_of(title: str) -> Site | None:
    """Nearly every site writes its own name behind that of the page, and the browser writes its name last."""
    for part in reversed(_APART.split(title)):
        name = fold(_COUNTED.sub("", part.strip()))
        if _LOOKS_ON_GOOGLE.search(name):
            return _BY_NAME["google"]
        if found := _BY_NAME.get(name):
            return found
    return None
