from __future__ import annotations

import pytest

from ham import HAM
from ham.errors import HAMError, InvalidSpacePath, MountCycle, SpaceNotFound


def paths(ham: HAM, prefix: str | None = None) -> list[str]:
    return [space.path for space in ham.list_spaces(prefix)]


def test_create_space_creates_missing_ancestors(ham: HAM) -> None:
    space = ham.create_space("work/acme/api", "Acme public API")
    assert space.path == "work/acme/api"
    assert space.description == "Acme public API"
    assert space.created_at
    assert paths(ham) == ["work", "work/acme", "work/acme/api"]
    assert ham.get_space("work").description is None


def test_create_space_is_idempotent_and_updates_description(ham: HAM) -> None:
    ham.create_space("work", "Work")
    again = ham.create_space("work")
    assert again.description == "Work"
    updated = ham.create_space("work", "  Everything about work  ")
    assert updated.description == "Everything about work"
    assert paths(ham) == ["work"]


def test_create_space_rejects_invalid_paths(ham: HAM) -> None:
    with pytest.raises(InvalidSpacePath):
        ham.create_space("Work/Acme")
    assert paths(ham) == []


def test_get_space_returns_none_when_missing(ham: HAM) -> None:
    assert ham.get_space("nope") is None


def test_remember_creates_the_space_and_its_ancestors(ham: HAM) -> None:
    ham.remember("a/b/c", "hello")
    assert paths(ham) == ["a", "a/b", "a/b/c"]


def test_list_spaces_prefix_is_segment_aware(ham: HAM) -> None:
    for path in ("work/acme", "work/beta", "workshop", "personal"):
        ham.create_space(path)
    assert paths(ham, "work") == ["work", "work/acme", "work/beta"]
    assert paths(ham, "work/acme") == ["work/acme"]
    assert paths(ham, "missing") == []


def test_mount_adds_a_read_only_mount(ham: HAM) -> None:
    ham.create_space("shared/python-style")
    space = ham.mount("work/project-x", "shared/python-style")
    assert space.path == "work/project-x"
    assert space.mounts == ("shared/python-style",)
    # Mounting twice is harmless.
    assert ham.mount("work/project-x", "shared/python-style").mounts == ("shared/python-style",)
    listed = {s.path: s for s in ham.list_spaces()}
    assert listed["work/project-x"].mounts == ("shared/python-style",)
    assert listed["work"].mounts == ()


def test_mount_requires_an_existing_target(ham: HAM) -> None:
    with pytest.raises(SpaceNotFound):
        ham.mount("work", "shared/missing")


def test_mount_rejects_self(ham: HAM) -> None:
    ham.create_space("a")
    with pytest.raises(MountCycle):
        ham.mount("a", "a")


def test_mount_rejects_descendant(ham: HAM) -> None:
    ham.create_space("a/b")
    with pytest.raises(MountCycle):
        ham.mount("a", "a/b")


def test_mount_rejects_ancestor_as_redundant(ham: HAM) -> None:
    ham.create_space("a/b")
    with pytest.raises(HAMError, match="already inherited"):
        ham.mount("a/b", "a")


def test_mount_rejects_direct_and_indirect_cycles(ham: HAM) -> None:
    for path in ("a", "b", "c"):
        ham.create_space(path)
    ham.mount("a", "b")
    with pytest.raises(MountCycle):
        ham.mount("b", "a")
    ham.mount("b", "c")
    with pytest.raises(MountCycle):
        ham.mount("c", "a")
    # The failed mounts left nothing behind.
    assert ham.get_space("c").mounts == ()
    assert ham.get_space("b").mounts == ("c",)


def test_mount_cycle_through_a_parent_is_rejected(ham: HAM) -> None:
    # x mounts a/b; a/b inherits from a; so a mounting x would let a see itself.
    ham.create_space("a/b")
    ham.create_space("x")
    ham.mount("x", "a/b")
    with pytest.raises(MountCycle):
        ham.mount("a", "x")


def test_diamond_shaped_mounts_are_allowed(ham: HAM) -> None:
    for path in ("x", "y", "z", "w", "q"):
        ham.create_space(path)
    ham.mount("x", "y")
    ham.mount("x", "z")
    ham.mount("y", "w")
    ham.mount("z", "w")
    assert ham.mount("q", "x").mounts == ("x",)


def test_failed_mount_does_not_create_the_mounting_space(ham: HAM) -> None:
    ham.create_space("new/child")
    with pytest.raises(MountCycle):
        ham.mount("new", "new/child")
    ham.create_space("t")
    with pytest.raises(SpaceNotFound):
        ham.mount("fresh", "missing")
    assert ham.get_space("fresh") is None


def test_unmount(ham: HAM) -> None:
    ham.create_space("shared")
    ham.mount("work", "shared")
    assert ham.unmount("work", "shared").mounts == ()
    # Unmounting again is harmless.
    assert ham.unmount("work", "shared").mounts == ()
    with pytest.raises(SpaceNotFound):
        ham.unmount("missing", "shared")
