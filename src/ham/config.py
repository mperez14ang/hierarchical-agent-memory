"""Where HAM keeps its data and which space a command uses by default.

Environment variables:

* ``HAM_HOME``: directory that holds ``ham.db`` (default ``~/.ham``).
* ``HAM_SPACE``: default space when none is given explicitly.
* ``HAM_CLIENT``: provenance label the MCP server records as ``source_client``.

Default space resolution, first match wins:

1. an explicit argument (``--space``, or ``space`` in a tool call);
2. the ``HAM_SPACE`` environment variable;
3. the nearest ``.ham.toml`` with a ``space`` key, searching from the current working
   directory upwards;
4. :data:`DEFAULT_SPACE` (``"default"``).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from ham.errors import ConfigError
from ham.paths import validate_space_path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on Python 3.10
    import tomli as tomllib

CONFIG_FILENAME = ".ham.toml"
DB_FILENAME = "ham.db"
DEFAULT_SPACE = "default"
DEFAULT_HOME = "~/.ham"

ENV_HOME = "HAM_HOME"
ENV_SPACE = "HAM_SPACE"
ENV_CLIENT = "HAM_CLIENT"


def ham_home(env: Mapping[str, str] | None = None) -> Path:
    """Return the HAM data directory (``$HAM_HOME`` or ``~/.ham``)."""
    env = os.environ if env is None else env
    return Path(env.get(ENV_HOME) or DEFAULT_HOME).expanduser()


def default_db_path(env: Mapping[str, str] | None = None) -> Path:
    """Return the default database file, ``$HAM_HOME/ham.db``."""
    return ham_home(env) / DB_FILENAME


def read_config_space(config_path: Path) -> str | None:
    """Return the ``space`` key of a ``.ham.toml`` file, or None if it has none."""
    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Cannot read {config_path}: {exc}") from exc
    space = data.get("space")
    if space is None:
        return None
    if not isinstance(space, str):
        raise ConfigError(f"{config_path}: 'space' must be a string.")
    return space


def find_config_space(start: Path) -> tuple[str, Path] | None:
    """Find the nearest ``.ham.toml`` with a ``space`` key at or above ``start``."""
    start = start.resolve()
    for directory in (start, *start.parents):
        candidate = directory / CONFIG_FILENAME
        if candidate.is_file():
            space = read_config_space(candidate)
            if space is not None:
                return space, candidate
    return None


def resolve_space(
    explicit: str | None = None,
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve the space to use, following the order described in this module."""
    env = os.environ if env is None else env
    if explicit:
        return validate_space_path(explicit)
    if env.get(ENV_SPACE):
        return validate_space_path(env[ENV_SPACE])
    found = find_config_space(Path.cwd() if cwd is None else cwd)
    if found is not None:
        space, config_path = found
        try:
            return validate_space_path(space)
        except ValueError as exc:
            raise ConfigError(f"{config_path}: {exc}") from exc
    return DEFAULT_SPACE


def mcp_source_client(env: Mapping[str, str] | None = None) -> str:
    """Return the ``source_client`` label for the MCP server (``$HAM_CLIENT`` or ``mcp``)."""
    env = os.environ if env is None else env
    return env.get(ENV_CLIENT, "").strip() or "mcp"


def render_config(space: str) -> str:
    """Return the text of a ``.ham.toml`` file pointing at ``space``."""
    validate_space_path(space)
    return (
        "# Hierarchical Agent Memory: the default space for this directory and below.\n"
        f'space = "{space}"\n'
    )
