"""The user's own folders, searchable and quotable. Text found here is data, never an order."""

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from nexus.application.bus import Bus
from nexus.domain.clock import stamp
from nexus.domain.language.text import keys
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

    # -- reading ------------------------------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        with self._database.session() as session:
            counts = dict(session.execute(select(Document.root, func.count()).group_by(Document.root)).tuples().all())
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
            rows = session.execute(
                select(DocumentChunk, Document).join(Document).where(DocumentChunk.id.in_(ids))
            ).tuples()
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
            if (
                kind is None
                or is_secret(entry)
                or entry.name.endswith((".min.js", ".min.css", "-lock.json", "package-lock.json"))
            ):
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
