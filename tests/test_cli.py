from __future__ import annotations

import io
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from ham import HAM, __version__
from ham.cli import main, suggest_space


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"ham {__version__}"


def test_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2


def test_remember_recall_context_flow(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys, "remember", "Use pytest for tests", "--kind", "instruction", "--tag", "Py", "--pin"
    )
    assert code == 0
    assert "in default (instruction)" in out
    code, out, _ = run(capsys, "remember", "We deploy on Fridays", "--space", "work")
    assert code == 0

    code, out, _ = run(capsys, "recall", "pytest")
    assert code == 0
    assert "Use pytest for tests" in out

    code, out, _ = run(capsys, "recall", "--json", "--limit", "5")
    hits = json.loads(out)
    assert [hit["memory"]["content"] for hit in hits] == ["Use pytest for tests"]
    assert hits[0]["memory"]["source_client"] == "cli"
    assert hits[0]["memory"]["tags"] == ["py"]

    code, out, _ = run(capsys, "context", "--space", "work/acme")
    assert "We deploy on Fridays" in out
    code, out, _ = run(capsys, "context")
    assert "## Pinned" in out


def test_init_writes_config_and_space(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "init", "--space", "work/acme")
    assert code == 0
    assert (Path.cwd() / ".ham.toml").read_text(encoding="utf-8").endswith('space = "work/acme"\n')
    code, _, err = run(capsys, "init", "--space", "other")
    assert code == 1
    assert "already exists" in err
    code, _, _ = run(capsys, "init", "--space", "other", "--force")
    assert code == 0

    # Commands now default to the configured space.
    run(capsys, "remember", "configured space works")
    code, out, _ = run(capsys, "spaces")
    assert "`other`" in out and "`work/acme`" in out
    code, out, _ = run(capsys, "recall", "configured")
    assert "for `other`" in out


def test_init_derives_the_space_from_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = tmp_path / "Work Stuff"
    project = work / "Acme API"
    project.mkdir(parents=True)
    monkeypatch.chdir(work)
    run(capsys, "init")
    assert 'space = "work-stuff"' in (work / ".ham.toml").read_text(encoding="utf-8")
    monkeypatch.chdir(project)
    run(capsys, "init")
    assert 'space = "work-stuff/acme-api"' in (project / ".ham.toml").read_text(encoding="utf-8")


def test_suggest_space_fallbacks(tmp_path: Path) -> None:
    odd = tmp_path / "!!!"
    odd.mkdir()
    assert suggest_space(odd) == "default"
    (tmp_path / ".ham.toml").write_text('space = "parent"\n', encoding="utf-8")
    assert suggest_space(odd) == "parent"
    assert suggest_space(Path("/")) == "default"


def test_spaces_mount_unmount(capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "remember", "shared rule", "--space", "shared/style")
    code, out, _ = run(capsys, "mount", "work/acme", "shared/style")
    assert code == 0 and "Mounted" in out
    code, out, _ = run(capsys, "spaces", "work")
    assert "(mounts: `shared/style`)" in out
    code, out, _ = run(capsys, "recall", "rule", "--space", "work/acme")
    assert "shared rule" in out and "(mount)" in out
    code, out, _ = run(capsys, "unmount", "work/acme", "shared/style")
    assert code == 0 and "Unmounted" in out
    code, _, err = run(capsys, "mount", "work", "work/acme")
    assert code == 1 and "cycle" in err


def test_supersede_and_forget(capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "remember", "Port is 8000")
    memory_id = json.loads(run(capsys, "recall", "--json")[1])[0]["memory"]["id"]
    code, out, _ = run(capsys, "supersede", memory_id, "Port is 9000")
    assert code == 0 and memory_id in out
    new_id = json.loads(run(capsys, "recall", "--json")[1])[0]["memory"]["id"]
    code, out, _ = run(capsys, "forget", new_id)
    assert "archived" in out
    code, out, _ = run(capsys, "forget", new_id, "--hard")
    assert "Deleted" in out
    code, _, err = run(capsys, "forget", new_id)
    assert code == 1 and "No memory" in err


def test_export_and_import(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    run(capsys, "remember", "exported fact", "--space", "work/acme", "--kind", "fact")
    run(capsys, "remember", "personal fact", "--space", "personal")
    code, out, err = run(capsys, "export", "--space-prefix", "work")
    assert code == 0
    assert "Exported 1 memory" in err
    export_file = tmp_path / "export.jsonl"
    export_file.write_text(out, encoding="utf-8")

    code, out, _ = run(capsys, "import", str(export_file))
    assert code == 0 and "Imported 0 memories" in out

    with HAM(tmp_path / "other.db") as other, export_file.open(encoding="utf-8") as handle:
        assert other.import_jsonl(handle) == 1


def test_import_from_stdin(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    line = json.dumps({"space": "s", "content": "from stdin"}) + "\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(line))
    code, out, _ = run(capsys, "import", "-")
    assert code == 0 and "Imported 1 memory" in out


def test_errors_are_reported_without_tracebacks(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys, "remember", "x", "--space", "Bad Space")
    assert code == 1 and err.startswith("ham: error:")
    code, _, err = run(capsys, "import", "does-not-exist.jsonl")
    assert code == 1 and "ham: error:" in err


def test_database_errors_are_reported_without_tracebacks(
    isolated_environment: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    isolated_environment.mkdir(parents=True)
    (isolated_environment / "ham.db").write_bytes(b"not a database" * 100)
    code, _, err = run(capsys, "spaces")
    assert code == 1 and err.startswith("ham: error:")


def test_recall_accepts_an_unquoted_multi_word_query(capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "remember", "We deploy on Fridays", "--space", "work")
    code, out, _ = run(capsys, "recall", "deploy", "fridays", "--space", "work")
    assert code == 0
    assert 'matching "deploy fridays"' in out and "We deploy on Fridays" in out


def test_output_is_utf8_even_when_stdout_is_not(monkeypatch: pytest.MonkeyPatch) -> None:
    # Windows uses the ANSI code page (for example cp1252) for redirected stdout, which
    # cannot encode the arrow in briefings or arbitrary memory content.
    assert main(["remember", "Café → 日本", "--space", "s"]) == 0
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    assert main(["context", "--space", "s"]) == 0
    assert main(["export"]) == 0
    sys.stdout.flush()
    text = raw.getvalue().decode("utf-8")
    assert "`s` (self)" in text and "→" in text
    assert '"content": "Café → 日本"' in text


def test_import_from_stdin_is_read_as_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    line = json.dumps({"space": "s", "content": "Café → 日本"}, ensure_ascii=False) + "\n"
    stdin = io.TextIOWrapper(io.BytesIO(line.encode("utf-8")), encoding="cp1252")
    monkeypatch.setattr(sys, "stdin", stdin)
    assert main(["import", "-"]) == 0
    with HAM() as store:
        assert [hit.memory.content for hit in store.recall("s")] == ["Café → 日本"]


def test_serve_command(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr("ham.server.serve", lambda space=None: calls.append(space))
    assert main(["serve", "--space", "x/y"]) == 0
    assert calls == ["x/y"]


def test_python_dash_m_ham(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["ham", "spaces"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("ham", run_name="__main__")
    assert exit_info.value.code == 0
    assert "No spaces yet." in capsys.readouterr().out


def test_console_entry_point_in_a_subprocess(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "ham", "--version"],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
    )
    assert result.stdout.strip() == f"ham {__version__}"
