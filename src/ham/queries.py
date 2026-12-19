"""The SQL behind :class:`ham.core.HAM`.

Every function takes an open connection and leaves transaction handling to the caller:
``HAM`` wraps writes in one transaction and serialises access with a lock. Keeping the
SQL here keeps ``core.py`` about behaviour rather than queries.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence
from typing import Any

from ham import ranking
from ham.errors import HAMError, MemoryNotFound, MountCycle, SpaceNotFound
from ham.models import Memory, RecallHit, ScopeEntry, Space
from ham.paths import ancestors, lineage, parent
from ham.timeutil import now_iso, utcnow

MAX_QUERY_TERMS = 32
CANDIDATE_POOL = 1_000
"""Most full-text matches re-ranked per recall (best BM25 first)."""

_MEMORY_COLUMNS = (
    "m.id, m.space, m.content, m.kind, m.tags, m.pinned, m.status, m.supersedes, "
    "m.source_client, m.source_agent, m.source_session, m.created_at, m.updated_at"
)
_QUERY_TOKEN = re.compile(r"\w+")


def build_fts_query(text: str) -> str | None:
    """Turn free text into a safe FTS5 query, or None if it has no searchable words.

    Each word is quoted (so FTS5 operators and punctuation in the text are inert) and
    the words are joined with OR: a memory matching more of them scores higher.
    """
    tokens = _QUERY_TOKEN.findall((text or "").lower())
    unique = list(dict.fromkeys(tokens))[:MAX_QUERY_TERMS]
    if not unique:
        return None
    return " OR ".join(f'"{token}"' for token in unique)


def space_exists(conn: sqlite3.Connection, path: str) -> bool:
    return conn.execute("SELECT 1 FROM spaces WHERE path = ?", (path,)).fetchone() is not None


def ensure_space(conn: sqlite3.Connection, path: str, created_at: str | None = None) -> None:
    """Create ``path`` and its missing ancestors (with ``created_at``, default now)."""
    now = created_at or now_iso()
    for item in lineage(path):
        conn.execute(
            "INSERT INTO spaces (path, description, created_at) VALUES (?, NULL, ?) "
            "ON CONFLICT (path) DO NOTHING",
            (item, now),
        )


def mounts_of(conn: sqlite3.Connection, path: str) -> tuple[str, ...]:
    rows = conn.execute("SELECT target FROM mounts WHERE space = ? ORDER BY target", (path,))
    return tuple(row["target"] for row in rows)


def all_mounts(conn: sqlite3.Connection) -> dict[str, tuple[str, ...]]:
    mounts: dict[str, list[str]] = {}
    for row in conn.execute("SELECT space, target FROM mounts ORDER BY space, target"):
        mounts.setdefault(row["space"], []).append(row["target"])
    return {space: tuple(targets) for space, targets in mounts.items()}


def load_space(conn: sqlite3.Connection, path: str) -> Space:
    row = conn.execute(
        "SELECT path, description, created_at FROM spaces WHERE path = ?", (path,)
    ).fetchone()
    if row is None:
        raise SpaceNotFound(f"Space {path!r} does not exist.")
    return Space(row["path"], row["description"], row["created_at"], mounts_of(conn, path))


def add_mount(conn: sqlite3.Connection, space: str, target: str) -> None:
    """Insert a mount after checking it cannot create a cycle."""
    if target in ancestors(space):
        raise HAMError(
            f"{target!r} is an ancestor of {space!r}; its memories are already inherited."
        )
    if reaches(conn, start=target, goal=space):
        raise MountCycle(f"Mounting {target!r} into {space!r} would create a cycle.")
    conn.execute(
        "INSERT INTO mounts (space, target, created_at) VALUES (?, ?, ?) "
        "ON CONFLICT (space, target) DO NOTHING",
        (space, target, now_iso()),
    )


def reaches(conn: sqlite3.Connection, *, start: str, goal: str) -> bool:
    """True if ``goal`` is reachable from ``start`` by following mounts and parents."""
    mounts = all_mounts(conn)
    seen: set[str] = set()
    pending = [start]
    while pending:
        current = pending.pop()
        if current == goal:
            return True
        if current in seen:
            continue
        seen.add(current)
        pending.extend(mounts.get(current, ()))
        up = parent(current)
        if up is not None:
            pending.append(up)
    return False


def resolve_scope(
    conn: sqlite3.Connection, space: str, include_inherited: bool, include_mounts: bool
) -> list[ScopeEntry]:
    """The spaces a recall or briefing in ``space`` searches, with their distance."""
    scope = [ScopeEntry(space, "self", 0)]
    if include_inherited:
        scope += [
            ScopeEntry(ancestor, "ancestor", level)
            for level, ancestor in enumerate(ancestors(space), start=1)
        ]
    if include_mounts:
        seen = {entry.space for entry in scope}
        scope += [
            ScopeEntry(target, "mount", ranking.MOUNT_DISTANCE)
            for target in mounts_of(conn, space)
            if target not in seen
        ]
    return scope


def _placeholders(count: int) -> str:
    return ", ".join("?" * count)


def active_filter(
    scope: Sequence[ScopeEntry], kinds: Sequence[str] = (), tags: Sequence[str] = ()
) -> tuple[str, list[Any]]:
    """WHERE clause (on alias ``m``) for active memories in scope with optional filters."""
    spaces = [entry.space for entry in scope]
    clauses = ["m.status = 'active'", f"m.space IN ({_placeholders(len(spaces))})"]
    params: list[Any] = list(spaces)
    if kinds:
        clauses.append(f"m.kind IN ({_placeholders(len(kinds))})")
        params += kinds
    for tag in tags:
        clauses.append("EXISTS (SELECT 1 FROM json_each(m.tags) AS t WHERE t.value = ?)")
        params.append(tag)
    return " AND ".join(clauses), params


def select_active(
    conn: sqlite3.Connection,
    scope: Sequence[ScopeEntry],
    *,
    pinned: bool,
    kinds: Sequence[str] = (),
    limit: int = CANDIDATE_POOL,
) -> list[Memory]:
    """Active memories in scope with the given pinned flag, newest first."""
    where, params = active_filter(scope, kinds)
    where += " AND m.pinned = ?"
    params.append(int(pinned))
    rows = conn.execute(
        f"SELECT {_MEMORY_COLUMNS} FROM memories AS m WHERE {where} "
        "ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
        [*params, limit],
    )
    return [row_to_memory(row) for row in rows]


def recent_hits(
    conn: sqlite3.Connection,
    scope: Sequence[ScopeEntry],
    where: str,
    params: list[Any],
    limit: int,
) -> list[RecallHit]:
    origin = {entry.space: entry for entry in scope}
    now = utcnow()
    rows = conn.execute(
        f"SELECT {_MEMORY_COLUMNS} FROM memories AS m WHERE {where} "
        "ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
        [*params, limit],
    )
    hits = []
    for row in rows:
        memory = row_to_memory(row)
        entry = origin[memory.space]
        score = ranking.freshness(memory.created_at, now)
        hits.append(RecallHit(memory, score, entry.origin, entry.space))
    return hits


def search_hits(
    conn: sqlite3.Connection,
    scope: Sequence[ScopeEntry],
    where: str,
    params: list[Any],
    match: str,
    limit: int,
) -> list[RecallHit]:
    rows = conn.execute(
        f"SELECT {_MEMORY_COLUMNS}, bm25(memories_fts) AS bm25 "
        "FROM memories_fts JOIN memories AS m ON m.seq = memories_fts.rowid "
        f"WHERE memories_fts MATCH ? AND {where} ORDER BY bm25 LIMIT ?",
        [match, *params, CANDIDATE_POOL],
    ).fetchall()
    if not rows:
        return []
    origin = {entry.space: entry for entry in scope}
    best = min(row["bm25"] for row in rows)
    now = utcnow()
    hits = []
    for row in rows:
        memory = row_to_memory(row)
        entry = origin[memory.space]
        score = ranking.score(
            relevance=ranking.relevance(row["bm25"], best),
            distance=entry.distance,
            freshness=ranking.freshness(memory.created_at, now),
        )
        hits.append(RecallHit(memory, score, entry.origin, entry.space))
    hits.sort(key=lambda hit: (hit.score, hit.memory.created_at, hit.memory.id), reverse=True)
    return hits[:limit]


def row_to_memory(row: sqlite3.Row) -> Memory:
    return Memory(
        id=row["id"],
        space=row["space"],
        content=row["content"],
        kind=row["kind"],
        tags=tuple(json.loads(row["tags"])),
        pinned=bool(row["pinned"]),
        status=row["status"],
        supersedes=row["supersedes"],
        source_client=row["source_client"],
        source_agent=row["source_agent"],
        source_session=row["source_session"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def fetch_memory(conn: sqlite3.Connection, id: str) -> Memory | None:
    row = conn.execute(f"SELECT {_MEMORY_COLUMNS} FROM memories AS m WHERE m.id = ?", (id,))
    found = row.fetchone()
    return None if found is None else row_to_memory(found)


def require_memory(conn: sqlite3.Connection, id: str) -> Memory:
    memory = fetch_memory(conn, id)
    if memory is None:
        raise MemoryNotFound(f"No memory with id {id!r}.")
    return memory


def all_memories(conn: sqlite3.Connection) -> list[Memory]:
    rows = conn.execute(f"SELECT {_MEMORY_COLUMNS} FROM memories AS m ORDER BY m.created_at, m.id")
    return [row_to_memory(row) for row in rows]


def mark_superseded(conn: sqlite3.Connection, id: str, now: str) -> None:
    old = require_memory(conn, id)
    if old.status == "superseded":
        newer = conn.execute(
            "SELECT id FROM memories WHERE supersedes = ? ORDER BY created_at DESC LIMIT 1",
            (id,),
        ).fetchone()
        hint = f" by {newer['id']!r}; supersede that one instead" if newer else ""
        raise HAMError(f"Memory {id!r} is already superseded{hint}.")
    conn.execute(
        "UPDATE memories SET status = 'superseded', updated_at = ? WHERE id = ?", (now, id)
    )


def insert_memory(conn: sqlite3.Connection, memory: Memory) -> bool:
    """Insert a memory; return False if a memory with the same id already exists."""
    cursor = conn.execute(
        "INSERT INTO memories (id, space, content, kind, tags, pinned, status, supersedes, "
        "source_client, source_agent, source_session, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
        (
            memory.id,
            memory.space,
            memory.content,
            memory.kind,
            json.dumps(list(memory.tags)),
            int(memory.pinned),
            memory.status,
            memory.supersedes,
            memory.source_client,
            memory.source_agent,
            memory.source_session,
            memory.created_at,
            memory.updated_at,
        ),
    )
    return cursor.rowcount == 1
