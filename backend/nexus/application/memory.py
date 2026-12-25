"""Long-term memory: what the user said, what it is about, and how to find it again."""

import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select

from nexus.domain.clock import new_id, now, stamp
from nexus.domain.language.lexicon import SERVICES
from nexus.domain.language.names import Names, service_names
from nexus.domain.language.text import keys, original, words
from nexus.domain.language.things import is_address, is_path
from nexus.domain.recall import initial_importance, may_expire, score
from nexus.infrastructure.database.engine import Database, changed
from nexus.infrastructure.database.repositories import full_text, raw
from nexus.infrastructure.database.tables import Memory, MemoryEntity
from nexus.security.redaction import holds_secret

_PORT = re.compile(r"(?:\bport\b|\bport\s+(?:is|est)\b)\D{0,12}(\d{2,5})", re.IGNORECASE)
_ALIAS = (
    # "when I say the shop I mean Canzi"
    re.compile(r"(?i)^(?:when|if) i say [\"“']?(.+?)[\"”']?,? (?:i mean|it means|it is|that is) (.+)$"),
    re.compile(
        r"(?i)^quand je dis [\"“«']?\s*(.+?)\s*[\"”»']?,? (?:je parle de|c'est|ça veut dire|je veux dire) (.+)$"
    ),
    re.compile(r"(?i)^(?:ila|mli|melli) glt [\"“']?(.+?)[\"”']?,? (?:ra|rani kan9sed|ka n9sed|hiya|howa) (.+)$"),
    # "call Canzi the shop"
    re.compile(r"(?i)^call (.+?) [\"“']?((?:the |my )?[\w -]+?)[\"”']?$"),
)
# "my portfolio is walidchyboub.com": a name of the user's own for a page, a folder or a project.
_OWN = (
    re.compile(r"(?i)^(?:that )?my ([\w' -]{2,40}?) (?:is|are) (?:at |on |in |called |named )?(\S.*?)[.!]?$"),
    re.compile(
        r"(?i)^(?:que )?(?:mon|ma|mes) ([\w' -]{2,40}?) (?:est|sont|c'est|se trouve) (?:sur |dans |à )?(\S.*?)[.!]?$"
    ),
    re.compile(
        r"(?i)^(?:bli )?(?:l-|el-|l'|l )?([\w'-]{2,40}?) (?:dyali|dyalna) (?:huwa|howa|houwa|hiya|hia|rah|raha|ra) (?:f |fi )?(\S.*?)[.!]?$"
    ),
)
_OWN_PREFIX = "own."


def own_name(said: str) -> str:
    """One spelling for a name of the user's own: `l-Portfolio` and `my portfolio` are `portfolio`."""
    name = " ".join(said.casefold().split())
    for article in ("my ", "mon ", "ma ", "mes ", "l-", "el-", "l'", "the ", "le ", "la "):
        name = name.removeprefix(article)
    return name.removesuffix(" dyali").removesuffix(" dyalna").strip()


class MemoryService:
    def __init__(self, database: Database, projects: Callable[[], Names]) -> None:
        self._database = database
        self._projects = projects

    # -- learning -----------------------------------------------------------------------------

    def learn(
        self, text: str, source: str, type: str | None = None, entities: list[str] | None = None
    ) -> dict[str, Any]:
        text = text.strip()
        if holds_secret(text):
            raise ValueError("Passwords and keys are not stored.")
        subject: str | None = None
        value: str | None = None
        alias = self._alias(text)
        if type is None and alias:
            type, subject, value = "alias", alias[0], alias[1]
        elif type is None and (setting := self._setting(text)):
            type, subject, value = "preference", setting[0], setting[1]
        elif type is None and (own := self.own_of(text)):
            # A project gets another name. A page or a folder is kept as the user's own thing.
            if own[1].startswith("project:"):
                type, subject, value = "alias", own[0], own[1].removeprefix("project:")
            else:
                type, subject, value = "preference", _OWN_PREFIX + own[0], own[1]
        type = type or "fact"
        found = entities if entities is not None else self._entities(text)
        with self._database.session() as session:
            row = None
            if subject:
                # A new value for the same thing replaces the old one.
                row = session.scalars(
                    select(Memory).where(Memory.type == type, Memory.subject == subject)
                ).one_or_none()
            else:
                row = session.scalars(select(Memory).where(Memory.type == type, Memory.content == text)).first()
            if row is None:
                row = Memory(id=new_id("mem"), type=type, created_at=stamp(), accesses=0, pinned=False)
                session.add(row)
            row.content, row.subject, row.value, row.source = text, subject, value, source
            row.importance, row.accessed_at = initial_importance(type, source), stamp()
            row.entities = [MemoryEntity(entity=entity) for entity in dict.fromkeys(found)]
            session.flush()
            return _view(row)

    def _alias(self, text: str) -> tuple[str, str] | None:
        for index, pattern in enumerate(_ALIAS):
            match = pattern.match(text)
            if not match:
                continue
            spoken, meant = (match.group(1), match.group(2)) if index < 3 else (match.group(2), match.group(1))
            found = self._projects().matches(keys(meant))
            if len(found) == 1:
                tokens = [word for word in words(spoken) if word.key not in {"the", "my", "le", "la", "mon", "ma", "l"}]
                name = original(spoken, tokens)
                return (name.casefold(), found[0].named.id) if name else None
        return None

    def own_of(self, text: str) -> tuple[str, str] | None:
        """`my portfolio is walidchyboub.com` gives `("portfolio", "address:https://walidchyboub.com")`.

        Only a written address, a written path or exactly one known project is taken. Anything else stays an
        ordinary fact: "my name is Walid" names nothing that can be opened.
        """
        for pattern in _OWN:
            match = pattern.match(text.strip())
            if not match:
                continue
            name, thing = own_name(match.group(1)), match.group(2).strip().strip("\"“”«»' ")
            if not name or " is " in f" {name} ":
                continue
            if is_address(thing):
                return name, "address:" + (thing if "://" in thing else f"https://{thing}")
            if is_path(thing):
                return name, f"path:{thing}"
            projects = self._projects().matches(keys(thing))
            if len(projects) == 1:
                return name, f"project:{projects[0].named.id}"
        return None

    def owned(self) -> dict[str, str]:
        """Every name of the user's own, with what it stands for: `{"portfolio": "address:https://…"}`."""
        with self._database.session() as session:
            rows = session.scalars(
                select(Memory).where(Memory.type == "preference", Memory.subject.like(_OWN_PREFIX + "%"))
            )
            return {(row.subject or "").removeprefix(_OWN_PREFIX): row.value or "" for row in rows}

    @staticmethod
    def _setting(text: str) -> tuple[str, str] | None:
        """`postgres runs on port 5433` changes where NEXUS looks for PostgreSQL."""
        port = _PORT.search(text)
        service = service_names().matches(keys(text))
        if port and service and service[0].named.id in SERVICES and 1 <= int(port.group(1)) <= 65535:
            return f"service.{service[0].named.id}.port", port.group(1)
        return None

    def _entities(self, text: str) -> list[str]:
        said = keys(text)
        found = [match.named.id for match in self._projects().matches(said)]
        return found + [match.named.id for match in service_names().matches(said) if match.score >= 90]

    # -- reading ------------------------------------------------------------------------------

    def preference(self, subject: str) -> str | None:
        with self._database.session() as session:
            return session.scalar(select(Memory.value).where(Memory.type == "preference", Memory.subject == subject))

    def aliases(self) -> dict[str, list[str]]:
        """Other names per project, for the grammar."""
        with self._database.session() as session:
            rows = session.scalars(select(Memory).where(Memory.type == "alias"))
            names: dict[str, list[str]] = {}
            for row in rows:
                names.setdefault(row.value or "", []).append(row.subject or "")
            return names

    def recall(
        self,
        query: str = "",
        limit: int = 10,
        type: str | None = None,
        exact: bool = False,
        touch: bool = True,
    ) -> list[dict[str, Any]]:
        """The best memories for a query. `exact` keeps only those that hold every important word."""
        moment = now()
        with self._database.session() as session:
            relevance: dict[str, float] = {}
            match = full_text(query)
            if query and not match:
                return []
            if match:
                hits = raw(
                    session,
                    "SELECT memories.id, bm25(memories_search, 1.0, 2.0) FROM memories_search "
                    "JOIN memories ON memories.rowid = memories_search.rowid WHERE memories_search MATCH :match LIMIT 200",
                    match=match,
                )
                best = min((rank for _, rank in hits), default=-1.0) or -1.0
                relevance = {id: rank / best for id, rank in hits}
                for id in session.scalars(
                    select(MemoryEntity.memory_id).where(MemoryEntity.entity.in_(self._entities(query)))
                ):
                    relevance[id] = max(relevance.get(id, 0), 0.8)
                rows = list(session.scalars(select(Memory).where(Memory.id.in_(relevance))))
            else:
                rows = list(session.scalars(select(Memory)))
            if type:
                rows = [row for row in rows if row.type == type]
            if exact and query:
                wanted = _content_words(query)
                rows = [row for row in rows if wanted and wanted <= set(keys(f"{row.content} {row.subject or ''}"))]
            rows.sort(
                key=lambda row: score(
                    relevance.get(row.id, 0.0),
                    1.0 if row.pinned else row.importance,
                    datetime.fromisoformat(row.accessed_at),
                    row.accesses,
                    moment,
                ),
                reverse=True,
            )
            if touch and query:
                for row in rows[:limit]:
                    row.accessed_at, row.accesses = stamp(moment), row.accesses + 1
            return [_view(row) for row in rows[:limit]]

    def get(self, id: str) -> dict[str, Any] | None:
        with self._database.session() as session:
            row = session.get(Memory, id)
            return _view(row) if row else None

    # -- care ---------------------------------------------------------------------------------

    def edit(
        self,
        id: str,
        content: str | None = None,
        importance: float | None = None,
        pinned: bool | None = None,
    ) -> dict[str, Any] | None:
        with self._database.session() as session:
            row = session.get(Memory, id)
            if row is None:
                return None
            if content is not None and content.strip():
                if holds_secret(content):
                    raise ValueError("Passwords and keys are not stored.")
                row.content = content.strip()
                setting = self._setting(row.content) if row.type == "preference" else None
                if setting:
                    row.subject, row.value = setting
            if importance is not None:
                row.importance = min(1.0, max(0.0, importance))
            if pinned is not None:
                row.pinned = pinned
            session.flush()
            return _view(row)

    def remove(self, id: str) -> bool:
        with self._database.session() as session:
            return bool(changed(session.execute(delete(Memory).where(Memory.id == id))))

    def export(self) -> str:
        with self._database.session() as session:
            rows = session.scalars(select(Memory).order_by(Memory.created_at))
            return json.dumps([_view(row) for row in rows], ensure_ascii=False, indent=2)

    def tidy(self, keep_days: int) -> int:
        """Let go of old episodes. Returns how many were removed."""
        moment = now()
        with self._database.session() as session:
            old = [
                row.id
                for row in session.scalars(select(Memory))
                if may_expire(
                    row.type,
                    row.importance,
                    row.pinned,
                    datetime.fromisoformat(row.accessed_at),
                    moment,
                    keep_days,
                )
            ]
            session.execute(delete(Memory).where(Memory.id.in_(old)))
            return len(old)


_SMALL = set(
    keys(
        "the a an my that this is are was on in at of to for le la les un une mon ma mes que est sur dans de du des l about what i it belli dyal dyali 3la"
    )
)


def _content_words(text: str) -> set[str]:
    return {key for key in keys(text) if key not in _SMALL and len(key) > 1}


def _view(row: Memory) -> dict[str, Any]:
    return {
        "id": row.id,
        "type": row.type,
        "content": row.content,
        "subject": row.subject,
        "value": row.value,
        "source": row.source,
        "importance": row.importance,
        "pinned": row.pinned,
        "entities": [entity.entity for entity in row.entities],
        "created_at": row.created_at,
        "accessed_at": row.accessed_at,
        "accesses": row.accesses,
    }
