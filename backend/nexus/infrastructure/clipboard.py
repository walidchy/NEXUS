"""The clipboard, through the system's own commands. Text only."""

import asyncio
import shutil
import subprocess
import sys

MAX_CHARS = 100_000
_WINDOWS = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command"]


class ClipboardError(Exception):
    """The clipboard could not be used. The message is written for the user."""


def _commands() -> tuple[list[str], list[str]]:
    """How to read and how to write on this system."""
    if sys.platform == "win32":
        return (
            [*_WINDOWS, "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
            [
                *_WINDOWS,
                "[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())",
            ],
        )
    if sys.platform == "darwin":
        return ["pbpaste"], ["pbcopy"]
    if shutil.which("wl-paste") and shutil.which("wl-copy"):
        return ["wl-paste", "--no-newline"], ["wl-copy"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"]
    raise ClipboardError("No clipboard program was found. Install wl-clipboard or xclip.")


async def _call(argv: list[str], given: str | None = None) -> str:
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=subprocess.PIPE if given is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=flags,
        )
        async with asyncio.timeout(10):
            out, problem = await process.communicate(given.encode("utf-8") if given is not None else None)
    except OSError as error:
        raise ClipboardError(f"The clipboard is not available: {error.strerror or error}.") from error
    except TimeoutError:
        process.kill()
        raise ClipboardError("The clipboard did not answer.") from None
    if process.returncode:
        raise ClipboardError(
            f"The clipboard refused: {problem.decode(errors='replace').strip()[:200] or 'no reason given'}."
        )
    return out.decode("utf-8", errors="replace")


async def read() -> str:
    return (await _call(_commands()[0]))[:MAX_CHARS]


async def write(text: str) -> None:
    await _call(_commands()[1], text)
