"""Shared fixtures.

Every test runs with ``HAM_HOME`` pointing into its own ``tmp_path`` and with the
current directory set to an empty temporary folder, so no test can touch the real
``~/.ham`` or pick up a stray ``.ham.toml``.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from ham import HAM


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "ham-home"
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.setenv("HAM_HOME", str(home))
    monkeypatch.delenv("HAM_SPACE", raising=False)
    monkeypatch.delenv("HAM_CLIENT", raising=False)
    monkeypatch.chdir(workdir)
    return home


@pytest.fixture
def ham(tmp_path: Path) -> Iterator[HAM]:
    store = HAM(tmp_path / "test.db")
    yield store
    store.close()
