"""A newer NEXUS: found only when asked, kept only if its SHA-256 agrees, started only after a yes."""

import hashlib
import io
import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from nexus.application.bus import Bus
from nexus.application.updates import INSTALLER, UpdateError, Updates, newer
from nexus.infrastructure.shell import Shell

INSTALLER_BYTES = b"MZ" + bytes(range(256)) * 400
FETCHED = f"{Path(INSTALLER).stem}-0.2.0{Path(INSTALLER).suffix}"
DIGEST = hashlib.sha256(INSTALLER_BYTES).hexdigest()
ASSETS = "https://github.com/walidchy/NEXUS/releases/download/v0.2.0/"
CDN = "https://release-assets.githubusercontent.com/files/"


def github(
    tag: str = "v0.2.0",
    digest: str = DIGEST,
    assets: tuple[str, ...] = (INSTALLER, f"{INSTALLER}.sha256"),
    installer_at: str = CDN + "setup",
    seen: list[str] | None = None,
) -> Callable[[], httpx.AsyncClient]:
    """GitHub as NEXUS meets it: the API, a redirect to the files, and the files."""

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if seen is not None:
            seen.append(f"{request.method} {url}")
        if url == "https://api.github.com/repos/walidchy/NEXUS/releases/latest":
            listed = [
                {"name": name, "size": len(INSTALLER_BYTES), "browser_download_url": ASSETS + name} for name in assets
            ]
            body = {
                "tag_name": tag,
                "body": "## What is new\n\nHands-free voice.",
                "published_at": "2026-12-25T12:00:00Z",
            }
            return httpx.Response(
                200,
                json={**body, "html_url": "https://github.com/walidchy/NEXUS/releases/tag/" + tag, "assets": listed},
            )
        if url == ASSETS + INSTALLER:
            return httpx.Response(302, headers={"location": installer_at})
        if url == ASSETS + INSTALLER + ".sha256":
            return httpx.Response(200, text=f"{digest}  {INSTALLER}\n")
        if url == CDN + "setup":
            return httpx.Response(200, content=INSTALLER_BYTES)
        return httpx.Response(404)

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer))


def updates(
    tmp_path: Path, client: Callable[[], httpx.AsyncClient], attached: bool = True
) -> tuple[Updates, io.StringIO]:
    out = io.StringIO()
    return Updates(tmp_path / "updates", Bus(), Shell(out if attached else None), client, current="0.1.0"), out


def test_versions_are_compared_as_numbers() -> None:
    assert newer("0.2.0", "0.1.0")
    assert newer("v0.10.0", "0.9.9")
    assert newer("1.0.0", "0.99.99")
    assert not newer("0.1.0", "0.1.0")
    assert not newer("0.1.0", "0.2.0")
    # What cannot be read is never an update.
    assert not newer("latest", "0.1.0")
    assert not newer("0.2.0-beta", "0.1.0")
    assert not newer("", "0.1.0")


async def test_nothing_goes_online_until_asked(tmp_path: Path) -> None:
    seen: list[str] = []
    found, _ = updates(tmp_path, github(seen=seen))
    assert found.view.state == "unknown"
    assert seen == []


async def test_a_newer_release_is_found_with_its_notes(tmp_path: Path) -> None:
    found, _ = updates(tmp_path, github())
    view = await found.check()
    assert (view.state, view.current, view.latest) == ("available", "0.1.0", "0.2.0")
    assert "Hands-free voice." in view.notes
    assert view.bytes == len(INSTALLER_BYTES)
    assert view.page.endswith("/v0.2.0")


async def test_the_same_version_is_not_an_update(tmp_path: Path) -> None:
    found, _ = updates(tmp_path, github(tag="v0.1.0"))
    assert (await found.check()).state == "current"
    with pytest.raises(UpdateError):
        await found.download()


async def test_a_release_without_a_digest_is_refused(tmp_path: Path) -> None:
    found, _ = updates(tmp_path, github(assets=(INSTALLER,)))
    view = await found.check()
    assert view.state == "failed"
    assert "SHA-256" in view.problem


async def test_the_file_is_kept_only_when_its_digest_agrees(tmp_path: Path) -> None:
    found, _ = updates(tmp_path, github())
    await found.check()
    view = await found.download()
    assert (view.state, view.sha256, view.done) == ("ready", DIGEST, len(INSTALLER_BYTES))
    assert (tmp_path / "updates" / FETCHED).read_bytes() == INSTALLER_BYTES


async def test_a_file_that_differs_from_its_digest_is_deleted(tmp_path: Path) -> None:
    found, out = updates(tmp_path, github(digest="0" * 64))
    await found.check()
    view = await found.download()
    assert view.state == "failed"
    assert "does not match" in view.problem
    assert not list((tmp_path / "updates").glob("*.exe"))
    with pytest.raises(UpdateError):
        found.install("0.2.0")
    assert out.getvalue() == ""


async def test_a_download_from_somewhere_else_is_not_read(tmp_path: Path) -> None:
    seen: list[str] = []
    found, _ = updates(tmp_path, github(installer_at="https://evil.example/setup.exe", seen=seen))
    await found.check()
    view = await found.download()
    assert view.state == "failed"
    assert "unexpected" in view.problem
    assert not any("evil.example" in url for url in seen)


async def test_github_out_of_reach_is_said_plainly(tmp_path: Path) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    found, _ = updates(tmp_path, lambda: httpx.AsyncClient(transport=httpx.MockTransport(down)))
    view = await found.check()
    assert view.state == "failed"
    assert "could not be reached" in view.problem


async def test_it_is_started_only_after_a_yes_for_that_very_version(tmp_path: Path) -> None:
    found, out = updates(tmp_path, github())
    await found.check()
    with pytest.raises(UpdateError, match="Download"):
        found.install("0.2.0")
    await found.download()
    assert out.getvalue() == ""  # downloaded and checked, and still nothing was started
    with pytest.raises(UpdateError, match="not the version"):
        found.install("0.3.0")
    found.install("0.2.0")
    asked = json.loads(out.getvalue())
    assert asked == {"do": "install", "path": str(tmp_path / "updates" / FETCHED), "sha256": DIGEST}


async def test_without_the_desktop_window_nothing_is_installed(tmp_path: Path) -> None:
    found, _ = updates(tmp_path, github(), attached=False)
    await found.check()
    await found.download()
    with pytest.raises(UpdateError, match="desktop"):
        found.install("0.2.0")


async def test_settings_and_memory_are_somewhere_an_update_never_writes(nexus) -> None:
    """The installer replaces the program. What the user made lives in the data folder, and updates only add `updates/` to it."""
    assert nexus.updates._folder == nexus.paths.data / "updates"
    assert nexus.paths.database.parent == nexus.paths.data
    assert nexus.paths.models.parent == nexus.paths.data
