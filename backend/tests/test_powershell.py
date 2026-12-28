"""Command lines written for any computer, in the PowerShell that every Windows brings along."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from nexus.tools.powershell import for_powershell
from nexus.tools.shell import _argv

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="only Windows has this PowerShell")
_ENDS = "\nif (-not $went) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }"


@pytest.fixture
def bare(monkeypatch: pytest.MonkeyPatch) -> None:
    """A computer without npm, curl and the like."""
    monkeypatch.setattr("nexus.tools.powershell.shutil.which", lambda name: None)


@pytest.mark.parametrize(
    ("line", "becomes"),
    [
        ("cd shop && npm install", "cd shop; $went = $?; if ($went) { npm install; $went = $? }" + _ENDS),
        ("git pull || git status", "git pull; $went = $?; if (-not $went) { git status; $went = $? }" + _ENDS),
        ("mkdir a; cd a && git init", "mkdir a\ncd a; $went = $?; if ($went) { git init; $went = $? }" + _ENDS),
        ("npm i &&\n npm test", "npm i; $went = $?; if ($went) { npm test; $went = $? }" + _ENDS),
        ("a && b; c", "a; $went = $?; if ($went) { b; $went = $? }\nc"),
    ],
)
def test_two_commands_of_which_one_waits_for_the_other(line: str, becomes: str, bare: None) -> None:
    assert for_powershell(line).endswith(f'PSModulePath"; {becomes}')


@pytest.mark.parametrize(
    "line",
    [
        "npm test",
        "Get-ChildItem | Sort-Object Length; Get-Date",
        "echo 'salt && pepper'",
        'git commit -m "a || b"',
        "if (Test-Path a) { echo a }",
        "& { a && b }",
        "echo it's && b",
        "a && ",
        "&& a",
        "$x = @'\na && b\n'@",
        "echo a`&`& b",
    ],
)
def test_every_other_line_is_left_as_it_was_written(line: str, bare: None) -> None:
    """Also one that cannot be read for certain: PowerShell then says itself what is wrong with it."""
    assert for_powershell(line).endswith(f'PSModulePath"; {line}')


def test_npm_goes_through_the_old_command_line_only_with_what_it_cannot_misread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PowerShell hands `"a&calc"` to npm.cmd without its quotes, and there it is a second command, which nobody judged."""
    for name in ("npm.cmd", "npm.ps1"):
        (tmp_path / name).write_text("")
    monkeypatch.setattr("nexus.tools.powershell.shutil.which", lambda name: str(tmp_path / name))
    alias = f"Set-Alias npm '{tmp_path / 'npm.cmd'}'"
    for line in ("npm test", "cd shop && npm install -D tailwindcss", "npm ls 2>&1 | Select-String react"):
        assert alias in for_powershell(line)
    for line in (
        'npm run "a&calc"',
        "$x = 'a|b'; npm run $x",
        "npm run a`&calc",
        "npm run ([char]38 + 'calc')",
        "npm i a@^1",
    ):
        assert alias not in for_powershell(line)


def _run(line: str, **environment: str) -> tuple[int, list[str]]:
    ended = subprocess.run(_argv(line), capture_output=True, env={**os.environ, **environment}, timeout=60, check=False)
    print(ended.stderr.decode("utf-8", "replace"))
    return ended.returncode, ended.stdout.decode("utf-8", "replace").splitlines()


@on_windows
@pytest.mark.parametrize(
    ("line", "code", "says"),
    [
        ("echo one && echo two", 0, ["one", "two"]),
        ("cmd /c exit 3 && echo two", 3, []),
        ("cmd /c exit 3 || echo two", 0, ["two"]),
        ("cmd /c exit 3 && echo two || echo three", 0, ["three"]),
        ("echo one || echo two; echo three", 0, ["one", "three"]),
        ("cd nowhere-at-all && echo two", 1, []),
        ("echo 'a && b' && echo \"c || d\"", 0, ["a && b", "c || d"]),
    ],
)
def test_it_runs_the_way_it_does_everywhere_else(line: str, code: int, says: list[str]) -> None:
    ended, said = _run(line)
    assert (ended, said) == (code, says)


@on_windows
def test_a_program_that_is_there_twice_runs_where_scripts_may_not(tmp_path: Path) -> None:
    """`npm` is npm.ps1 to PowerShell, and a new Windows lets no script run. The user's rule is not touched."""
    (tmp_path / "greet.cmd").write_text("@echo from cmd %1\n")
    (tmp_path / "greet.ps1").write_text("echo 'from ps1'\n")
    path = f"{tmp_path};{os.environ['PATH']}"
    os.environ["PATH"], before = path, os.environ["PATH"]
    try:
        assert _run("greet you", PSExecutionPolicyPreference="Restricted") == (0, ["from cmd you"])
        assert _run("greet you", PSExecutionPolicyPreference="RemoteSigned") == (0, ["from ps1"])
        assert _run("Get-ExecutionPolicy", PSExecutionPolicyPreference="Restricted") == (0, ["Restricted"])
    finally:
        os.environ["PATH"] = before


@on_windows
def test_curl_is_curl() -> None:
    ended, said = _run("curl --version")
    assert ended == 0 and said[0].startswith("curl ")
