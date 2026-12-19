from __future__ import annotations

import io
import json

import pytest

from ham import HAM
from ham.errors import InvalidMemory, InvalidSpacePath
from ham.queries import build_fts_query


def contents(hits) -> list[str]:
    return [hit.memory.content for hit in hits]


def import_memories(ham: HAM, *records: dict) -> None:
    ham.import_jsonl(io.StringIO("\n".join(json.dumps(r) for r in records)))


# -- inheritance -----------------------------------------------------------------


def test_closer_spaces_rank_higher_for_equal_matches(ham: HAM) -> None:
    ham.remember("a", "deploy with docker in root")
    ham.remember("a/b/c", "deploy with docker in leaf")
    ham.remember("a/b", "deploy with docker in middle")
    hits = ham.recall("a/b/c", "deploy docker")
    assert [hit.origin_space for hit in hits] == ["a/b/c", "a/b", "a"]
    assert [hit.origin for hit in hits] == ["self", "ancestor", "ancestor"]
    assert hits[0].score > hits[1].score > hits[2].score


def test_recall_does_not_see_children_or_siblings(ham: HAM) -> None:
    ham.remember("a/b", "secret sauce in b")
    ham.remember("a/c", "secret sauce in sibling")
    ham.remember("a/b/d", "secret sauce in child")
    assert contents(ham.recall("a/b", "secret sauce")) == ["secret sauce in b"]


def test_include_inherited_false_searches_only_the_space(ham: HAM) -> None:
    ham.remember("a", "shared rule about logging")
    ham.remember("a/b", "local rule about logging")
    hits = ham.recall("a/b", "logging", include_inherited=False)
    assert contents(hits) == ["local rule about logging"]


def test_a_much_better_match_in_an_ancestor_can_outrank_a_weak_local_match(ham: HAM) -> None:
    ham.remember("a/b", "unrelated words and the database mentioned once in passing here")
    ham.remember("a", "postgres database migrations: run alembic upgrade head")
    hits = ham.recall("a/b", "postgres database migrations alembic")
    assert hits[0].origin_space == "a"


def test_recall_in_a_space_that_does_not_exist_yet_uses_its_ancestors(ham: HAM) -> None:
    ham.remember("work", "We use GitHub Actions")
    hits = ham.recall("work/new-project", "github")
    assert contents(hits) == ["We use GitHub Actions"]
    assert hits[0].origin == "ancestor"
    assert ham.get_space("work/new-project") is None


# -- mounts ----------------------------------------------------------------------


def test_mounted_space_is_searched_and_ranked_like_a_grandparent(ham: HAM) -> None:
    ham.create_space("shared/style")
    ham.remember("shared/style", "type hints everywhere")
    ham.remember("work/proj", "type hints everywhere")
    ham.remember("work", "type hints everywhere")
    ham.mount("work/proj", "shared/style")
    hits = ham.recall("work/proj", "type hints")
    by_space = {hit.origin_space: hit for hit in hits}
    assert by_space["shared/style"].origin == "mount"
    assert hits[0].origin_space == "work/proj"
    # Mount distance (2) is further than the parent (1).
    assert by_space["work"].score > by_space["shared/style"].score


def test_mount_ranks_equal_to_a_distance_two_ancestor(ham: HAM) -> None:
    ham.create_space("shared")
    ham.remember("a", "identical text")
    ham.remember("shared", "identical text")
    ham.mount("a/b/c", "shared")
    hits = {hit.origin_space: hit.score for hit in ham.recall("a/b/c", "identical")}
    assert hits["a"] == pytest.approx(hits["shared"], abs=1e-3)


def test_mount_includes_only_the_mounted_space(ham: HAM) -> None:
    ham.remember("shared", "parent of mount: banana")
    ham.remember("shared/style", "the mount itself: banana")
    ham.remember("shared/style/deep", "child of mount: banana")
    ham.mount("proj", "shared/style")
    assert contents(ham.recall("proj", "banana")) == ["the mount itself: banana"]


def test_mounts_are_not_transitive(ham: HAM) -> None:
    ham.remember("c", "cherry from c")
    ham.remember("b", "cherry from b")
    ham.mount("b", "c")
    ham.mount("a", "b")
    assert contents(ham.recall("a", "cherry")) == ["cherry from b"]


def test_include_mounts_false(ham: HAM) -> None:
    ham.remember("shared", "mounted pear")
    ham.mount("proj", "shared")
    assert ham.recall("proj", "pear", include_mounts=False) == []
    assert contents(ham.recall("proj", "pear")) == ["mounted pear"]


# -- full-text ranking -------------------------------------------------------------


def test_more_relevant_memories_rank_first(ham: HAM) -> None:
    ham.remember("s", "The weather was nice and we talked about lunch.")
    ham.remember("s", "Database migrations run with alembic; never edit a migration file.")
    ham.remember("s", "Use the staging database for load tests.")
    hits = ham.recall("s", "alembic database migrations")
    assert hits[0].memory.content.startswith("Database migrations")
    assert "weather" not in " ".join(contents(hits))
    assert hits[0].score >= hits[-1].score


def test_search_uses_stemming_and_tags(ham: HAM) -> None:
    ham.remember("s", "We decided to deploy on Fridays only", tags=["release-process"])
    ham.remember("s", "Lunch is at noon")
    assert contents(ham.recall("s", "deploying friday")) == ["We decided to deploy on Fridays only"]
    assert contents(ham.recall("s", "release")) == ["We decided to deploy on Fridays only"]


def test_search_ignores_case_and_accents(ham: HAM) -> None:
    ham.remember("s", "Reunión semanal los LUNES")
    assert len(ham.recall("s", "reunion lunes")) == 1


@pytest.mark.parametrize(
    "query", ['"unbalanced', "NOT AND OR", "foo* -bar:baz", "col:value", "(", "^start"]
)
def test_queries_with_fts_syntax_are_safe(ham: HAM, query: str) -> None:
    ham.remember("s", "foo bar baz value start and or not")
    ham.recall("s", query)  # must not raise


def test_query_without_words_behaves_like_an_empty_query(ham: HAM) -> None:
    ham.remember("s", "something")
    assert contents(ham.recall("s", "?!*")) == ["something"]


def test_build_fts_query_quotes_and_deduplicates() -> None:
    assert build_fts_query("Foo foo bar") == '"foo" OR "bar"'
    assert build_fts_query("   ") is None
    assert build_fts_query("") is None


def test_no_match_returns_empty(ham: HAM) -> None:
    ham.remember("s", "apples")
    assert ham.recall("s", "oranges") == []


# -- empty query, filters, statuses ---------------------------------------------------


def test_empty_query_returns_most_recent_first(ham: HAM) -> None:
    ham.remember("a", "first")
    ham.remember("a/b", "second")
    ham.remember("a", "third")
    hits = ham.recall("a/b")
    assert contents(hits) == ["third", "second", "first"]
    assert all(0 < hit.score <= 1 for hit in hits)


def test_recency_breaks_ties_between_equal_matches(ham: HAM) -> None:
    import_memories(
        ham,
        {"space": "s", "content": "kiwi old", "created_at": "2020-01-01T00:00:00Z"},
        {"space": "s", "content": "kiwi new", "created_at": "2026-01-01T00:00:00Z"},
    )
    hits = ham.recall("s", "kiwi")
    assert contents(hits) == ["kiwi new", "kiwi old"]


def test_limit(ham: HAM) -> None:
    for number in range(5):
        ham.remember("s", f"note number {number}")
    assert len(ham.recall("s", "note", limit=2)) == 2
    assert len(ham.recall("s", limit=3)) == 3
    with pytest.raises(ValueError):
        ham.recall("s", "note", limit=0)


def test_kinds_filter(ham: HAM) -> None:
    ham.remember("s", "postgres decision", kind="decision")
    ham.remember("s", "postgres fact", kind="fact")
    ham.remember("s", "postgres rule", kind="instruction")
    hits = ham.recall("s", "postgres", kinds=["decision", "instruction"])
    assert sorted(hit.memory.kind for hit in hits) == ["decision", "instruction"]
    assert contents(ham.recall("s", "", kinds="fact")) == ["postgres fact"]
    with pytest.raises(InvalidMemory):
        ham.recall("s", "postgres", kinds=["opinion"])


def test_tags_filter_requires_all_tags(ham: HAM) -> None:
    ham.remember("s", "one", tags=["db", "python"])
    ham.remember("s", "two", tags=["db"])
    ham.remember("s", "three")
    assert contents(ham.recall("s", tags=["DB"])) == ["two", "one"]
    assert contents(ham.recall("s", tags=["db", "python"])) == ["one"]
    assert contents(ham.recall("s", "one two three", tags=["python"])) == ["one"]


def test_superseded_and_archived_memories_are_hidden(ham: HAM) -> None:
    old = ham.remember("s", "the api port is 8000")
    ham.supersede(old.id, "the api port is 9000")
    archived = ham.remember("s", "the api is written in flask")
    ham.archive(archived.id)
    assert contents(ham.recall("s", "api")) == ["the api port is 9000"]
    assert contents(ham.recall("s")) == ["the api port is 9000"]


def test_recall_validates_the_space(ham: HAM) -> None:
    with pytest.raises(InvalidSpacePath):
        ham.recall("Not Valid", "x")


def test_recall_hit_to_dict(ham: HAM) -> None:
    ham.remember("s", "serialisable")
    data = ham.recall("s", "serialisable")[0].to_dict()
    assert data["origin"] == "self"
    assert data["origin_space"] == "s"
    assert data["memory"]["content"] == "serialisable"
    json.dumps(data)
