"""Exceptions raised by HAM.

Every error HAM raises on purpose is a subclass of :class:`HAMError`, so callers can
catch one type. Validation errors also subclass :class:`ValueError` and lookup errors
subclass :class:`LookupError`, so they behave like their standard-library cousins.
"""

from __future__ import annotations


class HAMError(Exception):
    """Base class for all HAM errors."""


class InvalidSpacePath(HAMError, ValueError):
    """A space path does not follow the path rules (see :mod:`ham.paths`)."""


class SpaceNotFound(HAMError, LookupError):
    """The requested space does not exist."""


class MemoryNotFound(HAMError, LookupError):
    """No memory has the requested id."""


class MountCycle(HAMError):
    """Mounting the target space would create a cycle."""


class InvalidMemory(HAMError, ValueError):
    """A memory field (content, kind, tags, provenance) is invalid."""


class ConfigError(HAMError):
    """A configuration file or database cannot be used as is."""


class ImportFormatError(HAMError, ValueError):
    """A JSONL import contains a record HAM cannot read."""
