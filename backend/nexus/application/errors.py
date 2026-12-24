"""Common development errors, what they mean and what to try. Written by hand, no model needed."""

import re

from pydantic import BaseModel


class Explanation(BaseModel):
    title: str
    meaning: str
    next_step: str
    known: bool = True


_KNOWN: tuple[tuple[str, str, str, str], ...] = (
    (
        r"EADDRINUSE.*?:?(\d{2,5})|address already in use.*?(\d{2,5})?|Only one usage of each socket address",
        "The port is already taken",
        "Another program listens on port {0}, so this server cannot open it.",
        "Ask “which process is using port {0}?”, then close it or change the port.",
    ),
    (
        r"ECONNREFUSED.*?:(\d{2,5})|connection refused.*?port (\d{2,5})|could not connect to server",
        "The connection was refused",
        "Nothing answers on port {0}. The service is stopped or uses another port.",
        "Check that the service is running, then compare the port with your settings.",
    ),
    (
        r"password authentication failed for user [\"']?([\w-]+)",
        "PostgreSQL refused the password",
        "The user {0} exists but the password in your settings is not the right one.",
        "Compare the password in your .env file with the one you set in PostgreSQL.",
    ),
    (
        r"database [\"']([\w-]+)[\"'] does not exist",
        "The database does not exist",
        "PostgreSQL is running, but it has no database called {0}.",
        "Create it with createdb {0}, then run your migrations.",
    ),
    (
        r"relation [\"']([\w.]+)[\"'] does not exist|no such table: ([\w.]+)|Table '[\w.]*?(\w+)' doesn't exist",
        "A table is missing",
        "The code uses the table {0}, which is not in this database.",
        "Run your migrations. If they ran, check that the application points to the same database.",
    ),
    (
        r"ModuleNotFoundError: No module named [\"']([\w.]+)|ImportError: cannot import name [\"'](\w+)",
        "A Python package is missing",
        "Python cannot find {0} in the environment that runs the program.",
        "Activate the project's virtual environment, then install its requirements.",
    ),
    (
        r"Cannot find module [\"']([^\"']+)|Module not found: (?:Error: )?Can't resolve [\"']([^\"']+)",
        "A JavaScript module is missing",
        "{0} is not installed, or its path is misspelled.",
        "Run the install command of the project. For a local file, check the path and its capital letters.",
    ),
    (
        r"ERESOLVE unable to resolve dependency tree|ERESOLVE could not resolve",
        "Two packages need different versions",
        "npm found no version that satisfies every package.",
        "Read which package asks for the older version, and update that one first.",
    ),
    (
        r"blocked by CORS policy|No 'Access-Control-Allow-Origin'",
        "The browser blocked the request",
        "The API did not say that this page may read its answers.",
        "Add the page's address to the allowed origins of the API. A proxy in development avoids the question.",
    ),
    (
        r"(?:401 Unauthorized|HTTP 401|status code 401)",
        "You are not signed in",
        "The server needs a valid session or token and did not get one.",
        "Sign in again, and check that the request carries the token.",
    ),
    (
        r"(?:403 Forbidden|HTTP 403|status code 403)",
        "Access is refused",
        "The server knows who is asking and does not allow this action.",
        "Check the role of the account, or the CSRF token of the form.",
    ),
    (
        r"(?:500 Internal Server Error|HTTP 500|status code 500)",
        "The server failed",
        "The error happened on the server. The browser only sees its result.",
        "Read the output of the backend at that moment. The real message is there.",
    ),
    (
        r"TypeError: Cannot read propert(?:y|ies) of (undefined|null)(?: \(reading '(\w+)'\))?",
        "A value was missing",
        "The code reads a property of {0}. The data was not there yet, or the name is wrong.",
        "Find where the value comes from. Handle the loading state before reading it.",
    ),
    (
        r"NullPointerException",
        "A Java value was null",
        "A method was called on an object that was never set.",
        "The first line of the trace that names your own class shows where.",
    ),
    (
        r"KeyError: [\"']?([\w-]+)",
        "A key is missing",
        "The dictionary has no {0}.",
        "Print its keys, or read it with .get() and a default.",
    ),
    (
        r"SyntaxError|ParseError|Unexpected token",
        "The code cannot be read",
        "The parser met something it did not expect, often one line after the real mistake.",
        "Look at the line before the one that is shown for a missing bracket, quote or comma.",
    ),
    (
        r"IndentationError|TabError",
        "The indentation is wrong",
        "Python uses spaces to know what belongs together, and this line does not fit.",
        "Align it with the block around it, and use spaces only.",
    ),
    (
        r"EACCES|Permission denied|Access is denied|Accès refusé",
        "The system refused access",
        "This account may not read or change that file, port or folder.",
        "Check who owns it. Ports below 1024 need special rights, so use a higher one.",
    ),
    (
        r"ENOENT.*?[\"']([^\"']+)|No such file or directory:? ?[\"']?([^\"'\n]+)|FileNotFoundError.*?[\"']([^\"']+)",
        "A file is missing",
        "The program looks for {0} and it is not there.",
        "Check the path, and from which folder the program starts.",
    ),
    (
        r"out of memory|JavaScript heap out of memory|MemoryError|OutOfMemoryError",
        "The program ran out of memory",
        "It asked for more memory than it may use.",
        "Close other programs, or treat the data in smaller parts.",
    ),
    (
        r"(?:certificate|SSL|TLS).{0,60}(?:expired|invalid|verify failed|self.signed)",
        "The certificate was not accepted",
        "The other side could not prove who it is.",
        "Check the date of this computer, then the certificate of the server. Do not turn the check off.",
    ),
    (
        r"Could not connect to (?:the )?Docker|docker daemon is not running|error during connect.*docker",
        "Docker is not running",
        "The command reached no Docker engine.",
        "Start Docker Desktop and wait until it says that the engine is running.",
    ),
    (
        r"fatal: not a git repository",
        "This is not a Git folder",
        "Git found no repository here or in the folders above.",
        "Go to the folder of the project first.",
    ),
    (
        r"CONFLICT \(content\): Merge conflict in (\S+)",
        "Two changes touch the same lines",
        "Git could not merge {0} on its own.",
        "Open the file, keep the right lines, remove the markers, then add it and continue.",
    ),
    (
        r"ETIMEDOUT|timed out|TimeoutError",
        "The answer took too long",
        "The other side did not answer in time.",
        "Check the network and the address, then try once more.",
    ),
)

_SIGNS = re.compile(
    r"(?im)^.*(?:\b\w*(?:Error|Exception)\b[:( ]|\berror\b[:\[ ]|\bfatal\b[: ]|\bfailed\b|ERR!|EADDRINUSE|ECONNREFUSED|"
    r"Traceback|panic:|Access is denied|Permission denied|HTTP [45]\d\d|\b[45]\d\d (?:Internal|Forbidden|Unauthorized)).*$"
)


def find_error(text: str) -> str | None:
    """The last error in some output, with the lines around it."""
    lines = text.splitlines()
    hits = [index for index, line in enumerate(lines) if _SIGNS.match(line)]
    if not hits:
        return None
    last = hits[-1]
    first = last
    while first - 1 in hits or (first > 0 and last - first < 12 and lines[first - 1].startswith((" ", "\t"))):
        first -= 1
    return "\n".join(lines[max(0, first - 1) : last + 3]).strip()


def explain(text: str) -> Explanation:
    for pattern, title, meaning, next_step in _KNOWN:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL if "ECONN" not in pattern else re.IGNORECASE)
        if match:
            detail = next((group for group in match.groups() if group), None) or "it"
            return Explanation(title=title, meaning=meaning.format(detail), next_step=next_step.format(detail))
    line = next(
        (line.strip() for line in reversed(text.splitlines()) if _SIGNS.match(line)),
        text.strip().splitlines()[-1],
    )
    return Explanation(
        title="This error is new to me",
        meaning=line[:300],
        next_step="Read the first line that names a file of yours. A language model can explain more, if you connect one.",
        known=False,
    )
