"""The web as NEXUS reads it: public pages only, as plain text, and a search that needs no account."""

import base64

import httpx
import pytest

from nexus.infrastructure.web import Video, Web, WebError, bing_results, duckduckgo_results, readable, youtube_results

PAGE = """<!doctype html><html><head><title>  Tauri 2.9
 released </title><style>p{color:red}</style><script>alert(1)</script></head>
<body><nav><a href="/">Home</a></nav><h1>Tauri 2.9</h1><p>A <b>faster</b> bundler.</p>
<ul><li>Smaller binaries</li><li>New tray API</li></ul><footer>© Tauri</footer></body></html>"""


async def everywhere_public(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def web(handler, resolver=everywhere_public) -> Web:  # type: ignore[no-untyped-def]
    return Web(httpx.AsyncClient(transport=httpx.MockTransport(handler)), resolver)


def test_a_page_is_read_the_way_a_person_reads_it() -> None:
    title, text = readable(PAGE)
    assert title == "Tauri 2.9 released"
    assert text == "# Tauri 2.9\nA faster bundler.\n- Smaller binaries\n- New tray API"


@pytest.mark.parametrize(
    "address",
    [
        "http://127.0.0.1:47800/api/settings",
        "http://localhost/x",
        "http://[::1]/",
        "http://192.168.1.1/",
        "http://10.0.0.5:8080/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://printer.local/",
        "file:///etc/passwd",
        "ftp://example.org/x",
        "http://user:secret@example.org/",
        "notanaddress",
    ],
)
async def test_this_computer_and_its_network_are_never_requested(address: str) -> None:
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, text="inside")

    with pytest.raises(WebError):
        await web(handle).fetch(address)
    assert asked == []


async def test_a_name_that_leads_to_this_network_is_not_requested_either() -> None:
    async def inside(host: str, port: int) -> list[str]:
        return ["93.184.216.34", "192.168.1.20"]

    with pytest.raises(WebError, match="its own network"):
        await web(lambda request: httpx.Response(200, text="x"), inside).fetch("https://innocent.example/")


async def test_a_page_that_sends_on_to_this_computer_is_not_followed() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "example.org":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:47800/api/stop"})
        raise AssertionError("the second address must not be requested")

    with pytest.raises(WebError, match="its own network"):
        await web(handle).fetch("https://example.org/go")


async def test_a_redirection_to_another_public_page_is_followed() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new"})
        return httpx.Response(200, text=PAGE, headers={"content-type": "text/html; charset=utf-8"})

    page = await web(handle).fetch("https://example.org/old")
    assert (page.url, page.title) == ("https://example.org/new", "Tauri 2.9 released")


async def test_what_is_not_text_is_not_read_and_an_error_is_said() -> None:
    kinds = {"/a.zip": ("application/zip", 200), "/gone": ("text/html", 404)}

    def handle(request: httpx.Request) -> httpx.Response:
        kind, code = kinds[request.url.path]
        return httpx.Response(code, content=b"PK\x03\x04", headers={"content-type": kind})

    with pytest.raises(WebError, match="holds application/zip, not a page of text"):
        await web(handle).fetch("https://example.org/a.zip")
    with pytest.raises(WebError, match=r"answered with an error \(404\)"):
        await web(handle).fetch("https://example.org/gone")


async def test_plain_text_and_json_are_kept_as_they_are() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text='{"tag_name": "v2.9.0"}', headers={"content-type": "application/json"})

    page = await web(handle).fetch("https://api.example.org/releases/latest")
    assert (page.title, page.text) == ("latest", '{"tag_name": "v2.9.0"}')


DUCK = """<div class="result results_links results_links_deep web-result ">
<h2 class="result__title"><a rel="nofollow" class="result__a"
 href="//duckduckgo.com/l/?uddg=https%3A%2F%2Ftauri.app%2Fblog%2Ftauri%2D2%2D9%2F&amp;rut=abc">Tauri <b>2.9</b> released</a></h2>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">A <b>faster</b> bundler &amp; smaller binaries.</a></div>
<div class="result results_links web-result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">An advertisement</a></div>
<div class="result results_links web-result"><a class="result__a" href="https://github.com/tauri-apps/tauri/releases">Releases</a>
<div class="result__snippet">All releases.</div></div>"""


def test_duckduckgo_results_are_read_and_its_wrapping_is_removed() -> None:
    found = duckduckgo_results(DUCK)
    assert [(result.title, result.url, result.snippet) for result in found] == [
        ("Tauri 2.9 released", "https://tauri.app/blog/tauri-2-9/", "A faster bundler & smaller binaries."),
        ("Releases", "https://github.com/tauri-apps/tauri/releases", "All releases."),
    ]


def test_bing_results_are_read_and_its_wrapping_is_removed() -> None:
    packed = "a1" + base64.urlsafe_b64encode(b"https://v2.tauri.app/release/").decode().rstrip("=")
    page = (
        f'<ol><li class="b_algo"><h2><a href="https://www.bing.com/ck/a?!&amp;&amp;p=1&amp;u={packed}&amp;ntb=1">'
        "Tauri <strong>2.9</strong></a></h2><div><p>Nov 5, 2026&nbsp;&#0183;&#32;What changed.</p></div></li>"
        '<li class="b_algo"><h2><a href="https://example.org/plain">Plain</a></h2></li></ol>'
    )
    assert [(result.title, result.url, result.snippet) for result in bing_results(page)] == [
        ("Tauri 2.9", "https://v2.tauri.app/release/", "Nov 5, 2026 · What changed."),
        ("Plain", "https://example.org/plain", ""),
    ]


async def test_the_second_source_is_asked_when_the_first_has_nothing() -> None:
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        if request.url.host == "html.duckduckgo.com":
            return httpx.Response(202, text="<html>one moment</html>")
        return httpx.Response(200, text='<li class="b_algo"><h2><a href="https://example.org/a">A</a></h2></li>')

    found = await web(handle).search("anything")
    assert asked == ["html.duckduckgo.com", "www.bing.com"]
    assert [result.url for result in found] == ["https://example.org/a"]


async def test_a_search_that_cannot_be_made_says_why() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network")

    with pytest.raises(WebError, match="cannot be reached"):
        await web(handle).search("anything")


# -- a song by its name ---------------------------------------------------------------------------

_SONG = (
    '{"videoRenderer":{"videoId":"4NRXx6U8ABQ","thumbnail":{"thumbnails":[{"url":"https://i.ytimg.com/x.jpg"}]},'
    '"title":{"runs":[{"text":"The Weeknd - Blinding Lights (Official \\"Video\\")"}],"accessibility":{}},'
    '"longBylineText":{"runs":[{"text":"TheWeekndVEVO","navigationEndpoint":{"browseEndpoint":{}}}]},'
    '"lengthText":{"simpleText":"4:23"}}}'
)
_CLIP = '{"reelItemRenderer":{"videoId":"SHORTSHORTS","headline":{"simpleText":"Blinding lights #shorts"}}}'
_OTHER = (
    '{"videoRenderer":{"videoId":"fHI8X4OXluQ","title":{"runs":[{"text":"Blinding "},{"text":"Lights"}]},'
    '"ownerText":{"runs":[{"text":"Somebody"}]}}}'
)
VIDEOS = f'<html><script>var ytInitialData = {{"contents":[{_CLIP},{_SONG},{_OTHER},{_SONG}]}};</script></html>'


def test_the_first_video_for_a_song_is_found_and_short_clips_are_not() -> None:
    assert youtube_results(VIDEOS) == [
        Video("4NRXx6U8ABQ", 'The Weeknd - Blinding Lights (Official "Video")', "TheWeekndVEVO"),
        Video("fHI8X4OXluQ", "Blinding Lights", "Somebody"),
    ]
    assert youtube_results("<html>Before you continue to YouTube</html>") == []


async def test_a_song_is_looked_for_once_and_without_cookies_of_anybody() -> None:
    asked: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, html=VIDEOS)

    found = await web(handle).videos("blinding lights & more")
    assert found[0].id == "4NRXx6U8ABQ" and len(asked) == 1
    assert str(asked[0].url) == "https://www.youtube.com/results?search_query=blinding+lights+%26+more"
    assert asked[0].headers["cookie"] == "SOCS=CAI"


async def test_a_connection_that_does_not_stand_is_tried_once_more() -> None:
    tried = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(request.method)
        if len(tried) == 1:
            raise httpx.ConnectTimeout("nobody there", request=request)
        return httpx.Response(200, text="Sunny.", headers={"content-type": "text/plain"})

    assert await web(handler).data("https://example.org/") == "Sunny."

    def never(request: httpx.Request) -> httpx.Response:
        tried.append("never")
        raise httpx.ConnectTimeout("nobody there", request=request)

    with pytest.raises(WebError, match="took too long"):
        await web(never).data("https://example.org/")
    assert tried == ["GET", "GET", "never", "never"]


async def test_what_was_asked_over_a_line_that_stood_is_not_asked_twice() -> None:
    tried = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(1)
        raise httpx.ReadTimeout("silence", request=request)

    with pytest.raises(WebError):
        await web(handler).data("https://example.org/")
    assert tried == [1]
