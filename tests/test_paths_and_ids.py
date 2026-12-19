from __future__ import annotations

import pytest

from ham import ids
from ham.errors import InvalidSpacePath
from ham.ids import CROCKFORD_ALPHABET, ID_LENGTH, is_valid_id, new_id
from ham.paths import (
    MAX_DEPTH,
    ancestors,
    is_valid_space_path,
    is_within,
    lineage,
    parent,
    slugify_segment,
    validate_space_path,
)


@pytest.mark.parametrize(
    "path",
    ["personal", "work/acme", "a/b/c", "x.y_z-1", "/".join("a" * 1 for _ in range(MAX_DEPTH))],
)
def test_valid_space_paths(path: str) -> None:
    assert validate_space_path(path) == path
    assert is_valid_space_path(path)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/a",
        "a/",
        "a//b",
        "Personal",
        "a b",
        "a/ü",
        "a/../b",
        ".",
        "/".join(["a"] * (MAX_DEPTH + 1)),
        None,
        42,
    ],
)
def test_invalid_space_paths(path: object) -> None:
    with pytest.raises(InvalidSpacePath):
        validate_space_path(path)
    assert not is_valid_space_path(path)


def test_invalid_space_path_is_a_value_error() -> None:
    with pytest.raises(ValueError):
        validate_space_path("Bad")


def test_hierarchy_helpers() -> None:
    assert parent("a/b/c") == "a/b"
    assert parent("a") is None
    assert ancestors("a/b/c") == ["a/b", "a"]
    assert ancestors("a") == []
    assert lineage("a/b/c") == ["a", "a/b", "a/b/c"]


def test_is_within_is_segment_aware() -> None:
    assert is_within("work", "work")
    assert is_within("work/acme", "work")
    assert not is_within("workshop", "work")
    assert not is_within("work", "work/acme")


@pytest.mark.parametrize(
    ("text", "expected"),
    [("My Project", "my-project"), ("api_v2", "api_v2"), ("  ¡Hola!  ", "hola"), ("..", "")],
)
def test_slugify_segment(text: str, expected: str) -> None:
    assert slugify_segment(text) == expected


def test_ids_are_26_crockford_characters() -> None:
    memory_id = new_id()
    assert len(memory_id) == ID_LENGTH
    assert set(memory_id) <= set(CROCKFORD_ALPHABET)
    assert is_valid_id(memory_id)


def test_ids_sort_by_creation_time() -> None:
    ids = [new_id() for _ in range(500)]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)


@pytest.fixture
def fresh_id_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let a test feed explicit timestamps without leaking them into other tests."""
    monkeypatch.setattr(ids, "_last_ms", -1)
    monkeypatch.setattr(ids, "_last_random", 0)


@pytest.mark.usefixtures("fresh_id_state")
def test_ids_from_later_timestamps_sort_later() -> None:
    early = new_id(now_ms=1_000)
    late = new_id(now_ms=2_000_000_000_000)
    assert early < late
    assert early.startswith(ids._encode(1_000, 10))


@pytest.mark.usefixtures("fresh_id_state")
def test_ids_stay_monotonic_if_the_clock_goes_back() -> None:
    first = new_id(now_ms=3_000_000_000_000)
    second = new_id(now_ms=1)
    assert second > first


@pytest.mark.usefixtures("fresh_id_state")
def test_ids_roll_over_to_the_next_millisecond_when_random_part_is_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = new_id(now_ms=5_000)
    monkeypatch.setattr(ids, "_last_random", ids._MAX_RANDOM)
    second = new_id(now_ms=5_000)
    assert second > first
    assert second.startswith(ids._encode(5_001, 10))


def test_is_valid_id_rejects_other_values() -> None:
    assert not is_valid_id("short")
    assert not is_valid_id("I" * ID_LENGTH)  # 'I' is not in the Crockford alphabet
    assert not is_valid_id(None)
