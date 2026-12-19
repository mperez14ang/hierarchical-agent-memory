from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from ham import HAM
from ham.errors import HAMError, InvalidMemory, MemoryNotFound
from ham.ids import is_valid_id
from ham.models import Memory
from ham.timeutil import parse_iso
from ham.validation import MAX_CONTENT_LENGTH, MAX_TAG_LENGTH, MAX_TAGS, normalize_tags


def test_remember_returns_the_stored_memory_with_provenance(ham: HAM) -> None:
    memory = ham.remember(
        "work/acme",
        "  Deploys go through GitHub Actions.  ",
        kind="fact",
        tags=["CI", "ci", " Release Process "],
        pinned=True,
        source_client="codex",
        source_agent="reviewer",
        source_session="session-1",
    )
    assert is_valid_id(memory.id)
    assert memory.space == "work/acme"
    assert memory.content == "Deploys go through GitHub Actions."
    assert memory.kind == "fact"
    assert memory.tags == ("ci", "release-process")
    assert memory.pinned is True
    assert memory.status == "active"
    assert memory.is_active
    assert memory.supersedes is None
    assert (memory.source_client, memory.source_agent, memory.source_session) == (
        "codex",
        "reviewer",
        "session-1",
    )
    assert parse_iso(memory.created_at).tzinfo is not None
    assert memory.updated_at == memory.created_at
    assert ham.get(memory.id) == memory


def test_remember_defaults(ham: HAM) -> None:
    memory = ham.remember("s", "plain note")
    assert memory.kind == "note"
    assert memory.tags == ()
    assert memory.pinned is False
    assert memory.source_client == "api"
    assert memory.source_agent is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"content": ""},
        {"content": "   "},
        {"content": "x" * (MAX_CONTENT_LENGTH + 1)},
        {"content": 42},
        {"kind": "opinion"},
        {"tags": ["x" * (MAX_TAG_LENGTH + 1)]},
        {"tags": [f"t{i}" for i in range(MAX_TAGS + 1)]},
        {"tags": [1]},
        {"source_client": ""},
        {"source_client": 3},
        {"source_agent": "x" * 500},
    ],
)
def test_remember_validates_fields(ham: HAM, kwargs: dict) -> None:
    arguments = {"space": "s", "content": "valid"} | kwargs
    with pytest.raises(InvalidMemory):
        ham.remember(**arguments)
    assert ham.recall("s") == []


def test_content_at_the_limit_is_accepted(ham: HAM) -> None:
    assert len(ham.remember("s", "x" * MAX_CONTENT_LENGTH).content) == MAX_CONTENT_LENGTH


def test_normalize_tags() -> None:
    assert normalize_tags("Single Tag") == ("single-tag",)
    assert normalize_tags(["a", "", "  ", "A", "b"]) == ("a", "b")


def test_get_unknown_id_returns_none(ham: HAM) -> None:
    assert ham.get("01ARZ3NDEKTSV4RRFFQ69G5FAV") is None


def test_supersede_replaces_and_keeps_history(ham: HAM) -> None:
    old = ham.remember("work", "Port is 8000", kind="fact", tags=["api"], pinned=True)
    new = ham.supersede(old.id, "Port is 9000", source_client="claude-code")
    assert new.supersedes == old.id
    assert new.space == "work"
    assert (new.kind, new.tags, new.pinned) == ("fact", ("api",), True)
    assert new.source_client == "claude-code"
    stored_old = ham.get(old.id)
    assert stored_old.status == "superseded"
    assert stored_old.updated_at >= old.updated_at
    assert stored_old.content == "Port is 8000"


def test_supersede_can_override_kind_tags_and_pin(ham: HAM) -> None:
    old = ham.remember("work", "maybe use redis", kind="note", tags=["cache"], pinned=True)
    new = ham.supersede(old.id, "Use Redis for caching", kind="decision", tags=[], pinned=False)
    assert (new.kind, new.tags, new.pinned) == ("decision", (), False)


def test_supersede_unknown_memory(ham: HAM) -> None:
    with pytest.raises(MemoryNotFound):
        ham.supersede("nope", "text")


def test_superseding_twice_points_to_the_newer_memory(ham: HAM) -> None:
    old = ham.remember("s", "v1")
    newer = ham.supersede(old.id, "v2")
    with pytest.raises(HAMError, match=newer.id):
        ham.supersede(old.id, "v3")
    # The failed supersede did not store v3.
    assert [hit.memory.content for hit in ham.recall("s")] == ["v2"]


def test_remember_with_supersedes(ham: HAM) -> None:
    old = ham.remember("a", "old fact")
    new = ham.remember("a/b", "corrected fact", kind="fact", supersedes=old.id)
    assert new.supersedes == old.id
    assert ham.get(old.id).status == "superseded"
    with pytest.raises(MemoryNotFound):
        ham.remember("a", "x", supersedes="missing")


def test_archive_hides_but_keeps_the_memory(ham: HAM) -> None:
    memory = ham.remember("s", "temporary workaround")
    archived = ham.archive(memory.id)
    assert archived.status == "archived"
    assert ham.get(memory.id).status == "archived"
    assert ham.recall("s", "workaround") == []
    # Archiving again (or archiving a superseded memory) changes nothing.
    assert ham.archive(memory.id) == archived
    old = ham.remember("s", "v1")
    ham.supersede(old.id, "v2")
    assert ham.archive(old.id).status == "superseded"


def test_archive_unknown_memory(ham: HAM) -> None:
    with pytest.raises(MemoryNotFound):
        ham.archive("missing")


def test_delete_removes_the_memory_and_its_index_entry(ham: HAM) -> None:
    memory = ham.remember("s", "secret token abc123")
    ham.delete(memory.id)
    assert ham.get(memory.id) is None
    assert ham.recall("s", "secret token") == []
    with pytest.raises(MemoryNotFound):
        ham.delete(memory.id)


def test_memory_dict_round_trip(ham: HAM) -> None:
    memory = ham.remember("s", "round trip", tags=["x"])
    assert Memory.from_dict(memory.to_dict()) == memory


def test_ham_is_a_context_manager(tmp_path) -> None:
    with HAM(tmp_path / "ctx.db") as store:
        store.remember("s", "inside")
        assert "ctx.db" in repr(store)
    with HAM(tmp_path / "ctx.db") as reopened:
        assert [hit.memory.content for hit in reopened.recall("s")] == ["inside"]


def test_default_database_lives_in_ham_home(isolated_environment) -> None:
    with HAM() as store:
        store.remember("s", "in the default db")
    assert (isolated_environment / "ham.db").is_file()


def test_one_ham_can_be_shared_between_threads(ham: HAM) -> None:
    # The MCP server runs tool calls in worker threads against one HAM object.
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda n: ham.remember("s", f"thread note {n}"), range(50)))
    assert len(ham.recall("s", limit=100)) == 50


def test_two_processes_can_share_one_database_file(tmp_path) -> None:
    # Simulates the CLI writing while an MCP server has the same file open.
    path = tmp_path / "shared.db"
    with HAM(path) as server_side, HAM(path) as cli_side:
        cli_side.remember("s", "written by the cli")
        assert [h.memory.content for h in server_side.recall("s", "cli")] == ["written by the cli"]
