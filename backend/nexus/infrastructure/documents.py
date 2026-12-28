"""Turns a file into passages with their place in the file, so an answer can point to its source."""

import csv
import io
import json
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from nexus.infrastructure import office

CODE = frozenset(
    [
        "py",
        "js",
        "jsx",
        "ts",
        "tsx",
        "java",
        "kt",
        "kts",
        "php",
        "rb",
        "go",
        "rs",
        "c",
        "h",
        "cpp",
        "hpp",
        "cs",
        "swift",
        "dart",
        "scala",
        "sql",
        "sh",
        "ps1",
        "bat",
        "css",
        "scss",
        "html",
        "vue",
        "svelte",
    ]
)
TEXT = frozenset(["md", "markdown", "txt", "rst", "adoc", "log", "tex"])
DATA = frozenset(["json", "csv", "tsv", "yaml", "yml", "toml", "ini", "cfg", "xml"])
OFFICE = frozenset(["docx", "xlsx", "pptx"])
READABLE = CODE | TEXT | DATA | OFFICE | {"pdf"}
# It tells of every font it does not know, once for each page.
logging.getLogger("pypdf").setLevel(logging.ERROR)
MAX_BYTES = 1_500_000
MAX_PDF_BYTES = 40_000_000
_SIZE = 1400


@dataclass(frozen=True, slots=True)
class Passage:
    body: str
    heading: str
    first_line: int
    last_line: int
    page: int | None = None


class Unreadable(Exception):
    pass


def kind_of(path: Path) -> str | None:
    suffix = path.suffix.lower().lstrip(".")
    if suffix not in READABLE:
        return None
    if suffix in OFFICE:
        return "office"
    return "pdf" if suffix == "pdf" else "code" if suffix in CODE else "data" if suffix in DATA else "text"


def read(path: Path, until: float = float("inf")) -> tuple[str, list[Passage]]:
    """The document's title and its passages. A long PDF is read page by page, no longer than `until`."""
    kind = kind_of(path)
    if kind is None:
        raise Unreadable("This kind of file is not supported.")
    if kind == "pdf":
        return _pdf(path, until)
    if kind == "office":
        try:
            text = office.read(path)
        except office.Unreadable as error:
            raise Unreadable(str(error)) from error
        return path.name, list(_table(text, ",") if path.suffix.casefold() == ".xlsx" else _prose(text))
    raw = path.read_bytes()
    if b"\0" in raw[:4096]:
        raise Unreadable("This is not a text file.")
    text = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        return path.name, list(_table(text, "\t" if suffix == ".tsv" else ","))
    if suffix == ".json":
        return path.name, list(_json(text))
    if kind == "code":
        return path.name, list(_code(text))
    title = re.search(r"(?m)^#\s+(.+)$", text) if suffix in {".md", ".markdown"} else None
    return (title.group(1).strip() if title else path.name), list(_prose(text))


def _pack(lines: list[str], first: int, heading: str, page: int | None = None) -> Iterator[Passage]:
    """Group lines up to a comfortable size, breaking at blank lines when possible."""
    start, size, blank = 0, 0, -1
    for index, line in enumerate(lines):
        size += len(line) + 1
        if not line.strip():
            blank = index
        if size >= _SIZE:
            end = blank if blank > start + 2 else index
            body = "\n".join(lines[start : end + 1]).strip()
            if body:
                yield Passage(body, heading, first + start, first + end, page)
            start, blank = end + 1, -1
            size = sum(len(rest) + 1 for rest in lines[start : index + 1])
    body = "\n".join(lines[start:]).strip()
    if body:
        yield Passage(body, heading, first + start, first + len(lines) - 1, page)


def _prose(text: str) -> Iterator[Passage]:
    """One section at a time, with the path of headings above it."""
    trail: list[tuple[int, str]] = []
    section: list[str] = []
    first, fenced = 1, False
    lines = text.split("\n")
    for number, line in enumerate(lines, start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        match = None if fenced else re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        if match:
            yield from _pack(section, first, " › ".join(name for _, name in trail))
            level = len(match.group(1))
            trail = [
                *((depth, name) for depth, name in trail if depth < level),
                (level, match.group(2)),
            ]
            section, first = [], number + 1
            continue
        section.append(line)
    yield from _pack(section, first, " › ".join(name for _, name in trail))


_DEFINITION = re.compile(
    r"^(?:export\s+|default\s+|public\s+|private\s+|protected\s+|static\s+|async\s+|abstract\s+|final\s+|pub\s+)*"
    r"(?:def|class|function|interface|type|enum|struct|trait|impl|fn|func|const\s+\w+\s*=\s*(?:async\s*)?\(|CREATE\s+TABLE)\b\s*([\w$.]+)?",
    re.IGNORECASE,
)


def _code(text: str) -> Iterator[Passage]:
    """Top-level definitions stay whole when they fit, and give the passage its name."""
    lines = text.split("\n")
    cuts = [index for index, line in enumerate(lines) if line and not line[0].isspace() and _DEFINITION.match(line)]
    # A decorator or a comment right above belongs to the definition.
    starts = []
    for cut in cuts:
        while cut > 0 and re.match(r"^(@|#|//|/\*|\*|\s\*)", lines[cut - 1]):
            cut -= 1
        starts.append(cut)
    bounds = [0, *starts, len(lines)]
    group: list[str] = []
    first, name = 1, ""
    for begin, end in pairwise(bounds):
        block = lines[begin:end]
        label = next((match.group(1) or "" for line in block if (match := _DEFINITION.match(line))), "")
        if group and sum(map(len, group)) + sum(map(len, block)) > _SIZE:
            yield from _pack(group, first, name)
            group, first, name = [], begin + 1, ""
        name = ", ".join(filter(None, [name, label]))[:120]
        group += block
    yield from _pack(group, first, name)


def _json(text: str) -> Iterator[Passage]:
    try:
        json.loads(text)
    except ValueError as error:
        raise Unreadable("This JSON file is not valid.") from error
    yield from _pack(text.split("\n") if "\n" in text else re.sub(r"([,{\[])", r"\1\n", text).split("\n"), 1, "")


def _table(text: str, separator: str) -> Iterator[Passage]:
    """Each group of rows repeats the column names, so a passage makes sense on its own."""
    rows = list(csv.reader(io.StringIO(text), delimiter=separator))
    if not rows:
        return
    header, body = rows[0], rows[1:]
    for start in range(0, max(len(body), 1), 12):
        group = body[start : start + 12]
        lines = [
            "; ".join(f"{name}: {value}" for name, value in zip(header, row, strict=False) if value) for row in group
        ]
        yield Passage(
            "\n".join(lines) or "; ".join(header),
            ", ".join(header)[:160],
            start + 2,
            start + 1 + len(group),
        )


def _pdf(path: Path, until: float) -> tuple[str, list[Passage]]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as error:
        raise Unreadable("PDF support is not installed.") from error
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise Unreadable("This PDF is protected by a password.")
        stated = reader.metadata.title if reader.metadata else None
        title = str(stated or "").strip() or path.name
        passages = []
        for number, page in enumerate(reader.pages, start=1):
            if time.monotonic() > until:
                break
            lines = [line.rstrip() for line in (page.extract_text() or "").split("\n")]
            passages += list(_pack(lines, 1, f"Page {number}", number))
    except (PyPdfError, ValueError, KeyError, OSError, RecursionError) as error:
        raise Unreadable("This PDF could not be read.") from error
    if not passages:
        raise Unreadable("This PDF holds pictures of pages, not text.")
    return title[:200], passages
