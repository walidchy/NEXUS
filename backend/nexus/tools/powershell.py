"""A command line for the PowerShell that every Windows brings along, which is 5.1.

A model writes lines the way they are written everywhere else, and three things of that fail there: `&&` and `||` are
not known, `npm` finds a script that a new Windows does not let run, and `curl` is another program. The line that was
read, judged and shown is the one that runs. Only its signs change.
"""

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

# Its own modules come first: started below a newer PowerShell, it is told where those of the newer one are, cannot load
# them, and then knows no Get-FileHash and no Get-ExecutionPolicy.
_BEGIN = (
    "$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    '$env:PSModulePath="$PSHOME\\Modules;$env:PSModulePath"; '
)
_OPEN, _CLOSE = "({[", ")}]"
_NAME = re.compile(r"\s*([A-Za-z][\w-]*)(?=\s|$)")
# What could reach the old command line of Windows as something else than it was read as: npm.cmd passes on through it.
_NOT_PLAIN = re.compile(r"[`$(^%]|'[^']*[&|<>][^']*'|\"[^\"]*[&|<>][^\"]*\"")
# How PowerShell's own `curl` is asked. Any other way is meant for the program of that name.
_ITS_OWN_CURL = re.compile(r"\s-(?:uri|usebasicparsing|outfile|method|headers|body)\b", re.I)


@dataclass
class _Chain:
    """Commands of which each waits for the one before it: `a && b || c`."""

    first: str
    then: list[tuple[str, str]] = field(default_factory=list)


def for_powershell(command: str) -> str:
    """The whole line to hand over, with what comes before it."""
    chains = _chains(command)
    parts = [part for chain in chains or [] for part in (chain.first, *(text for _, text in chain.then))]
    line = _in_turn(chains) if chains and any(chain.then for chain in chains) else command
    return f"{_BEGIN}{_programs(parts or [command], plain=not _NOT_PLAIN.search(command))}{line}"


def _in_turn(chains: list[_Chain]) -> str:
    lines = []
    for chain in chains:
        line = chain.first
        if chain.then:
            line += "; $went = $?"
            for sign, text in chain.then:
                line += f"; if ({'$went' if sign == '&&' else '-not $went'}) {{ {text}; $went = $? }}"
        lines.append(line)
    if chains[-1].then:
        # The line ends the way its last command that ran ended. Without this it always ends well.
        lines.append("if (-not $went) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }")
    return "\n".join(lines)


def _chains(command: str) -> list[_Chain] | None:
    """The commands of a line, or nothing when it cannot be read for certain: then it is left as it is."""
    chains: list[_Chain] = []
    sign, text, quote, depth, at = "", "", "", 0, 0

    def end() -> bool:
        nonlocal text, sign
        said, text = text.strip(), ""
        if not said:
            return not sign
        if sign:
            chains[-1].then.append((sign, said))
        else:
            chains.append(_Chain(said))
        sign = ""
        return True

    while at < len(command):
        here, two = command[at], command[at : at + 2]
        if two in {"@'", '@"'}:
            return None
        if here == "`" and quote != "'":
            text, at = text + two, at + 2
            continue
        if quote:
            quote = "" if here == quote else quote
        elif here in "'\"":
            quote = here
        elif here in _OPEN:
            depth += 1
        elif here in _CLOSE:
            depth -= 1
        elif depth == 0 and two in {"&&", "||"}:
            if not text.strip() or not end():
                return None
            sign, at = two, at + 2
            continue
        elif depth == 0 and here in ";\n":
            # A line may go on after the sign that ends it.
            if not (here == "\n" and sign and not text.strip()) and not end():
                return None
            at += 1
            continue
        text, at = text + here, at + 1
    return chains if not quote and depth == 0 and end() and chains else None


def _programs(parts: list[str], plain: bool) -> str:
    """What a name has to mean before the line runs.

    `npm` is there twice, as npm.ps1 and npm.cmd, and PowerShell takes the first. Where scripts are not allowed to run,
    which is how Windows comes, that ends in an error that has nothing to do with npm. The rule stays as the user has
    it: the other one of the two is taken.
    """
    told = ""
    for name in dict.fromkeys(said[1] for part in parts for piece in part.split("|") if (said := _NAME.match(piece))):
        beside = shutil.which(f"{name}.cmd") if plain else None
        if beside and Path(beside).with_suffix(".ps1").is_file():
            path = beside.replace("'", "''")
            told += f"if ((Get-ExecutionPolicy) -in 'Restricted','AllSigned') {{ Set-Alias {name} '{path}' }}; "
        elif name == "curl" and shutil.which("curl.exe") and not _ITS_OWN_CURL.search(" ".join(parts)):
            told += "Set-Alias curl curl.exe -Force -Option AllScope; "
    return told
