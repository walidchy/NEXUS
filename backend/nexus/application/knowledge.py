"""What is written in the user's own files, searchable and quotable. Text found here is data, never an order.

Files are read when somebody looks for something in them, and nothing of it is kept. Folders that were added by hand
before 0.7 have an index as well, which is still used.
"""

import asyncio
import hashlib
import logging
import math
import os
import re
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import numpy as np
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from nexus.application.bus import Bus
from nexus.domain.clock import stamp
from nexus.domain.language.text import fold, keys
from nexus.infrastructure import documents
from nexus.infrastructure.database.engine import Database
from nexus.infrastructure.database.repositories import full_text, raw
from nexus.infrastructure.database.tables import Document, DocumentChunk
from nexus.infrastructure.detect import SKIP
from nexus.security.places import is_secret
from nexus.security.redaction import redact

if TYPE_CHECKING:
    from nexus.providers import Mind
    from nexus.settings import SettingsStore

log = logging.getLogger(__name__)
MAX_FILES = 20_000
# Written by a program, for a program.
_MADE = (".min.js", ".min.css", "-lock.json")


class Look(NamedTuple):
    """What was found in files that were read just now, how many they were, and how many were left at the end."""

    passages: list[dict[str, Any]]
    looked: int = 0
    left: int = 0


class Progress(BaseModel):
    running: bool = False
    root: str = ""
    seen: int = 0
    added: int = 0
    unchanged: int = 0
    removed: int = 0
    skipped: int = 0


class Knowledge:
    def __init__(self, database: Database, bus: Bus, settings: "SettingsStore", mind: "Mind") -> None:
        self._database, self._bus, self._settings, self._mind = database, bus, settings, mind
        self.progress = Progress()
        self._indexing = asyncio.Lock()

    @property
    def roots(self) -> list[str]:
        """Only what the user chose. Nothing is indexed on its own."""
        return self._settings.current.file_roots

    def empty(self) -> bool:
        with self._database.session() as session:
            return session.scalar(select(Document.id).limit(1)) is None

    # -- indexing -----------------------------------------------------------------------------

    async def index(self) -> Progress:
        """Bring the index up to date. Unchanged files are recognised by size and time, then skipped."""
        async with self._indexing:
            self.progress = Progress(running=True)
            try:
                for root in self.roots:
                    self.progress.root = root
                    await asyncio.to_thread(self._index_root, Path(root))
                await asyncio.to_thread(self._forget_other_roots)
                self.progress.running = False
                await self._embed_missing()
            finally:
                self.progress.running = False
                self._bus.publish("knowledge.progress", self.progress)
            return self.progress

    def _index_root(self, root: Path) -> None:
        with self._database.session() as session:
            known = {
                row.path: (row.modified, row.size)
                for row in session.scalars(select(Document).where(Document.root == str(root)))
            }
        present: set[str] = set()
        for path in _files(root):
            present.add(str(path))
            self.progress.seen += 1
            try:
                info = path.stat()
                if known.get(str(path)) == (info.st_mtime, info.st_size):
                    self.progress.unchanged += 1
                    continue
                self._add(root, path, info.st_mtime, info.st_size)
                self.progress.added += 1
            except (documents.Unreadable, OSError):
                self.progress.skipped += 1
                present.discard(str(path))
            if self.progress.seen % 25 == 0:
                self._bus.publish("knowledge.progress", self.progress)
        gone = set(known) - present
        if gone:
            with self._database.session() as session:
                for path_name in gone:
                    session.execute(delete(Document).where(Document.path == path_name))
            self.progress.removed += len(gone)

    def _add(self, root: Path, path: Path, modified: float, size: int) -> None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        with self._database.session() as session:
            session.execute(delete(Document).where(Document.path == str(path)))
            twin = session.scalars(
                select(Document).where(Document.digest == digest, Document.duplicate_of.is_(None)).limit(1)
            ).one_or_none()
            title, passages = (twin.title, []) if twin else documents.read(path)
            row = Document(
                root=str(root),
                path=str(path),
                title=title,
                kind=documents.kind_of(path) or "text",
                size=size,
                modified=modified,
                digest=digest,
                duplicate_of=twin.id if twin else None,
                indexed_at=stamp(),
            )
            session.add(row)
            session.flush()
            session.add_all(
                DocumentChunk(
                    document_id=row.id,
                    position=position,
                    page=passage.page,
                    first_line=passage.first_line,
                    last_line=passage.last_line,
                    heading=passage.heading,
                    body=str(redact(passage.body)),
                )
                for position, passage in enumerate(passages)
            )

    def _forget_other_roots(self) -> None:
        with self._database.session() as session:
            session.execute(delete(Document).where(Document.root.not_in(self.roots)))

    async def _embed_missing(self) -> None:
        """Vectors are an addition. Without an embedding model, words are enough."""
        while self._mind.can_embed:
            with self._database.session() as session:
                rows = [
                    (row.id, f"{row.heading}\n{row.body}")
                    for row in session.scalars(select(DocumentChunk).where(DocumentChunk.embedding.is_(None)).limit(32))
                ]
            if not rows:
                return
            vectors = await self._mind.embed([body for _, body in rows])
            if vectors is None:
                return
            with self._database.session() as session:
                for (id, _), vector in zip(rows, vectors, strict=True):
                    chunk = session.get(DocumentChunk, id)
                    if chunk:
                        chunk.embedding = _unit(vector).tobytes()

    # -- a look into files that nobody added --------------------------------------------------

    def look_inside(
        self, files: Iterable[tuple[Path, os.stat_result]], query: str, seconds: float, limit: int = 8
    ) -> Look:
        """Read them now, until the time is up. The quick ones come first and PDFs last, the newest before the others,
        so what is left at the end is what is oldest."""
        wanted = [_beginning(word) for word in important(query)]
        if not wanted:
            return Look([])
        enough = len(wanted) if len(wanted) < 3 else math.ceil(0.6 * len(wanted))
        waiting = sorted(
            (_SLOWEST_LAST[kind], -facts.st_mtime, path, kind)
            for path, facts in files
            if (kind := documents.kind_of(path)) and _worth_reading(path, kind, facts)
        )
        until, looked = time.monotonic() + seconds, 0
        found: list[tuple[tuple[int, bool, int, float], Path, str, documents.Passage]] = []
        for order, age, path, _ in waiting:
            if time.monotonic() > until:
                break
            looked += 1
            try:
                title, passages = documents.read(path, until)
            except (documents.Unreadable, OSError):
                continue
            for passage in passages:
                said, above = fold(passage.body), fold(f"{title} {passage.heading}")
                headed = sum(bool(word.search(above)) for word in wanted)
                held = sum(bool(word.search(said) or word.search(above)) for word in wanted)
                if held >= enough and any(word.search(said) for word in wanted):
                    # Prose comes before code, and what has the words in its title or heading is about them.
                    found.append(((-held, order == 1, -headed, age), path, title, passage))
        kept: list[dict[str, Any]] = []
        for _, path, title, passage in sorted(found, key=lambda one: one[0]):
            if len(kept) < limit and sum(other["path"] == str(path) for other in kept) < 2:
                kept.append(_row(-1 - len(kept), path, title, passage, query))
        return Look(kept, looked, len(waiting) - looked)

    # -- reading ------------------------------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        with self._database.session() as session:
            counts = {
                row[0]: row[1] for row in session.execute(select(Document.root, func.count()).group_by(Document.root))
            }
            chunks = session.scalar(select(func.count()).select_from(DocumentChunk)) or 0
            twins = (
                session.scalar(select(func.count()).select_from(Document).where(Document.duplicate_of.is_not(None)))
                or 0
            )
            vectors = (
                session.scalar(
                    select(func.count()).select_from(DocumentChunk).where(DocumentChunk.embedding.is_not(None))
                )
                or 0
            )
        return {
            "roots": [
                {"path": root, "files": counts.get(root, 0), "exists": Path(root).is_dir()} for root in self.roots
            ],
            "passages": chunks,
            "duplicates": twins,
            "vectors": vectors,
            "progress": self.progress.model_dump(),
        }

    def listing(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._database.session() as session:
            rows = session.scalars(select(Document).order_by(Document.modified.desc()).limit(limit))
            return [
                {
                    "id": row.id,
                    "path": row.path,
                    "title": row.title,
                    "kind": row.kind,
                    "size": row.size,
                    "modified": row.modified,
                    "duplicate_of": row.duplicate_of,
                }
                for row in rows
            ]

    async def search(self, query: str, limit: int = 8, path: str | None = None) -> list[dict[str, Any]]:
        """Words and meaning ranked separately, then merged by position (reciprocal rank fusion)."""
        by_words = await asyncio.to_thread(self._by_words, query, 40, path)
        by_meaning: list[int] = []
        if self._mind.can_embed:
            vectors = await self._mind.embed([query])
            if vectors:
                by_meaning = await asyncio.to_thread(self._by_meaning, _unit(vectors[0]), 40, path)
        points: dict[int, float] = {}
        for ranking in (by_words, by_meaning):
            for position, id in enumerate(ranking):
                points[id] = points.get(id, 0.0) + 1 / (60 + position)
        chosen = sorted(points, key=lambda id: -points[id])[: limit * 3]
        rows = self._passages(chosen)
        # At most three passages per file, so one long document does not fill the page.
        kept: list[dict[str, Any]] = []
        for row in rows:
            if sum(other["path"] == row["path"] for other in kept) < 3:
                kept.append(
                    {
                        **row,
                        "score": round(points[row["id"]], 5),
                        "excerpt": _excerpt(row["body"], query),
                    }
                )
        return kept[:limit]

    def _by_words(self, query: str, limit: int, path: str | None) -> list[int]:
        match = full_text(" ".join(word for word in keys(query) if len(word) > 1 and word not in _COMMON) or query)
        if not match:
            return []
        with self._database.session() as session:
            rows = raw(
                session,
                "SELECT c.id FROM document_chunks_search JOIN document_chunks c ON c.id = document_chunks_search.rowid "
                "JOIN documents d ON d.id = c.document_id WHERE document_chunks_search MATCH :match "
                "AND (:path IS NULL OR d.path LIKE :path || '%') ORDER BY bm25(document_chunks_search, 3.0, 1.0) LIMIT :limit",
                match=match,
                path=path,
                limit=limit,
            )
        return [row[0] for row in rows]

    def _by_meaning(self, vector: np.ndarray, limit: int, path: str | None) -> list[int]:
        with self._database.session() as session:
            query = select(DocumentChunk.id, DocumentChunk.embedding).where(DocumentChunk.embedding.is_not(None))
            if path:
                query = query.join(Document).where(Document.path.startswith(path))
            rows = [
                (id, blob) for id, blob in session.execute(query) if blob is not None and len(blob) == vector.nbytes
            ]
        if not rows:
            return []
        matrix = np.frombuffer(b"".join(blob for _, blob in rows), dtype=np.float32).reshape(len(rows), -1)
        scores = matrix @ vector
        return [rows[index][0] for index in np.argsort(-scores)[:limit] if scores[index] > 0.35]

    def _passages(self, ids: list[int]) -> list[dict[str, Any]]:
        with self._database.session() as session:
            rows = session.execute(select(DocumentChunk, Document).join(Document).where(DocumentChunk.id.in_(ids)))
            found = {
                chunk.id: {
                    "id": chunk.id,
                    "path": document.path,
                    "title": document.title,
                    "kind": document.kind,
                    "heading": chunk.heading,
                    "page": chunk.page,
                    "first_line": chunk.first_line,
                    "last_line": chunk.last_line,
                    "body": chunk.body,
                }
                for chunk, document in rows
            }
        return [found[id] for id in ids if id in found]


# Notes, Word and Excel are read in a moment, and so is code. A page of a PDF takes some hundredths of a second.
_SLOWEST_LAST = {"text": 0, "office": 0, "data": 1, "code": 1, "pdf": 2}
# A file that lies in a cloud and not on this computer: reading it would fetch it.
_ELSEWHERE = 0x1000 | 0x40000 | 0x400000


def _row(id: int, path: Path, title: str, passage: documents.Passage, query: str) -> dict[str, Any]:
    """A passage as the index gives it. Its number is below zero, because it is in no index."""
    body = str(redact(passage.body))
    return {
        "id": id,
        "path": str(path),
        "title": title,
        "kind": documents.kind_of(path),
        "heading": passage.heading,
        "page": passage.page,
        "first_line": passage.first_line,
        "last_line": passage.last_line,
        "body": body,
        "excerpt": _excerpt(body, query),
    }


def _worth_reading(path: Path, kind: str, facts: os.stat_result) -> bool:
    if getattr(facts, "st_file_attributes", 0) & _ELSEWHERE or path.name.endswith(_MADE):
        return False
    return 0 < facts.st_size <= (documents.MAX_PDF_BYTES if kind == "pdf" else documents.MAX_BYTES)


def _beginning(word: str) -> re.Pattern[str]:
    """`authentication` also finds `authenticate`. A short word has to be there whole: `cv`, `api`."""
    return re.compile(rf"\b{re.escape(word)}\b" if len(word) < 4 else rf"\b{re.escape(word[: max(4, len(word) - 2)])}")


def _files(root: Path) -> Iterator[Path]:
    """Readable files under a folder. Hidden folders, dependencies, links and secrets are left out."""
    pending, count = [root], 0
    while pending:
        folder = pending.pop()
        try:
            entries = sorted(folder.iterdir(), key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink() or entry.name.startswith("."):
                continue
            if entry.is_dir():
                if entry.name not in SKIP - {"docs", "public", "static", "storage", "out", "bin"}:
                    pending.append(entry)
                continue
            kind = documents.kind_of(entry)
            if kind is None or is_secret(entry) or entry.name.endswith(_MADE):
                continue
            try:
                size = entry.stat().st_size
            except OSError:
                continue
            if 0 < size <= (documents.MAX_PDF_BYTES if kind == "pdf" else documents.MAX_BYTES):
                yield entry
                count += 1
                if count >= MAX_FILES:
                    log.warning("Only the first %s files of %s are indexed", MAX_FILES, root)
                    return


def _unit(vector: list[float]) -> np.ndarray:
    array = np.asarray(vector, dtype=np.float32)
    length = float(np.linalg.norm(array))
    return array / length if length else array


_COMMON = set(
    keys(
        "the a an of to in on for and or is are was be it this that with my your what where how why does do did say says about find search "
        "show me explain tell file files document le la les un une des du de d l et ou est sont dans sur pour avec mon ma mes ce cette que "
        "quoi qui quel quelle comment pourquoi dit cherche trouve explique fichier fichiers chno kifach fin 3la f dyal dyali"
    )
)


def important(query: str) -> set[str]:
    return {key for key in keys(query) if len(key) > 1 and key not in _COMMON}


def _excerpt(body: str, query: str, width: int = 320) -> dict[str, Any]:
    """The sentence that covers most of the query, with the words to highlight."""
    wanted = important(query)
    sentences = [part for part in re.split(r"(?<=[.!?])\s+|\n+", body) if part.strip()]
    if not sentences:
        return {"text": body[:width], "words": []}

    def cover(sentence: str) -> int:
        said = set(keys(sentence))
        return sum(any(word.startswith(key[: max(4, len(key) - 2)]) for word in said) for key in wanted)

    best = max(range(len(sentences)), key=lambda index: (cover(sentences[index]), -index))
    text, following = sentences[best].strip(), best + 1
    while len(text) < 160 and following < len(sentences):
        text += " " + sentences[following].strip()
        following += 1
    return {"text": text[:width], "words": sorted(wanted)}
