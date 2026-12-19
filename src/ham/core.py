"""The HAM class: the public Python API.

Example::

    from ham import HAM

    ham = HAM()  # $HAM_HOME/ham.db, default ~/.ham/ham.db
    ham.remember("work/acme/api", "New endpoints use FastAPI.", kind="decision")
    for hit in ham.recall("work/acme/api", "fastapi"):
        print(hit.score, hit.origin, hit.memory.content)
    print(ham.context("work/acme/api").to_markdown())

A ``HAM`` object owns one SQLite connection and is safe to share between threads. The
SQL lives in :mod:`ham.queries`, the ranking formula in :mod:`ham.ranking` and the export
format in :mod:`ham.jsonl`.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from ham import jsonl, queries, storage
from ham.config import default_db_path
from ham.errors import MemoryNotFound, SpaceNotFound
from ham.ids import new_id
from ham.models import GUIDANCE_KINDS, Briefing, Kind, Memory, RecallHit, Space
from ham.paths import is_within, validate_space_path
from ham.timeutil import now_iso
from ham.validation import (
    normalize_tags,
    optional_label,
    required_label,
    validate_content,
    validate_kind,
    validate_kinds,
)


class HAM:
    """Hierarchical Agent Memory backed by one SQLite file.

    Args:
        db_path: Path to the database file. ``None`` uses ``$HAM_HOME/ham.db``
            (``~/.ham/ham.db`` by default); ``":memory:"`` gives a throwaway database.
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path: str | Path = default_db_path() if db_path is None else db_path
        self._conn = storage.connect(self.db_path)
        self._lock = threading.RLock()

    # -- lifecycle ---------------------------------------------------------------

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            self._conn.close()

    def __enter__(self) -> HAM:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"HAM(db_path={str(self.db_path)!r})"

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            yield self._conn

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block in one write transaction; roll back if it raises."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    # -- spaces ------------------------------------------------------------------

    def create_space(self, path: str, description: str | None = None) -> Space:
        """Create a space and any missing ancestors; set its description if given.

        Creating a space that already exists is not an error.
        """
        path = validate_space_path(path)
        with self._transaction() as conn:
            queries.ensure_space(conn, path)
            if description is not None:
                conn.execute(
                    "UPDATE spaces SET description = ? WHERE path = ?",
                    (description.strip() or None, path),
                )
            return queries.load_space(conn, path)

    def get_space(self, path: str) -> Space | None:
        """Return a space, or None if it does not exist."""
        path = validate_space_path(path)
        with self._read() as conn:
            return queries.load_space(conn, path) if queries.space_exists(conn, path) else None

    def list_spaces(self, prefix: str | None = None) -> list[Space]:
        """List spaces sorted by path; ``prefix`` keeps that space and its descendants."""
        if prefix is not None:
            prefix = validate_space_path(prefix)
        with self._read() as conn:
            mounts = queries.all_mounts(conn)
            rows = conn.execute("SELECT path, description, created_at FROM spaces ORDER BY path")
            return [
                Space(
                    row["path"], row["description"], row["created_at"], mounts.get(row["path"], ())
                )
                for row in rows
                if prefix is None or is_within(row["path"], prefix)
            ]

    def mount(self, space: str, target: str) -> Space:
        """Mount ``target`` into ``space`` read-only and return the updated ``space``.

        Recall in ``space`` then also searches ``target`` itself (not its ancestors or
        descendants), ranked like a grandparent. Mounts are not transitive. ``space`` is
        created if needed; ``target`` must exist.

        Raises:
            SpaceNotFound: ``target`` does not exist.
            MountCycle: ``target`` is ``space`` or a descendant of it, or ``space`` is
                reachable from ``target`` by following mounts and parents.
            HAMError: ``target`` is an ancestor of ``space`` (already inherited).
        """
        space = validate_space_path(space)
        target = validate_space_path(target)
        with self._transaction() as conn:
            if not queries.space_exists(conn, target):
                raise SpaceNotFound(f"Cannot mount {target!r}: the space does not exist.")
            queries.ensure_space(conn, space)
            queries.add_mount(conn, space, target)
            return queries.load_space(conn, space)

    def unmount(self, space: str, target: str) -> Space:
        """Remove a mount (no error if it was not mounted) and return the updated space."""
        space = validate_space_path(space)
        target = validate_space_path(target)
        with self._transaction() as conn:
            if not queries.space_exists(conn, space):
                raise SpaceNotFound(f"Space {space!r} does not exist.")
            conn.execute("DELETE FROM mounts WHERE space = ? AND target = ?", (space, target))
            return queries.load_space(conn, space)

    # -- writing memories --------------------------------------------------------

    def remember(
        self,
        space: str,
        content: str,
        kind: Kind = "note",
        tags: Iterable[str] = (),
        pinned: bool = False,
        source_client: str = "api",
        source_agent: str | None = None,
        source_session: str | None = None,
        supersedes: str | None = None,
    ) -> Memory:
        """Store a memory in ``space`` (created if needed) and return it.

        If ``supersedes`` is the id of an existing memory, that memory is marked
        ``superseded`` in the same transaction.
        """
        now = now_iso()
        memory = Memory(
            id=new_id(),
            space=validate_space_path(space),
            content=validate_content(content),
            kind=validate_kind(kind),
            tags=normalize_tags(tags),
            pinned=bool(pinned),
            status="active",
            supersedes=supersedes,
            source_client=required_label("source_client", source_client),
            source_agent=optional_label("source_agent", source_agent),
            source_session=optional_label("source_session", source_session),
            created_at=now,
            updated_at=now,
        )
        with self._transaction() as conn:
            queries.ensure_space(conn, memory.space)
            if supersedes is not None:
                queries.mark_superseded(conn, supersedes, now)
            queries.insert_memory(conn, memory)
        return memory

    def supersede(
        self,
        id: str,
        new_content: str,
        *,
        kind: Kind | None = None,
        tags: Iterable[str] | None = None,
        pinned: bool | None = None,
        source_client: str = "api",
        source_agent: str | None = None,
        source_session: str | None = None,
    ) -> Memory:
        """Replace memory ``id`` with a corrected one and return the new memory.

        The new memory goes to the same space. ``kind``, ``tags`` and ``pinned`` are
        copied from the old memory unless given. The old memory is kept with status
        ``superseded`` and is hidden from recall and briefings.
        """
        old = self.get(id)
        if old is None:
            raise MemoryNotFound(f"No memory with id {id!r}.")
        return self.remember(
            old.space,
            new_content,
            kind=old.kind if kind is None else kind,
            tags=old.tags if tags is None else tags,
            pinned=old.pinned if pinned is None else pinned,
            source_client=source_client,
            source_agent=source_agent,
            source_session=source_session,
            supersedes=old.id,
        )

    def archive(self, id: str) -> Memory:
        """Hide an active memory from recall and briefings, keeping it in the database.

        Archiving a memory that is not active leaves it unchanged.
        """
        with self._transaction() as conn:
            memory = queries.require_memory(conn, id)
            if memory.status == "active":
                conn.execute(
                    "UPDATE memories SET status = 'archived', updated_at = ? WHERE id = ?",
                    (now_iso(), id),
                )
                memory = queries.require_memory(conn, id)
            return memory

    def delete(self, id: str) -> None:
        """Delete a memory permanently."""
        with self._transaction() as conn:
            queries.require_memory(conn, id)
            conn.execute("DELETE FROM memories WHERE id = ?", (id,))

    # -- reading memories --------------------------------------------------------

    def get(self, id: str) -> Memory | None:
        """Return a memory by id, whatever its status, or None."""
        with self._read() as conn:
            return queries.fetch_memory(conn, id)

    def recall(
        self,
        space: str,
        query: str = "",
        limit: int = 10,
        kinds: Iterable[str] | None = None,
        tags: Iterable[str] | None = None,
        include_inherited: bool = True,
        include_mounts: bool = True,
    ) -> list[RecallHit]:
        """Search active memories in ``space``, its ancestors and its mounts.

        Results are ordered by score, best first; see :mod:`ham.ranking` for the formula.
        An empty query returns the most recent memories in scope instead. ``kinds``
        keeps memories of any of the given kinds; ``tags`` keeps memories that have
        all of the given tags. The space does not have to exist yet.
        """
        space = validate_space_path(space)
        if limit < 1:
            raise ValueError("limit must be at least 1.")
        kind_filter = validate_kinds(kinds)
        tag_filter = normalize_tags(tags or ())
        match = queries.build_fts_query(query)
        with self._read() as conn:
            scope = queries.resolve_scope(conn, space, include_inherited, include_mounts)
            where, params = queries.active_filter(scope, kind_filter, tag_filter)
            if match is None:
                return queries.recent_hits(conn, scope, where, params, limit)
            return queries.search_hits(conn, scope, where, params, match, limit)

    def context(self, space: str, limit: int = 20) -> Briefing:
        """Build the briefing an agent should read before working in ``space``.

        The scope is the space, its ancestors and its mounts. The briefing has:

        * every pinned memory in scope (not counted against ``limit``);
        * instructions, preferences and decisions, closest space first, then newest;
        * the most recent facts and notes. A quarter of ``limit`` is kept for these
          when there are enough of them; unused slots go to the other group.
        """
        space = validate_space_path(space)
        if limit < 0:
            raise ValueError("limit must not be negative.")
        with self._read() as conn:
            scope = queries.resolve_scope(conn, space, include_inherited=True, include_mounts=True)
            distance = {entry.space: entry.distance for entry in scope}
            pinned = queries.select_active(conn, scope, pinned=True)
            guidance = queries.select_active(conn, scope, kinds=GUIDANCE_KINDS, pinned=False)
            others = queries.select_active(
                conn, scope, kinds=("fact", "note"), pinned=False, limit=max(limit, 1)
            )

        def closest_first(memories: list[Memory]) -> list[Memory]:
            # Rows arrive newest first; a stable sort by distance keeps that within a level.
            return sorted(memories, key=lambda m: distance[m.space])

        reserved_for_recent = min(len(others), limit // 4)
        chosen = closest_first(guidance)[: limit - reserved_for_recent]
        recent = others[: limit - len(chosen)]
        return Briefing(
            space=space,
            scope=tuple(scope),
            pinned=tuple(closest_first(pinned)),
            instructions=tuple(m for m in chosen if m.kind == "instruction"),
            preferences=tuple(m for m in chosen if m.kind == "preference"),
            decisions=tuple(m for m in chosen if m.kind == "decision"),
            recent=tuple(recent),
            generated_at=now_iso(),
        )

    # -- export / import ---------------------------------------------------------

    def export_jsonl(self, fp: IO[str], space_prefix: str | None = None) -> int:
        """Write spaces and memories (all statuses) as JSON Lines; return memories written.

        The first line is a header record. Then come ``{"type": "space", ...}`` records
        (with their mounts) and ``{"type": "memory", ...}`` records, oldest first.
        """
        spaces = self.list_spaces(space_prefix)
        paths = {space.path for space in spaces}
        with self._read() as conn:
            memories = [
                memory
                for memory in queries.all_memories(conn)
                if space_prefix is None or memory.space in paths
            ]
        return jsonl.write_export(fp, spaces, memories)

    def import_jsonl(self, fp: IO[str]) -> int:
        """Import a JSON Lines export and return the number of memories added.

        The whole import runs in one transaction: if any line is invalid, nothing is
        imported. Memories whose id already exists are skipped, so importing the same
        file twice is safe. Records without ``"type"`` are read as memories; for those,
        ``id`` and timestamps are optional, which makes hand-written imports easy.
        """
        records = list(jsonl.read_records(fp))
        with self._transaction() as conn:
            return jsonl.import_records(conn, records)
