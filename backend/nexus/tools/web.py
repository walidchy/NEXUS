"""Looking something up: a search, and one page read as text.

What comes back was written by strangers. It is handed to the model as quoted material, and from then
on, in the same task, nothing that runs a command goes ahead without a yes (see the agent).
"""

from typing import ClassVar
from urllib.parse import urlsplit

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.infrastructure.web import WebError
from nexus.security.policy import Scope
from nexus.tools.base import Outcome, Params, Tool, Toolbox, ToolError

# What one page may bring back to a model.
PAGE_CHARS = 5000


class SearchParams(Params):
    query: str


class WebSearch(Tool[SearchParams]):
    name = "web.search"
    risk = Risk.READ_ONLY
    summary = (
        "Search the web for what changes with time: news, weather, prices, results, the newest version of something. "
        "Returns titles, addresses and a line of each result. Read the best one with web.fetch before answering."
    )
    params = SearchParams
    offered = True
    sends = True
    brings = frozenset({"outside"})
    # Two real models summed up a page they had seen one line of.
    then = "These are only the first words of each page. Read the best one with web_fetch now, and answer from it."
    limit: ClassVar[float] = 60.0

    def title(self, params: SearchParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, query=params.query[:80])

    def scope(self, params: SearchParams, box: Toolbox) -> Scope:
        return Scope(key="web:search", label=f"A web search for “{params.query[:120]}”")

    async def run(self, params: SearchParams, box: Toolbox) -> Outcome:
        if not params.query.strip():
            raise ToolError("A search needs words.")
        try:
            found = await box.web.search(params.query.strip())
        except WebError as error:
            raise ToolError(str(error)) from error
        if not found:
            raise ToolError(f"The search for “{params.query}” found nothing.")
        told = "\n".join(
            f"{number}. {result.title}\n   {result.url}\n   {result.snippet}"
            for number, result in enumerate(found, start=1)
        )
        return Outcome(
            summary=f"{len(found)} results for “{params.query[:60]}”",
            data={"results": [{"title": result.title, "url": result.url} for result in found]},
            told=told,
        )


class FetchParams(Params):
    url: str
    # Where to go on reading a long page: the number the last part ended with.
    start: int = 0


class WebFetch(Tool[FetchParams]):
    name = "web.fetch"
    risk = Risk.READ_ONLY
    summary = "Read a web page as text. `url` is a full http or https address. A long page comes in parts."
    params = FetchParams
    offered = True
    sends = True
    brings = frozenset({"outside"})
    limit: ClassVar[float] = 60.0

    def title(self, params: FetchParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=urlsplit(params.url).hostname or params.url[:60])

    def scope(self, params: FetchParams, box: Toolbox) -> Scope:
        parts = urlsplit(params.url.strip())
        safe = parts.scheme in {"http", "https"} and bool(parts.hostname)
        return Scope(
            key=f"web:{parts.hostname}",
            label=params.url[:200],
            forbidden=None if safe else "Only web addresses can be read",
        )

    async def run(self, params: FetchParams, box: Toolbox) -> Outcome:
        try:
            page = await box.web.fetch(params.url)
        except WebError as error:
            raise ToolError(str(error)) from error
        start = max(0, params.start)
        part = page.text[start : start + PAGE_CHARS]
        end = start + len(part)
        rest = f"\n[{len(page.text) - end} more characters. Read on with start={end}.]" if end < len(page.text) else ""
        return Outcome(
            summary=f"Read “{page.title[:80] or urlsplit(page.url).hostname}”",
            data={"url": page.url, "title": page.title, "characters": len(page.text)},
            told=f"{page.title}\n{page.url}\n\n{part or '(the page has no text)'}{rest}",
        )
