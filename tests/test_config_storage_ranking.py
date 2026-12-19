from __future__ import annotations

import sqlite3
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from ham import HAM, ranking, storage
from ham.config import (
    DEFAULT_SPACE,
    default_db_path,
    find_config_space,
    ham_home,
    mcp_source_client,
    render_config,
    resolve_space,
)
from ham.errors import ConfigError, InvalidSpacePath
from ham.timeutil import normalize_iso, parse_iso, to_iso, utcnow

# -- default space resolution -----------------------------------------------------------


def write_config(directory: Path, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ".ham.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_resolution_falls_back_to_default(tmp_path: Path) -> None:
    assert resolve_space(cwd=tmp_path, env={}) == DEFAULT_SPACE


def test_explicit_argument_wins(tmp_path: Path) -> None:
    write_config(tmp_path, 'space = "from-file"')
    assert resolve_space("explicit", cwd=tmp_path, env={"HAM_SPACE": "from-env"}) == "explicit"


def test_env_beats_config_file(tmp_path: Path) -> None:
    write_config(tmp_path, 'space = "from-file"')
    assert resolve_space(cwd=tmp_path, env={"HAM_SPACE": "from-env"}) == "from-env"


def test_nearest_config_file_walking_up(tmp_path: Path) -> None:
    write_config(tmp_path / "work", 'space = "work"')
    write_config(tmp_path / "work" / "acme", 'space = "work/acme"')
    deep = tmp_path / "work" / "acme" / "src" / "pkg"
    deep.mkdir(parents=True)
    assert resolve_space(cwd=deep, env={}) == "work/acme"
    assert resolve_space(cwd=tmp_path / "work", env={}) == "work"
    found = find_config_space(deep)
    assert found is not None and found[1] == tmp_path / "work" / "acme" / ".ham.toml"


def test_config_without_space_key_is_skipped(tmp_path: Path) -> None:
    write_config(tmp_path, 'space = "outer"')
    write_config(tmp_path / "inner", "# no space here\n[other]\nkey = 1\n")
    assert resolve_space(cwd=tmp_path / "inner", env={}) == "outer"


def test_resolution_uses_the_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HAM_SPACE", "env/space")
    assert resolve_space() == "env/space"
    monkeypatch.delenv("HAM_SPACE")
    write_config(Path.cwd(), 'space = "cwd/space"')
    assert resolve_space() == "cwd/space"


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("space = ", ConfigError),
        ("space = 3", ConfigError),
        ('space = "Not Valid"', ConfigError),
    ],
)
def test_bad_config_files(tmp_path: Path, text: str, error: type[Exception]) -> None:
    write_config(tmp_path, text)
    with pytest.raises(error):
        resolve_space(cwd=tmp_path, env={})


def test_invalid_explicit_or_env_space(tmp_path: Path) -> None:
    with pytest.raises(InvalidSpacePath):
        resolve_space("Bad", cwd=tmp_path, env={})
    with pytest.raises(InvalidSpacePath):
        resolve_space(cwd=tmp_path, env={"HAM_SPACE": "/bad"})


def test_render_config_round_trips(tmp_path: Path) -> None:
    (tmp_path / ".ham.toml").write_text(render_config("a/b.c"), encoding="utf-8")
    assert resolve_space(cwd=tmp_path, env={}) == "a/b.c"
    with pytest.raises(InvalidSpacePath):
        render_config('evil"\nspace = "x')


def test_ham_home_and_db_path(tmp_path: Path) -> None:
    assert ham_home({"HAM_HOME": str(tmp_path)}) == tmp_path
    assert ham_home({}) == Path("~/.ham").expanduser()
    assert default_db_path({"HAM_HOME": str(tmp_path)}) == tmp_path / "ham.db"


def test_mcp_source_client() -> None:
    assert mcp_source_client({}) == "mcp"
    assert mcp_source_client({"HAM_CLIENT": "  "}) == "mcp"
    assert mcp_source_client({"HAM_CLIENT": "codex"}) == "codex"


# -- storage ------------------------------------------------------------------------


def test_new_database_is_migrated_and_uses_wal(tmp_path: Path) -> None:
    conn = storage.connect(tmp_path / "nested" / "dir" / "ham.db")
    assert storage.schema_version(conn) == storage.SCHEMA_VERSION
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    # Re-running the migration is a no-op.
    assert storage.migrate(conn) == storage.SCHEMA_VERSION
    conn.close()


def test_in_memory_database() -> None:
    with HAM(":memory:") as store:
        store.remember("s", "ephemeral")
        assert len(store.recall("s", "ephemeral")) == 1


def test_database_from_a_newer_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "future.db"
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {storage.SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(ConfigError, match="Upgrade HAM"):
        HAM(path)


def test_failed_migration_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    monkeypatch.setattr(storage, "MIGRATIONS", ("CREATE TABLE t (x); NOT VALID SQL;",))
    monkeypatch.setattr(storage, "SCHEMA_VERSION", 1)
    with pytest.raises(sqlite3.Error):
        storage.migrate(conn)
    assert storage.schema_version(conn) == 0
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 't'").fetchone() is None
    conn.close()


def test_migration_tolerates_a_concurrent_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two processes open a brand-new database at once: both read version 0, the other
    # one applies the schema first, and this one must not fail with "table exists".
    path = tmp_path / "ham.db"
    storage.connect(path).close()  # the process that won the race
    conn = sqlite3.connect(path, isolation_level=None)
    real_schema_version = storage.schema_version
    stale = [0]  # the version this process read before the other one migrated
    monkeypatch.setattr(
        storage, "schema_version", lambda c: stale.pop() if stale else real_schema_version(c)
    )
    assert storage.migrate(conn) == storage.SCHEMA_VERSION
    conn.close()


def test_connect_waits_while_another_connection_creates_the_schema(tmp_path: Path) -> None:
    # SQLite does not call the busy handler for PRAGMA journal_mode, so connect() must
    # retry it itself while another process holds the write lock on a new database.
    path = tmp_path / "ham.db"
    writer = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("CREATE TABLE other_process (x)")
    release = threading.Timer(0.3, lambda: writer.execute("COMMIT"))
    release.start()
    try:
        conn = storage.connect(path)
    finally:
        release.join()
        writer.close()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert storage.schema_version(conn) == storage.SCHEMA_VERSION
    conn.close()


def test_connect_gives_up_when_the_lock_is_held_too_long(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(storage, "BUSY_TIMEOUT_MS", 100)
    path = tmp_path / "ham.db"
    writer = sqlite3.connect(path, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("CREATE TABLE other_process (x)")
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            storage.connect(path)
    finally:
        writer.execute("ROLLBACK")
        writer.close()


def test_connect_does_not_retry_other_errors(tmp_path: Path) -> None:
    path = tmp_path / "ham.db"
    path.write_bytes(b"this is not a SQLite database" * 100)
    with pytest.raises(sqlite3.DatabaseError, match="not a database"):
        storage.connect(path)


# -- ranking and time -------------------------------------------------------------------


def test_ranking_formula() -> None:
    assert ranking.relevance(-2.0, -4.0) == pytest.approx(0.5)
    assert ranking.relevance(-1e-7, -1e-7) == pytest.approx(1.0)
    assert ranking.relevance(0.0, 0.0) == 1.0
    assert ranking.score(relevance=1.0, distance=0, freshness=1.0) == pytest.approx(1.05)
    assert ranking.score(relevance=1.0, distance=2, freshness=0.0) == pytest.approx(0.7)
    # Recency never outweighs one level of scope distance.
    assert ranking.RECENCY_WEIGHT < ranking.SCOPE_PENALTY


def test_freshness_halves_every_half_life() -> None:
    now = utcnow()
    half_life_ago = to_iso(now - timedelta(days=ranking.RECENCY_HALF_LIFE_DAYS))
    assert ranking.freshness(to_iso(now), now) == pytest.approx(1.0)
    assert ranking.freshness(half_life_ago, now) == pytest.approx(0.5, rel=1e-3)
    future = to_iso(now + timedelta(days=3))
    assert ranking.freshness(future, now) == 1.0


def test_timestamp_helpers() -> None:
    assert normalize_iso("2025-01-02T03:04:05Z") == "2025-01-02T03:04:05.000+00:00"
    assert normalize_iso("2025-01-02T03:04:05") == "2025-01-02T03:04:05.000+00:00"
    assert normalize_iso("2025-01-02T05:04:05+02:00") == "2025-01-02T03:04:05.000+00:00"
    assert parse_iso("2025-01-02T03:04:05.000+00:00").year == 2025
    with pytest.raises(TypeError):
        parse_iso(5)  # type: ignore[arg-type]
