from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from ham import HAM
from ham.errors import ImportFormatError
from ham.jsonl import EXPORT_FORMAT, EXPORT_VERSION


def export_text(ham: HAM, prefix: str | None = None) -> str:
    buffer = io.StringIO()
    ham.export_jsonl(buffer, space_prefix=prefix)
    return buffer.getvalue()


def records(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines()]


def populate(ham: HAM) -> None:
    ham.create_space("shared/style", "Python conventions")
    ham.remember("shared/style", "Type hints everywhere", kind="instruction", tags=["python"])
    ham.mount("work/acme", "shared/style")
    ham.remember("work", "Deploy with GitHub Actions", kind="fact", source_client="codex")
    old = ham.remember("work/acme", "Use MySQL", kind="decision", pinned=True)
    ham.supersede(old.id, "Use PostgreSQL", source_client="claude-code", source_session="s1")
    gone = ham.remember("work/acme", "Temporary note")
    ham.archive(gone.id)
    ham.remember("personal", "Keep answers short", kind="preference", source_agent="me")


def test_export_import_round_trip(ham: HAM, tmp_path: Path) -> None:
    populate(ham)
    text = export_text(ham)
    lines = records(text)
    assert lines[0]["type"] == "header"
    assert lines[0]["format"] == EXPORT_FORMAT
    assert lines[0]["version"] == EXPORT_VERSION

    with HAM(tmp_path / "copy.db") as copy:
        assert copy.import_jsonl(io.StringIO(text)) == 6
        assert copy.list_spaces() == ham.list_spaces()
        original = {m["id"]: m for m in lines if m["type"] == "memory"}
        for memory_id, data in original.items():
            assert copy.get(memory_id).to_dict() == {k: v for k, v in data.items() if k != "type"}
        # Behaviour survives the trip, not just the rows.
        assert [h.memory.content for h in copy.recall("work/acme", "postgresql mysql")] == [
            "Use PostgreSQL"
        ]
        assert copy.context("work/acme").to_markdown().count("Type hints everywhere") == 1
        # A second export is identical apart from the header timestamp.
        assert records(export_text(copy))[1:] == lines[1:]


def test_import_is_idempotent(ham: HAM, tmp_path: Path) -> None:
    populate(ham)
    text = export_text(ham)
    assert ham.import_jsonl(io.StringIO(text)) == 0
    with HAM(tmp_path / "copy.db") as copy:
        assert copy.import_jsonl(io.StringIO(text)) == 6
        assert copy.import_jsonl(io.StringIO(text)) == 0


def test_export_with_space_prefix(ham: HAM, tmp_path: Path) -> None:
    populate(ham)
    lines = records(export_text(ham, prefix="work/acme"))
    spaces = [r["path"] for r in lines if r["type"] == "space"]
    memories = [r["content"] for r in lines if r["type"] == "memory"]
    assert spaces == ["work/acme"]
    assert sorted(memories) == ["Temporary note", "Use MySQL", "Use PostgreSQL"]

    # The mount target is outside the prefix: import creates it (empty) to keep the mount.
    with HAM(tmp_path / "partial.db") as copy:
        copy.import_jsonl(io.StringIO("\n".join(json.dumps(r) for r in lines)))
        assert copy.get_space("work/acme").mounts == ("shared/style",)
        assert copy.get_space("work") is not None


def test_import_hand_written_memories(ham: HAM) -> None:
    text = "\n".join(
        [
            json.dumps({"space": "notes", "content": "minimal record"}),
            "",
            json.dumps(
                {
                    "type": "memory",
                    "space": "notes/deep",
                    "content": "with extras",
                    "kind": "fact",
                    "tags": ["A b"],
                    "created_at": "2025-01-02T03:04:05Z",
                }
            ),
        ]
    )
    assert ham.import_jsonl(io.StringIO(text)) == 2
    hits = {hit.memory.content: hit.memory for hit in ham.recall("notes/deep")}
    assert hits["minimal record"].source_client == "import"
    assert hits["with extras"].tags == ("a-b",)
    assert hits["with extras"].created_at == "2025-01-02T03:04:05.000+00:00"


def test_import_accepts_a_byte_order_mark(ham: HAM, tmp_path: Path) -> None:
    # Notepad and other Windows tools may start a UTF-8 file with a byte order mark.
    path = tmp_path / "notes.jsonl"
    path.write_text(json.dumps({"space": "s", "content": "saved on Windows"}), "utf-8-sig")
    with path.open(encoding="utf-8") as handle:
        assert ham.import_jsonl(handle) == 1


def test_import_keeps_existing_descriptions(ham: HAM) -> None:
    ham.create_space("work", "Mine")
    space_record = {"type": "space", "path": "work", "description": "Theirs", "mounts": []}
    ham.import_jsonl(io.StringIO(json.dumps(space_record)))
    assert ham.get_space("work").description == "Mine"
    other = {"type": "space", "path": "other", "description": "Described"}
    ham.import_jsonl(io.StringIO(json.dumps(other)))
    assert ham.get_space("other").description == "Described"


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("not json", "invalid JSON"),
        ("[1, 2]", "expected a JSON object"),
        ('{"type": "alien"}', "unknown record type"),
        ('{"type": "header", "format": "other", "version": 1}', "not a ham-jsonl export"),
        ('{"type": "header", "format": "ham-jsonl", "version": 99}', "not supported"),
        ('{"type": "space", "path": "Bad Path"}', "Line 1"),
        ('{"type": "space", "path": "ok", "mounts": "x"}', "must be a list"),
        ('{"space": "s"}', "content"),
        ('{"space": "s", "content": "x", "kind": "opinion"}', "Unknown kind"),
        ('{"space": "s", "content": "x", "status": "deleted"}', "unknown status"),
        ('{"space": "s", "content": "x", "pinned": "yes"}', "pinned"),
        ('{"space": "s", "content": "x", "created_at": "yesterday"}', "Line 1"),
        ('{"space": "s", "content": "x", "created_at": 5}', "timestamp"),
        ('{"space": "s", "content": "x", "id": 7}', "id must be a string"),
    ],
)
def test_import_rejects_invalid_lines(ham: HAM, line: str, message: str) -> None:
    with pytest.raises(ImportFormatError, match=message):
        ham.import_jsonl(io.StringIO(line))


def test_import_is_atomic(ham: HAM) -> None:
    good = json.dumps({"space": "s", "content": "good"})
    bad = json.dumps({"space": "s", "content": ""})
    with pytest.raises(ImportFormatError, match="Line 2"):
        ham.import_jsonl(io.StringIO(good + "\n" + bad))
    assert ham.recall("s") == []
    assert ham.list_spaces() == []


def test_import_rejects_mount_cycles(ham: HAM) -> None:
    lines = [
        {"type": "space", "path": "a", "mounts": ["b"]},
        {"type": "space", "path": "b", "mounts": ["a"]},
    ]
    with pytest.raises(ImportFormatError, match="cycle"):
        ham.import_jsonl(io.StringIO("\n".join(json.dumps(r) for r in lines)))
    assert ham.list_spaces() == []
