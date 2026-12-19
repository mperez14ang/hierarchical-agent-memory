"""Hierarchical Agent Memory (HAM).

A persistent, hierarchical, portable memory layer for AI agents.
Agents are ephemeral. Context persists.

Quick start::

    from ham import HAM

    ham = HAM()
    ham.remember("work/acme", "Deploys go through GitHub Actions.", kind="fact")
    print(ham.context("work/acme/api").to_markdown())
"""

from ham._version import __version__
from ham.core import HAM
from ham.errors import (
    HAMError,
    InvalidSpacePath,
    MemoryNotFound,
    MountCycle,
    SpaceNotFound,
)
from ham.models import Briefing, Memory, RecallHit, Space

__all__ = [
    "HAM",
    "Briefing",
    "HAMError",
    "InvalidSpacePath",
    "Memory",
    "MemoryNotFound",
    "MountCycle",
    "RecallHit",
    "Space",
    "SpaceNotFound",
    "__version__",
]
