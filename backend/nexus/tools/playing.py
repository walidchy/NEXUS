"""Music and videos by their name, and where something is looked for by its words.

What is played is found first: a page of results is not what somebody asked for who said "play this song".
"""

import re
from urllib.parse import quote, quote_plus

from pydantic import Field

from nexus.application.say import say
from nexus.domain.language.known import WEB_SEARCH, Site, program_of, site
from nexus.domain.language.names import SITE_NAMES, names_of
from nexus.domain.language.text import keys
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.web import Video, WebError
from nexus.security.policy import Scope
from nexus.tools.apps import NAMED, browser_named
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

# Where a video that was found starts by itself, by its number.
_STARTS = {"youtube": "https://www.youtube.com/watch?v={}", "youtube-music": "https://music.youtube.com/watch?v={}"}
# What stands behind the name of a song on YouTube: “(Official Video)”, “[4K]”, “ - HD Remaster”, “ | the name again”.
_BEHIND = re.compile(
    r"\s+[|•/]+\s.*$|\s*[(\[][^()\[\]]*[)\]]|\s+-\s+(?:official|officiel|clip|audio|lyrics?|hd|4k)\b.*$", re.I
)


def found_on(where: Site | None, words: str, box: Toolbox) -> str:
    """The address that looks for these words: in the program itself when it is installed, or on its site."""
    programs = (program_of(app.file, app.package, app.name) for app in box.applications)
    inside = next((known.search for known in programs if known and where and known.name == where.name), "")
    template = inside or (where.search if where else "") or WEB_SEARCH
    # A plus sign stands for a space only behind a question mark.
    spelled = quote_plus(words) if "?" in template else quote(words, safe="")
    return template.replace("{}", spelled)


def _place(named: str) -> Site:
    """The site a person means, by any of its names. YouTube when nothing was said, or nothing known."""
    found = site(named) or next(
        (site(match.named.id) for match in names_of(SITE_NAMES).matches(list(keys(named)))), None
    )
    known = found or site("youtube")
    assert known is not None
    return known


def _name(video: Video) -> str:
    return _BEHIND.sub("", video.title).strip() or video.title


class PlayParams(Params):
    what: str = Field(min_length=1, description="a song with its artist, a video, or just a kind of music")
    on: str = Field(default="", description="where, if the user named it: YouTube Music, Spotify. Else empty")
    browser: str = Field(default="", description=NAMED)


class MediaPlay(Tool[PlayParams]):
    name = "media.play"
    instant = True
    risk = Risk.LOW
    summary = "Play a song, music or a video for the user, by its name. It is found on YouTube and starts at once."
    params = PlayParams
    offered = True
    sends = True

    def title(self, params: PlayParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.what[:80], where=_place(params.on).name)

    def scope(self, params: PlayParams, box: Toolbox) -> Scope:
        where = _place(params.on)
        return Scope(key=f"web:{where.id}", label=f"A search on {where.name} for “{params.what[:120]}”")

    async def run(self, params: PlayParams, box: Toolbox) -> Outcome:
        where, video = _place(params.on), None
        if where.id in _STARTS:
            try:
                video = next(iter(await box.web.videos(params.what)), None)
            except WebError as error:
                raise ToolError(str(error)) from error
        address = _STARTS[where.id].format(video.id) if video else found_on(where, params.what, box)
        try:
            await box.host.open_address(address, browser_named(params.browser, box))
        except HostError as error:
            raise ToolError(str(error)) from error
        if video is None:
            # Nothing outside of it can press the button there.
            return Outcome(
                summary=f"Opened {address}",
                facts=[Fact(key="fact.found_there", values={"name": params.what, "where": where.name})],
            )
        return Outcome(
            summary=f"Opened {address}",
            facts=[Fact(key="fact.plays", values={"name": _name(video), "where": where.name})],
            data={"address": address, "title": video.title, "by": video.by},
        )
