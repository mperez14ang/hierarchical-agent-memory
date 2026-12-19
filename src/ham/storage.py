"""SQLite storage: connection setup and schema migrations.

Everything lives in one SQLite file. The schema version is kept in
``PRAGMA user_version``; :func:`migrate` applies the scripts in :data:`MIGRATIONS` that a
database has not seen yet, each one in its own transaction.

Full-text search uses an FTS5 table, ``memories_fts``, in *external content* mode: it
indexes ``memories.content`` and ``memories.tags`` without storing a second copy, and
triggers keep it in sync on insert, update and delete.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from ham.errors import ConfigError

BUSY_TIMEOUT_MS = 5_000

_SCHEMA_V1 = """
CREATE TABLE spaces (
    path        TEXT PRIMARY KEY,
    description TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE mounts (
    space      TEXT NOT NULL REFERENCES spaces(path) ON DELETE CASCADE,
    target     TEXT NOT NULL REFERENCES spaces(path) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (space, target)
);

CREATE TABLE memories (
    seq            INTEGER PRIMARY KEY,
    id             TEXT NOT NULL UNIQUE,
    space          TEXT NOT NULL REFERENCES spaces(path),
    content        TEXT NOT NULL,
    kind           TEXT NOT NULL DEFAULT 'note'
                   CHECK (kind IN ('fact', 'decision', 'preference', 'instruction', 'note')),
    tags           TEXT NOT NULL DEFAULT '[]',  -- JSON array of strings
    pinned         INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    status         TEXT NOT NULL DEFAULT 'active'
                   CHECK (status IN ('active', 'superseded', 'archived')),
    supersedes     TEXT,
    source_client  TEXT NOT NULL,
    source_agent   TEXT,
    source_session TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE INDEX memories_space_status ON memories (space, status, created_at);
CREATE INDEX memories_supersedes ON memories (supersedes);

CREATE VIRTUAL TABLE memories_fts USING fts5 (
    content,
    tags,
    content = 'memories',
    content_rowid = 'seq',
    tokenize = 'porter unicode61 remove_diacritics 2'
);

CREATE TRIGGER memories_fts_insert AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts (rowid, content, tags) VALUES (new.seq, new.content, new.tags);
END;

CREATE TRIGGER memories_fts_delete AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts (memories_fts, rowid, content, tags)
    VALUES ('delete', old.seq, old.content, old.tags);
END;

CREATE TRIGGER memories_fts_update AFTER UPDATE OF content, tags ON memories BEGIN
    INSERT INTO memories_fts (memories_fts, rowid, content, tags)
    VALUES ('delete', old.seq, old.content, old.tags);
    INSERT INTO memories_fts (rowid, content, tags) VALUES (new.seq, new.content, new.tags);
END;
"""

MIGRATIONS: tuple[str, ...] = (_SCHEMA_V1,)
"""Migration scripts; script ``i`` upgrades a database from version ``i`` to ``i + 1``."""

SCHEMA_VERSION = len(MIGRATIONS)


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open (and create if needed) a HAM database and bring its schema up to date.

    ``db_path`` may be ``":memory:"`` for a throwaway database.
    """
    target = str(db_path)
    if target != ":memory:":
        path = Path(db_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        target = str(path)
    # isolation_level=None: HAM manages transactions itself (see HAM._transaction).
    # check_same_thread=False: the MCP server runs tools in worker threads; HAM
    # serialises access to the connection with a lock.
    conn = sqlite3.connect(target, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys = ON")
        _enable_wal(conn)
        _require_fts5(conn)
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _enable_wal(conn: sqlite3.Connection) -> None:
    """Switch the database to WAL mode, waiting while another connection is writing.

    SQLite does not call the busy handler for this pragma, so without the retry a process
    that opens a new database while another process is creating its schema fails at once
    with "database is locked".
    """
    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def _require_fts5(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("CREATE VIRTUAL TABLE temp.ham_fts5_probe USING fts5(x)")
        conn.execute("DROP TABLE temp.ham_fts5_probe")
    except sqlite3.OperationalError as exc:  # pragma: no cover - depends on the SQLite build
        raise ConfigError(
            "HAM needs SQLite with the FTS5 extension, which this Python's sqlite3 lacks."
        ) from exc


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations and return the resulting schema version."""
    current = schema_version(conn)
    if current > SCHEMA_VERSION:
        raise ConfigError(
            f"This database has schema version {current}, but this HAM only knows up to "
            f"{SCHEMA_VERSION}. Upgrade HAM to open it."
        )
    for version in range(current, SCHEMA_VERSION):
        script = MIGRATIONS[version]
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;"
            )
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            # Two processes opening a new database at the same time (for example two MCP
            # clients starting HAM) both see the old version; the one that loses the race
            # finds the step already applied by the other and simply moves on.
            if schema_version(conn) > version:
                continue
            raise
    return schema_version(conn)
