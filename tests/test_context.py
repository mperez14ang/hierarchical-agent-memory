from __future__ import annotations

import pytest

from ham import HAM


def test_empty_briefing(ham: HAM) -> None:
    briefing = ham.context("work/acme")
    assert briefing.is_empty
    assert [entry.space for entry in briefing.scope] == ["work/acme", "work"]
    markdown = briefing.to_markdown()
    assert markdown.startswith("# HAM context: `work/acme`")
    assert "No memories in this scope yet" in markdown


def test_briefing_sections(ham: HAM) -> None:
    ham.create_space("shared/style")
    ham.mount("work/acme", "shared/style")
    ham.remember("personal", "unrelated personal preference", kind="preference")
    ham.remember("work", "Always run the tests", kind="instruction", pinned=True)
    ham.remember("work", "Prefer small pull requests", kind="preference")
    ham.remember("work/acme", "Use PostgreSQL", kind="decision")
    ham.remember("shared/style", "Type hints everywhere", kind="instruction")
    ham.remember("work/acme", "Prod runs in eu-west-1", kind="fact")
    ham.remember("work/acme", "Flaky test tracked in issue 42")

    briefing = ham.context("work/acme")

    def texts(memories) -> list[str]:
        return [memory.content for memory in memories]

    assert texts(briefing.pinned) == ["Always run the tests"]
    assert texts(briefing.instructions) == ["Type hints everywhere"]
    assert texts(briefing.preferences) == ["Prefer small pull requests"]
    assert texts(briefing.decisions) == ["Use PostgreSQL"]
    assert texts(briefing.recent) == ["Flaky test tracked in issue 42", "Prod runs in eu-west-1"]
    assert "unrelated personal preference" not in texts(briefing.memories)
    assert [(e.space, e.origin, e.distance) for e in briefing.scope] == [
        ("work/acme", "self", 0),
        ("work", "ancestor", 1),
        ("shared/style", "mount", 2),
    ]

    markdown = briefing.to_markdown()
    for heading in ("## Pinned", "## Instructions", "## Preferences", "## Decisions"):
        assert heading in markdown
    assert "## Recent facts and notes" in markdown
    assert markdown.index("## Pinned") < markdown.index("## Recent facts and notes")
    for memory in briefing.memories:
        assert memory.id in markdown
    assert "`shared/style` (mount)" in markdown


def test_guidance_is_ordered_closest_space_first(ham: HAM) -> None:
    ham.remember("a/b", "rule in b, older", kind="instruction")
    ham.remember("a", "rule in a", kind="instruction")
    ham.remember("a/b", "rule in b, newer", kind="instruction")
    briefing = ham.context("a/b")
    assert [m.content for m in briefing.instructions] == [
        "rule in b, newer",
        "rule in b, older",
        "rule in a",
    ]


def test_pinned_memories_always_appear_beyond_the_limit(ham: HAM) -> None:
    for number in range(5):
        ham.remember("s", f"pinned {number}", pinned=True)
    for number in range(5):
        ham.remember("s", f"decision {number}", kind="decision")
    briefing = ham.context("s", limit=2)
    assert len(briefing.pinned) == 5
    assert len(briefing.decisions) == 2
    assert len(ham.context("s", limit=0).memories) == 5


def test_a_quarter_of_the_limit_is_kept_for_recent_facts_and_notes(ham: HAM) -> None:
    for number in range(30):
        ham.remember("s", f"decision {number}", kind="decision")
    for number in range(10):
        ham.remember("s", f"fact {number}", kind="fact")
    briefing = ham.context("s", limit=20)
    assert len(briefing.decisions) == 15
    assert len(briefing.recent) == 5
    assert briefing.recent[0].content == "fact 9"


def test_unused_slots_go_to_the_other_group(ham: HAM) -> None:
    for number in range(30):
        ham.remember("s", f"fact {number}", kind="fact")
    ham.remember("s", "the only decision", kind="decision")
    briefing = ham.context("s", limit=10)
    assert len(briefing.decisions) == 1
    assert len(briefing.recent) == 9


def test_briefing_hides_superseded_and_archived(ham: HAM) -> None:
    old = ham.remember("s", "Use MySQL", kind="decision")
    ham.supersede(old.id, "Use PostgreSQL")
    gone = ham.remember("s", "Old rule", kind="instruction", pinned=True)
    ham.archive(gone.id)
    briefing = ham.context("s")
    assert [m.content for m in briefing.memories] == ["Use PostgreSQL"]


def test_multiline_content_is_indented_in_markdown(ham: HAM) -> None:
    ham.remember("s", "line one\nline two", kind="instruction")
    assert "- line one\n  line two" in ham.context("s").to_markdown()


def test_negative_limit_is_rejected(ham: HAM) -> None:
    with pytest.raises(ValueError):
        ham.context("s", limit=-1)


def test_briefing_to_dict(ham: HAM) -> None:
    ham.remember("s", "a fact", kind="fact")
    data = ham.context("s").to_dict()
    assert data["space"] == "s"
    assert data["recent"][0]["content"] == "a fact"
    assert data["scope"] == [{"space": "s", "origin": "self", "distance": 0}]
