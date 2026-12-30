"""The public web, read as text: one page at a time, and a search that needs no account.

Two things are kept out. Addresses of this computer and of the network it sits on are never requested,
so a page cannot be used to reach the router, another device or a program that listens here. And what
comes back is plain text with a ceiling on its size: no script runs and nothing is saved.
"""

import asyncio
import base64
import binascii
import html
import ipaddress
import json
import re
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlsplit
from urllib.request import getproxies

import httpx

MAX_BYTES = 2_000_000
_REDIRECTS = 5
# Seconds in which a connection has to stand. One that takes longer is mostly lost.
_CONNECT = 3.0
_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_HEADERS = {"User-Agent": _AGENT, "Accept-Language": "en-US,en;q=0.8,fr;q=0.6", "Accept": "text/html,*/*;q=0.5"}
_TEXT = ("text/", "application/json", "application/xml", "application/xhtml", "application/rss", "application/atom")
Resolver = Callable[[str, int], Awaitable[list[str]]]


class WebError(Exception):
    """The page could not be read. The message is written for the user."""


@dataclass(frozen=True, slots=True)
class Page:
    url: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class Result:
    title: str
    url: str
    snippet: str


async def _lookup(host: str, port: int) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(entry[4][0]) for entry in found]


def _public(address: str) -> bool:
    try:
        return ipaddress.ip_address(address.split("%")[0]).is_global
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class Video:
    """One on YouTube, with the name of its channel."""

    id: str
    title: str
    by: str


class Web:
    def __init__(self, client: httpx.AsyncClient | None = None, resolver: Resolver = _lookup) -> None:
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(20, connect=_CONNECT),
            headers=_HEADERS,
            follow_redirects=False,
            # A line that stays open saves the next question its three journeys there and back.
            limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=50),
        )
        self._resolver = resolver
        # With a proxy between this computer and the web, names are resolved by the proxy.
        self._proxied = client is None and any(getproxies().get(scheme) for scheme in ("http", "https"))

    async def close(self) -> None:
        await self._client.aclose()

    # -- one page -----------------------------------------------------------------------------

    async def allowed(self, url: str) -> str:
        """The address as it will be requested. Raises for anything that is not a public web page."""
        parts = urlsplit(url.strip())
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise WebError("Only http and https addresses can be read.")
        if parts.username or parts.password:
            raise WebError("An address with a name and a password in it is not requested.")
        host = parts.hostname
        port = parts.port or (443 if parts.scheme == "https" else 80)
        literal = _literal(host)
        if literal is not None:
            if not literal.is_global:
                raise WebError("This address belongs to this computer or to its own network.")
            return parts.geturl()
        if host.casefold() == "localhost" or host.casefold().endswith((".localhost", ".local", ".internal", ".lan")):
            raise WebError("This address belongs to this computer or to its own network.")
        try:
            addresses = await self._resolver(host, port)
        except OSError:
            if self._proxied:
                return parts.geturl()
            raise WebError(f"{host} was not found.") from None
        if not addresses or not all(_public(address) for address in addresses):
            raise WebError("This address belongs to this computer or to its own network.")
        return parts.geturl()

    async def _get(self, url: str, most: int = MAX_BYTES, **request: object) -> tuple[str, httpx.Headers, bytes]:
        """The body behind an address, following its redirections one checked step at a time."""
        method = "POST" if "data" in request else "GET"
        for _ in range(_REDIRECTS + 1):
            url = await self.allowed(url)
            try:
                async with self._opened(method, url, request) as answer:
                    self._confirm_public(answer)
                    if answer.is_redirect and answer.headers.get("location"):
                        url, method, request = urljoin(url, answer.headers["location"]), "GET", {}
                        continue
                    if answer.status_code >= 400:
                        raise WebError(f"{urlsplit(url).hostname} answered with an error ({answer.status_code}).")
                    body = b""
                    async for chunk in answer.aiter_bytes():
                        body += chunk
                        if len(body) >= most:
                            break
                    return url, answer.headers, body[:most]
            except httpx.TimeoutException:
                raise WebError(f"{urlsplit(url).hostname} took too long to answer.") from None
            except httpx.HTTPError:
                raise WebError(f"{urlsplit(url).hostname} cannot be reached.") from None
        raise WebError("This address sends from one place to the next without end.")

    @asynccontextmanager
    async def _opened(self, method: str, url: str, request: dict[str, object]) -> AsyncIterator[httpx.Response]:
        """A connection that does not come about in time is tried once more. Nothing was asked over it yet. On a real Windows
        the briefing waited eight seconds for one that never stood."""
        for more in (True, False):
            asked = self._client.stream(method, url, **request)  # type: ignore[arg-type]
            try:
                answer = await asked.__aenter__()
            except (httpx.ConnectTimeout, httpx.ConnectError):
                if more:
                    continue
                raise
            try:
                yield answer
            finally:
                await asked.__aexit__(None, None, None)
            return

    def _confirm_public(self, answer: httpx.Response) -> None:
        """A name can lead to a public address when it is checked and to this computer when it is used."""
        stream = answer.extensions.get("network_stream")
        peer = stream.get_extra_info("server_addr") if stream is not None and not self._proxied else None
        if peer and not _public(str(peer[0])):
            raise WebError("This address belongs to this computer or to its own network.")

    async def data(self, url: str, most: int = MAX_BYTES) -> str:
        """What a program reads and not a person: the answer of a service, or a calendar. All of it, or nothing."""
        url, headers, body = await self._get(url, most)
        if len(body) >= most:
            raise WebError(f"What {urlsplit(url).hostname} sends is too large.")
        return _decoded(body, headers)

    async def fetch(self, url: str) -> Page:
        url, headers, body = await self._get(url)
        kind = headers.get("content-type", "text/html").split(";")[0].strip().casefold()
        if not kind.startswith(_TEXT):
            raise WebError(f"This address holds {kind}, not a page of text.")
        text = _decoded(body, headers)
        if "html" in kind or text.lstrip()[:200].casefold().startswith(("<!doctype html", "<html")):
            title, text = readable(text)
            return Page(url, title, text)
        return Page(url, urlsplit(url).path.rsplit("/", 1)[-1] or urlsplit(url).hostname or url, text.strip())

    # -- a search -----------------------------------------------------------------------------

    async def search(self, query: str, limit: int = 6) -> list[Result]:
        """Results from the first source that has any. Each is tried once."""
        problem: WebError | None = None
        for source in (self._duckduckgo, self._bing):
            try:
                found = await source(query)
            except WebError as error:
                problem = problem or error
                continue
            if found:
                return found[:limit]
        if problem:
            raise problem
        return []

    async def _duckduckgo(self, query: str) -> list[Result]:
        _, headers, body = await self._get("https://html.duckduckgo.com/html/", data={"q": query})
        return duckduckgo_results(_decoded(body, headers))

    async def _bing(self, query: str) -> list[Result]:
        _, headers, body = await self._get(f"https://www.bing.com/search?q={quote_plus(query)}&setlang=en")
        return bing_results(_decoded(body, headers))

    async def videos(self, wanted: str) -> list[Video]:
        """What YouTube has for these words, the best first."""
        # Where a page about cookies would come first, this answers it with no.
        no_cookies = {"Cookie": "SOCS=CAI"}
        _, headers, body = await self._get(
            f"https://www.youtube.com/results?search_query={quote_plus(wanted)}", headers=no_cookies
        )
        return youtube_results(_decoded(body, headers))


def _literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def _decoded(body: bytes, headers: httpx.Headers) -> str:
    named = re.search(r"charset=([\w-]+)", headers.get("content-type", ""), re.IGNORECASE)
    for encoding in ([named.group(1)] if named else []) + ["utf-8"]:
        try:
            return body.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


# -- a page as text ----------------------------------------------------------------------------

_SKIPPED = frozenset({"script", "style", "noscript", "svg", "template", "iframe", "nav", "footer", "form", "button"})
_BLOCKS = frozenset(
    {
        "p", "div", "section", "article", "main", "header", "br", "li", "ul", "ol", "tr", "table", "pre",
        "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd",
    }
)  # fmt: skip
_HEADINGS = frozenset({"h1", "h2", "h3"})


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.pieces = "", [""]
        self._skipping: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED:
            self._skipping.append(tag)
        elif tag == "title":
            self._in_title = True
        elif tag in _BLOCKS:
            self.pieces.append("\n")
            if tag in _HEADINGS:
                self.pieces.append("# ")
            elif tag == "li":
                self.pieces.append("- ")

    def handle_endtag(self, tag: str) -> None:
        if self._skipping and tag == self._skipping[-1]:
            self._skipping.pop()
        elif tag == "title":
            self._in_title = False
        elif tag in _BLOCKS:
            self.pieces.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skipping:
            self.pieces.append(data)


def readable(page: str) -> tuple[str, str]:
    """The title of an HTML page, and what a person would read on it."""
    reader = _Reader()
    reader.feed(page)
    reader.close()
    lines = [re.sub(r"[ \t\r\f\v\u00a0]+", " ", line).strip() for line in "".join(reader.pieces).split("\n")]
    kept: list[str] = []
    for line in lines:
        if line and line not in {"-", "#"} and (not kept or line != kept[-1]):
            kept.append(line)
    return re.sub(r"\s+", " ", reader.title).strip(), "\n".join(kept)


# -- result pages ------------------------------------------------------------------------------

_TAGS = re.compile(r"<[^>]+>")


def _plain(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub("", markup))).strip()


def _target(link: str) -> str | None:
    """The page a result points at. Both sources wrap it in an address of their own."""
    link = html.unescape(link)
    if link.startswith("//"):
        link = "https:" + link
    parts = urlsplit(link)
    host = (parts.hostname or "").casefold()
    query = parse_qs(parts.query)
    if host.endswith("duckduckgo.com") and parts.path.startswith("/l/"):
        link = unquote(query.get("uddg", [""])[0])
    elif host.endswith("duckduckgo.com"):
        return None  # an advertisement, or a page of the search itself
    elif host.endswith("bing.com") and parts.path.startswith("/ck/"):
        packed = query.get("u", [""])[0]
        try:
            link = base64.urlsafe_b64decode(packed[2:] + "=" * (-len(packed[2:]) % 4)).decode()
        except (binascii.Error, UnicodeDecodeError):
            return None
    return link if link.startswith(("http://", "https://")) else None


def duckduckgo_results(page: str) -> list[Result]:
    found: list[Result] = []
    for block in re.split(r'<div class="[^"]*\bresult\b[^"]*"', page)[1:]:
        link = re.search(r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
        if not link:
            continue
        snippet = re.search(r'class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</(?:a|div|span)>', block, re.DOTALL)
        target = _target(link.group(1))
        if target:
            found.append(Result(_plain(link.group(2)), target, _plain(snippet.group(1)) if snippet else ""))
    return found


def bing_results(page: str) -> list[Result]:
    found: list[Result] = []
    for block in re.findall(r'<li class="b_algo".*?</li>', page, re.DOTALL):
        link = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
        if not link:
            continue
        snippet = re.search(r"<p[^>]*>(.*?)</p>", block, re.DOTALL)
        target = _target(link.group(1))
        if target:
            found.append(Result(_plain(link.group(2)), target, _plain(snippet.group(1)) if snippet else ""))
    return found


_VIDEO = re.compile(r'"videoRenderer":\{"videoId":"([\w-]{11})"')


def youtube_results(page: str) -> list[Video]:
    """The page draws itself from data that comes along with it. Short clips and advertisements are other kinds there."""
    found: dict[str, Video] = {}
    marks = list(_VIDEO.finditer(page))
    for at, mark in enumerate(marks):
        about = page[mark.end() : marks[at + 1].start() if at + 1 < len(marks) else mark.end() + 20_000]
        title, by = _said(about, "title"), _said(about, "ownerText") or _said(about, "longBylineText")
        found.setdefault(mark[1], Video(mark[1], title or "", by or ""))
    return [video for video in found.values() if video.title]


def _said(about: str, field: str) -> str | None:
    """The words of a field, which may be in several pieces."""
    runs = re.search(rf'"{field}":\{{"runs":(\[.*?\}}\])', about)
    if runs is None:
        return None
    try:
        return "".join(str(run["text"]) for run in json.loads(runs[1]))
    except (ValueError, KeyError, TypeError):
        first = re.search(r'"text":("(?:[^"\\]|\\.)*")', runs[1])
        return str(json.loads(first[1])) if first else None
