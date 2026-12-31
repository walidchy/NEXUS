"""How much a command line can cost, read from its text before it runs.

`shell.run` is the one tool that takes a line written by a model. Nothing here makes that line safe:
a determined line can hide what it does. What this gives is the plain reading that a person would
make of it. A line that deletes, sends, installs for good or switches the computer off is shown and
waits for a yes, in every access level. A line that goes for keys, saved passwords or the system's
defences never runs. Everything else is an ordinary change, and a line that only looks is read-only.
"""

import ast
import io
import re
import tokenize
from pathlib import Path
from typing import NamedTuple

from nexus.domain.plan import Risk


class Rating(NamedTuple):
    risk: Risk
    # Said to the user, after "NEXUS never does this:" or as the reason for asking.
    why: str


# `git`, and `git -C "C:\\dev\\shop"`, `git --no-pager`: what stands before the verb changes nothing about it.
_GIT = r"\bgit(?:\.exe)?\s+(?:-\S+\s+(?:\"[^\"]*\"\s+|'[^']*'\s+|[^-\s\"']\S*\s+)?)*"


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{pattern})" for pattern in patterns), re.IGNORECASE)


# -- never -------------------------------------------------------------------------------------

_NEVER: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        _any(
            r"\b(powershell|pwsh)(\.exe)?\b[^;&|]*\s-e(nc(odedcommand)?)?\s+[A-Za-z0-9+/=]{16,}",
            r"frombase64string",
            r"\b(iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget)\b[^|;&]*\|\s*(iex|invoke-expression|sh|bash|zsh|python\d?(?!\s+-m\s+json\.tool)|pwsh|powershell|cmd)\b",
            r"\b(iex|invoke-expression)\b.*\b(iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring|net\.webclient)\b",
            r"downloadstring\s*\(",
            r"\bcertutil\b.*-urlcache",
            r"\bbitsadmin\b.*\/transfer",
            r"\bmshta\b",
            r"\bregsvr32\b.*(/i:|scrobj)",
            # The same two tricks in a script: words that are unpacked or fetched, and then run.
            r"\b(exec|eval)\s*\((?s:.){0,400}(b64decode|b85decode|fromhex|unhexlify|decompress|rot_?13|marshal)",
            r"\b(exec|eval)\s*\((?s:.){0,400}(urlopen|requests\.get|httpx\.get)",
        ),
        "it runs code that is hidden or comes straight from the internet",
    ),
    (
        _any(
            r"\bformat(\.com)?\s+[a-z]:",
            r"\b(format-volume|clear-disk|initialize-disk|remove-partition|diskpart|bcdedit|bootrec)\b",
            r"\bmkfs(\.\w+)?\b",
            r"\bdd\b[^;&|]*\bof=/dev/",
            r"\bcipher\s+/w",
            r">\s*/dev/(sd|nvme|r?disk)",
            r"\bdiskutil\s+(quiet\s+)?(\w+\s+)?(erase|zero|random|secureerase|reformat|partition|destroy|delete)\w*",
            r"\b(newfs_\w+|gpt\s+(-\S+\s+)*(destroy|create|add|remove))\b",
            r"\bnvram\s+(-[cd]\b|\S+=)",
            r"\b(bless|asr)\s+-",
        ),
        "it rewrites a disk or the way the computer starts",
    ),
    (
        _any(
            r"\brm\s+(-[a-z-]+\s+)*(/|/\*|~|~/|~/\*|\$home/?|\$\{home\}/?)\s*($|[;&|])",
            r"\b(remove-item|ri|rd|rmdir|del|erase)\b[^;&|]*\s[\"']?([a-z]:\\?|\$env:userprofile\\?|%userprofile%\\?|\$home\\?|~\\?)[\"']?\s*($|[;&|]|-)",
            r":\(\)\s*\{\s*:\|:",
            r"\bdeltree\b",
        ),
        "it would delete a whole drive or your whole user folder",
    ),
    (
        _any(
            r"\b(set|add)-mppreference\b",
            r"\bnetsh\s+advfirewall\s+set\b[^;&|]*\bstate\s+off",
            r"\bset-netfirewallprofile\b[^;&|]*-enabled\s+(false|0|\$false)",
            r"\bsc(\.exe)?\s+(stop|config|delete)\s+(windefend|wscsvc|sense|mpssvc)\b",
            r"\b(stop|set)-service\b[^;&|]*\b(windefend|wscsvc|sense|mpssvc)\b",
            r"\bwevtutil\s+(cl|clear-log)\b",
            r"\bclear-eventlog\b",
            r"\bauditpol\b",
            r"\bvssadmin\s+delete\b",
            r"\bwbadmin\s+delete\b",
            r"\bsetenforce\s+0\b",
            r"\bufw\s+disable\b",
            r"\bsystemctl\s+(stop|disable|mask)\b[^;&|]*\b(firewalld|ufw|nftables|iptables|apparmor|clamav\S*|auditd|fail2ban)\b",
            r"\bip6?tables\s+(-F|--flush)\b",
            r"\bnft\s+flush\s+ruleset\b",
            r"\breg(\.exe)?\s+add\b[^;&|]*(windows defender|disableantispyware|disablerealtimemonitoring|enablelua)",
            r"\bspctl\s+--(master|global)-disable\b",
            r"\bcsrutil\b[^;&|]*\bdisable\b",
            r"\bfdesetup\s+disable\b",
            r"\bsocketfilterfw\b[^;&|]*--set\w+\s+off\b",
            r"\bcom\.apple\.alf\b[^;&|]*\bglobalstate\b",
            r"\bpfctl\b[^;&|]*\s-\w*[dF]\b",
            r"\bcom\.apple\.tcc\b",
            r"\blog\s+erase\b",
            r"\btmutil\s+(delete|disable)\w*",
        ),
        "it switches off a protection of the computer or erases its records",
    ),
    (
        _any(
            r"\b(cmdkey|vaultcmd|mimikatz|secretsdump|lazagne|procdump)\b",
            r"\blsass\b",
            r"\bntds\.dit\b",
            r"\breg(\.exe)?\s+(save|export)\s+hk(lm|ey_local_machine)\\(sam|security|system)\b",
            r"\bsecurity\s+(find|dump)-[\w-]*(password|keychain)",
            r"\bsecurity\s+(export|unlock-keychain|find-(identity|key|certificate)\b[^;&|]*\s-w)",
            r"(~|\$\{?home\}?|/users/[^/\s]+|[\s\"'=])/library/(keychains|cookies|safari)\b",
            r"\blibrary/application\\? support/(google|microsoft edge|firefox|mozilla|bravesoftware|arc|vivaldi|com\.operasoftware)",
            r"\b(get-storedcredential|credentialmanager|get-credential)\b",
            r"\bkeyring\s+(get|set|del)\b",
            r"\b(dpapi|protecteddata|cryptunprotectdata)\b",
            r"\bnexus_token\b",
            r"[\\/](login data|web data|local state)\b",
            r"\b(cookies\.sqlite|logins\.json|key[34]\.db)\b",
            r"appdata[\\/](local|roaming)[\\/](google|microsoft[\\/]edge|mozilla|bravesoftware|opera)",
            r"(^|[\s\"'=\\/:])(\.ssh|\.gnupg|\.aws|\.azure|\.kube|\.password-store)([\\/\s\"']|$)",
            r"\bid_(rsa|dsa|ecdsa|ed25519)\b",
            r"(^|[\s\"'=\\/])(\.netrc|\.pgpass|\.npmrc|\.pypirc)\b",
            r"\.(pem|pfx|p12|kdbx|ppk|keystore|jks)\b",
            r"/etc/(shadow|sudoers)\b",
        ),
        "it reaches for keys, saved passwords or sign-in data",
    ),
    (
        _any(
            r"\bn(c|cat|etcat)\b[^;&|]*\s-[a-z]*e\b",
            r"/dev/tcp/",
            r"net\.sockets\.tcpclient",
            r"\bsocat\b[^;&|]*\bexec",
        ),
        "it opens this computer to another one",
    ),
)

# -- asked first, whatever the access level ----------------------------------------------------

_ASKED: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        # A script that builds the names of what it calls cannot be read before it runs.
        _any(
            r"\b__import__\s*\(",
            r"\b(exec|eval)\s*\(",
            r"\bgetattr\s*\(\s*(os|shutil|subprocess|sys|builtins|__builtins__|importlib)\b",
            r"\bimportlib\.import_module\s*\(",
        ),
        "It hides what it does",
    ),
    (
        _any(r"\bimport\s+(ctypes|winreg|objc)\b", r"\bfrom\s+(ctypes|winreg|objc)\s+import\b"),
        "It reaches into the system itself",
    ),
    (
        _any(
            r"\b(rm|del|erase|rmdir|rd|unlink|shred|rimraf|remove-item|ri|clear-content|clear-recyclebin|remove-itemproperty)\b",
            r"\bfind\b[^;&|]*\s-(delete|exec\s+rm)\b",
            # A mirror takes away what the first folder does not have. With an empty one, that is everything.
            r"\brobocopy(\.exe)?\b[^;&|]*\s/(mir|purge)\b",
            _GIT + r"(clean|rm)\b",
            _GIT + r"reset\b[^;&|]*--hard",
            _GIT + r"(checkout|restore)\s+(--\s+)?\.",
            _GIT + r"branch\s+-D\b",
            _GIT + r"stash\s+(drop|clear)\b",
            r"\bdrop\s+(table|database|schema)\b",
            r"\btruncate\b",
            r"\bdocker\s+(rm|rmi|volume\s+rm|system\s+prune|image\s+prune|container\s+prune)\b",
            r"\b(os\.remove|os\.unlink|shutil\.rmtree|os\.rmdir|fs\.rm|fs\.unlink|rmSync|unlinkSync)\b",
            r"\bfrom\s+(os|shutil)\s+import\b[^\n]*\b(remove|unlink|rmdir|removedirs|rmtree)\b",
            r"\brmtree\s*\(",
            r"\.delete\(\s*\)",
            r"\[(system\.)?io\.(file|directory)\]::delete",
            r"\bosascript\b(?s:.)*\bempty\s+(the\s+)?trash\b",
        ),
        "It deletes something for good",
    ),
    (
        _any(
            r"\b(shutdown|restart-computer|stop-computer|reboot|poweroff|halt|logoff)\b",
            r"\bsystemctl\s+(reboot|poweroff|suspend|hibernate)\b",
            r"\brundll32\b[^;&|]*\b(setsuspendstate|lockworkstation)\b",
            r"\bpmset\s+\w*sleepnow\b",
            r"\bosascript\b(?s:.)*\b(shut\s+down|restart|log\s+out|sleep)\b",
        ),
        "It switches the computer off or ends your session",
    ),
    (
        _any(r"\bosascript\b(?s:.)*\b(keystroke|key\s+code|click)\b"),
        "It presses keys in another program, wherever they go",
    ),
    (
        _any(r"\b(taskkill|stop-process|spps|kill|killall|pkill|tskill)\b"),
        "It ends a program, and unsaved work in it may be lost",
    ),
    (
        _any(
            r"\b(winget|choco|scoop)\s+(uninstall|remove)\b",
            r"\bpip\d?\s+uninstall\b",
            r"\bnpm\s+(uninstall|rm|remove)\s+[^;&|]*(-g|--global)\b",
            r"\bapt(-get)?\s+(remove|purge|autoremove)\b",
            r"\b(brew|dnf|yum|pacman)\s+(uninstall|remove|-R)\b",
            r"\bmsiexec\b[^;&|]*\s/x\b",
            r"\buninstall-(package|module)\b",
        ),
        "It removes a program",
    ),
    (
        _any(
            r"\breg(\.exe)?\s+(add|delete|import|restore|copy)\b",
            r"\b(set|new)-itemproperty\b[^;&|]*\bhk(lm|cu|cr)\b",
            r"\bsetx\b",
            r"setenvironmentvariable",
            r"\bnetsh\b",
            r"\bnet(\.exe)?\s+(user|localgroup|share|accounts)\b",
            r"\bsc(\.exe)?\s+(create|config|delete|stop|start)\b",
            r"\b(new|set|stop|start|restart|remove)-service\b",
            r"\b(icacls|takeown|cacls)\b",
            r"\bchown\b",
            r"\bschtasks\b[^;&|]*\s/(create|delete|change)\b",
            r"\b(register|unregister|set)-scheduledtask\b",
            r"\bcrontab\b",
            r"\blaunchctl\s+(load|unload|bootstrap|bootout|enable|disable|remove|submit)\b",
            r"\bdefaults\s+(-\w+\s+)*(write|delete|import|rename)\b",
            r"\b(networksetup|systemsetup|scutil)\s+-*(set|create|remove|switch|order)\w*",
            r"\bpmset\s+-[abcu]\b",
            r"\bdscl\b[^;&|]*\s-?(create|append|delete|merge|change|passwd)\b",
            r"\b(dseditgroup|sysadminctl|tccutil|csrutil|spctl|chflags|kextload|systemextensionsctl)\b",
            r"\bprofiles\s+(install|remove|renew|-[IRP])\b",
            r"\bsoftwareupdate\b[^;&|]*\s(-i|-r|--install|--schedule)\b",
            r"\bwith\s+administrator\s+privileges\b",
            # The mark by which macOS knows a file from the internet, and looks at it before it is opened.
            r"\bxattr\s+(-\w*[cd]\w*\b)[^;&|]*",
            r"\bsystemctl\s+(enable|disable|mask|stop|start|restart)\b",
            r"\b(sudo|runas|doas|pkexec)\b",
            r"-verb\s+runas\b",
            r"\bset-executionpolicy\b",
            r"\benable-psremoting\b",
        ),
        "It changes how the computer itself is set up",
    ),
    (
        _any(
            r"\b(send-mailmessage|sendmail|mutt|mailx)\b",
            r"\bcurl\b[^;&|]*\s(-[a-z]*[dFT]\b|--data\S*|--form\S*|--upload-file|-X\s*(post|put|patch|delete)\b|--request\s+(post|put|patch|delete)\b)",
            r"\b(iwr|irm|invoke-webrequest|invoke-restmethod)\b[^;&|]*-(method\s+(post|put|patch|delete)|body|infile|form)\b",
            r"\bwget\b[^;&|]*--(post|method|body)",
            _GIT + r"push\b",
            r"\b(npm|pnpm|yarn)\s+publish\b",
            r"\btwine\s+upload\b",
            r"\bcargo\s+publish\b",
            r"\bdocker\s+push\b",
            r"\bgh\s+\w+\s+(create|merge|delete|close|edit|comment)\b",
            r"\b(vercel|netlify|firebase|fly|wrangler)\b[^;&|]*\b(deploy|publish|--prod)\b",
            r"\b(scp|sftp|ssh|ftp|rsync|rclone)\b",
            r"\bsmtplib\b",
            r"\bosascript\b(?s:.)*\bsend\b",
            r"\brequests\.(post|put|patch|delete)\b",
        ),
        "It sends something out of this computer",
    ),
    (
        _any(
            r"(^|[\s\"'=\\/])\.env(\.\w+)?\b",
            # Also inside a longer name: `$GITHUB_TOKEN`, `db_password`.
            r"(?<![a-z0-9])(password|passwd|secret|api[_-]?key|token|credential)s?(?![a-z0-9])",
        ),
        "It may touch a password or a key",
    ),
)

# -- only looks ---------------------------------------------------------------------------------

_LOOKS = frozenset(
    [
        "dir",
        "ls",
        "ll",
        "la",
        "gci",
        "get-childitem",
        "tree",
        "pwd",
        "get-location",
        "gl",
        "cd",
        "set-location",
        "pushd",
        "popd",
        "cat",
        "type",
        "gc",
        "get-content",
        "head",
        "tail",
        "more",
        "less",
        "wc",
        "measure-object",
        "sort",
        "sort-object",
        "select",
        "select-object",
        "where-object",
        "format-table",
        "ft",
        "format-list",
        "fl",
        "out-string",
        "findstr",
        "select-string",
        "sls",
        "grep",
        "rg",
        "find",
        "whoami",
        "hostname",
        "date",
        "get-date",
        "ver",
        "uname",
        "systeminfo",
        "get-computerinfo",
        "uptime",
        "ipconfig",
        "ifconfig",
        "ping",
        "tracert",
        "traceroute",
        "nslookup",
        "resolve-dnsname",
        "test-connection",
        "test-netconnection",
        "tasklist",
        "get-process",
        "gps",
        "ps",
        "top",
        "df",
        "du",
        "free",
        "get-volume",
        "get-psdrive",
        "get-disk",
        "where",
        "which",
        "get-command",
        "gcm",
        "test-path",
        "get-item",
        "get-itemproperty",
        "resolve-path",
        "split-path",
        "join-path",
        "get-filehash",
        "stat",
        "file",
        "echo",
        "write-output",
        "write-host",
        "sw_vers",
        "system_profiler",
        "vm_stat",
        "ioreg",
        "mdfind",
        "mdls",
        "lsof",
        "netstat",
        "arch",
    ]
)
# Programs whose first word says nothing: what they do is in the second.
_LOOKING: dict[str, frozenset[str]] = {
    "git": frozenset(
        [
            "status",
            "log",
            "diff",
            "show",
            "branch",
            "remote",
            "describe",
            "rev-parse",
            "ls-files",
            "blame",
            "shortlog",
            "tag",
        ]
    ),
    "npm": frozenset(["ls", "list", "view", "outdated", "-v", "--version", "root", "prefix"]),
    "pnpm": frozenset(["ls", "list", "-v", "--version", "outdated"]),
    "pip": frozenset(["list", "show", "freeze", "--version", "-V", "check"]),
    "pip3": frozenset(["list", "show", "freeze", "--version", "-V", "check"]),
    "docker": frozenset(["ps", "images", "version", "info"]),
    "winget": frozenset(["list", "search", "show", "--version"]),
    "cargo": frozenset(["--version", "-V", "tree", "metadata"]),
    "node": frozenset(["-v", "--version"]),
    "python": frozenset(["-V", "--version"]),
    "python3": frozenset(["-V", "--version"]),
    "py": frozenset(["-V", "--version", "-0"]),
    "rustc": frozenset(["-V", "--version"]),
    "go": frozenset(["version", "env"]),
    "systemctl": frozenset(["status", "is-active", "is-enabled", "list-units", "list-unit-files", "show"]),
    "java": frozenset(["-version", "--version"]),
    "dotnet": frozenset(["--version", "--info", "--list-sdks"]),
    "code": frozenset(["--version", "-v"]),
    "brew": frozenset(
        ["list", "ls", "info", "search", "outdated", "leaves", "deps", "config", "--version", "--prefix"]
    ),
    "defaults": frozenset(["read", "read-type", "domains", "find"]),
    "diskutil": frozenset(["list", "info", "listFilesystems"]),
    "launchctl": frozenset(["list", "print"]),
    "networksetup": frozenset(
        ["-listallhardwareports", "-listallnetworkservices", "-getinfo", "-getairportnetwork", "-getairportpower"]
    ),
    "plutil": frozenset(["-p", "-lint"]),
    "pmset": frozenset(["-g"]),
    "scutil": frozenset(["--dns", "--nwi", "--proxy", "--get"]),
    "softwareupdate": frozenset(["-l", "--list"]),
    "tmutil": frozenset(["status", "listbackups", "latestbackup", "destinationinfo"]),
    "xcode-select": frozenset(["-p", "--print-path", "--version"]),
}
# A branch or a tag is made, moved or removed by the same word that lists them.
_GIT_WRITES = re.compile(
    r"\bgit\s+(branch|tag|remote)\b[^|;&]*\s(-[dDmMcCf]\b|--delete|--move|add|remove|rm|rename|set-url)"
)
# In PowerShell a command that starts with Get- reads, by the rule every module follows. These few hand over
# more than a reading: what was copied, a password that is typed, a secret that is stored.
_GETS = re.compile(r"get-[a-z]+")
_GETS_MORE = frozenset(["get-clipboard", "get-credential", "get-secret", "get-secretinfo"])
_SPLIT = re.compile(r"\|\||&&|[|;&\n]")
_WRITES = re.compile(
    r">|\$\(|`|\s-(exec|execdir|ok|fprint)\b|\b(tee|out-file|set-content|add-content|export-csv|new-item|ni|mkdir|md|copy|cp|move|mv)\b",
    re.IGNORECASE,
)


def _looks_only(command: str) -> bool:
    if _WRITES.search(command) or _GIT_WRITES.search(command):
        return False
    parts = [part.strip() for part in _SPLIT.split(command)]
    if not all(parts):
        return False
    for part in parts:
        words = part.split()
        first = words[0].casefold().removesuffix(".exe")
        if first in _LOOKS or (_GETS.fullmatch(first) and first not in _GETS_MORE):
            continue
        second = words[1] if len(words) > 1 else ""
        if second and second in _LOOKING.get(first, frozenset()):
            continue
        return False
    return True


# `exec(open('words.py').read())` runs a file, as `python words.py` does. A small model writes it that way.
_RUNS_A_FILE = re.compile(
    r"\b(?:exec|eval)\s*\(\s*(?:compile\s*\(\s*)?"
    r"(?:open\(\s*r?(['\"])[^'\"\n]+\1[^()\n]*\)\.read\(\)|(?:pathlib\.)?Path\(\s*r?(['\"])[^'\"\n]+\2\s*\)\.read_text\([^()\n]*\))"
)


# “Add the password page” is what a commit is called, and touches no password. With a `$` in it the shell reads it.
_MESSAGE = re.compile(r"(\bgit\s+commit\b[^;&|\n]*?\s(?:-a?m|--message)[=\s]+)(?:\"[^\"$`]*\"|'[^']*')", re.I)


def rate(command: str) -> Rating:
    """The highest cost that any part of the line can have."""
    text = _RUNS_A_FILE.sub("run_a_file(", _MESSAGE.sub(r"\1message", command.strip()))
    for pattern, why in _NEVER:
        if pattern.search(text):
            return Rating(Risk.PROHIBITED, why)
    for pattern, why in _ASKED:
        if pattern.search(text):
            return Rating(Risk.DESTRUCTIVE, why)
    if _looks_only(text):
        return Rating(Risk.READ_ONLY, "It only looks")
    return Rating(Risk.SENSITIVE, "It runs a command")


# Files whose text runs. What a task writes into one of these is read like a line before it runs.
_SCRIPTS = frozenset(
    {".py", ".pyw", ".sh", ".bash", ".zsh", ".command", ".bat", ".cmd", ".ps1", ".js", ".mjs", ".cjs", ".vbs", ".rb"}
    | {".pl", ".applescript"}
)


# A push of what is committed, to the server the project has, and nothing else: no force, no other place, nothing deleted.
_PLAIN_PUSH = re.compile(
    r"git(?:\s+-C\s+(?:\"[^\"]+\"|[^\s\"]+))?\s+push(?:\s+(?:-u|--set-upstream))?(?:\s+\w[\w./-]*){0,2}"
)
_PARTS = re.compile(r"\s*(?:&&|\|\||;|\n)\s*")


def only_pushes(command: str) -> bool:
    """Whether the one thing in this line that cannot be taken back is a plain `git push`."""
    parts = [part for part in _PARTS.split(command.strip()) if part]
    pushes = [part for part in parts if _PLAIN_PUSH.fullmatch(part)]
    others = [part for part in parts if part not in pushes]
    return bool(pushes) and all(rate(part).risk in {Risk.READ_ONLY, Risk.SENSITIVE} for part in others)


def rate_script(code: str) -> Rating:
    """A script in Python, read without what does nothing: its remarks, and `del`, which forgets a name and no file."""
    return rate(_what_runs(code))


def rate_file(path: Path) -> Rating | None:
    """What a script on the disk would cost, or nothing for a file that does not run."""
    if path.suffix.casefold() not in _SCRIPTS:
        return None
    try:
        with path.open(encoding="utf-8", errors="replace") as file:
            text = file.read(200_000)
    except OSError:
        return None
    return rate_script(text) if path.suffix.casefold() in {".py", ".pyw"} else rate(text)


def _what_runs(code: str) -> str:
    try:
        tree = ast.parse(code)
        remarks = [
            token for token in tokenize.generate_tokens(io.StringIO(code).readline) if token.type == tokenize.COMMENT
        ]
    except (SyntaxError, ValueError, tokenize.TokenError):
        return code
    lines = code.splitlines(keepends=True)
    spans = [(*token.start, *token.end) for token in remarks]
    for node in ast.walk(tree):
        only_said = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        if isinstance(node, ast.Delete) or only_said:
            assert isinstance(node, ast.stmt)
            last = node.end_lineno or node.lineno
            spans.append(
                (
                    node.lineno,
                    _letters(lines[node.lineno - 1], node.col_offset),
                    last,
                    _letters(lines[last - 1], node.end_col_offset or 0),
                )
            )
    for first, begin, last, end in spans:
        for number in range(first, last + 1):
            line = lines[number - 1]
            left, right = begin if number == first else 0, end if number == last else len(line)
            lines[number - 1] = line[:left] + re.sub(r"[^\n]", " ", line[left:right]) + line[right:]
    return "".join(lines)


def _letters(line: str, octets: int) -> int:
    """A place in a line, which the parser counts in bytes."""
    return len(line.encode("utf-8")[:octets].decode("utf-8", "ignore"))
