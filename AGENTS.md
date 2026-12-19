# AGENTS.md

This file has two parts:

- [Part A](#part-a-working-on-this-repository) is for coding agents (and humans) changing
  this repository.
- [Part B](#part-b-snippet-for-your-own-projects) is a snippet you can paste into your own
  project's `AGENTS.md` or `CLAUDE.md` so your agents use HAM.

## Part A: Working on this repository

HAM is a local-first memory layer for AI agents, exposed over MCP, a CLI and a Python API.
It is not a coding agent. Read [README.md](README.md) and
[docs/concepts.md](docs/concepts.md) before making changes; the v0.1 build spec is in
[docs/SPEC-v0.1.md](docs/SPEC-v0.1.md).

### Layout

| Path | Contents |
| --- | --- |
| `src/ham/` | The package (import name `ham`). `core.py` has the `HAM` class (Python API), `models.py` the dataclasses, `errors.py` the `HAMError` hierarchy, `paths.py` space-path rules, `validation.py` memory-field checks, `config.py` `HAM_HOME` and default-space resolution, `ranking.py` the recall scoring formula, `storage.py` the SQLite connection and schema migrations, `queries.py` the SQL, `jsonl.py` the export format, `render.py` the text and Markdown output, `server.py` the MCP server and `cli.py` the CLI. |
| `tests/` | pytest suite. |
| `examples/` | An example `.ham.toml`. |
| `docs/` | Concepts, client setup and the build spec. |
| `pyproject.toml` | Package metadata, dependencies, ruff and pytest configuration. Build backend: hatchling. |

### Setup and checks

Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Run all of these before you consider a change done. CI runs the same commands on Python
3.10 to 3.13:

```bash
ruff check .
ruff format --check .            # `ruff format .` to fix
pytest --cov=ham --cov-fail-under=85
```

### Conventions

- **Type hints everywhere.** Public functions, methods and dataclass fields are annotated.
- **Line length 100**, enforced by ruff.
- **No new runtime dependencies without discussion.** The runtime depends on the official
  `mcp` SDK and the standard library, plus `tomli` on Python 3.10 only (where `tomllib`
  is not available). Open an issue before adding anything. Development-only tools go in the `dev`
  extra.
- **Two MCP SDK lines.** MCP Python SDK 2.x needs Python 3.11 or newer, so Python 3.10
  installs SDK 1.x. `server.py` and the tests support both; keep it that way until
  Python 3.10 support is dropped.
- **No network access at runtime.** HAM must work offline.
- **Tests for every change.** Bug fixes come with a test that fails without the fix. New
  behaviour comes with tests for the normal case and the edge cases. Coverage of
  `src/ham` must stay at or above 85%.
- **Never touch the user's real data in tests.** Use pytest's `tmp_path` for database
  files and set `HAM_HOME` to a temporary directory; never read or write `~/.ham`.
- **Schema changes need a migration.** Bump the version stored in `PRAGMA user_version`
  and add a migration step so existing databases keep working.
- **MCP tool descriptions are written for agents.** Each description says what the tool
  does and *when* to call it (for example: call `ham_context` at the start of a task;
  remember durable decisions, preferences, instructions and facts, not chit-chat). Treat
  description changes as user-facing changes.
- **Public surface changes update the docs.** If you rename or change a CLI command, MCP
  tool, environment variable or Python API signature, update `README.md`,
  `docs/concepts.md`, `docs/clients.md` and `CHANGELOG.md` in the same pull request.
- **Errors** are subclasses of `ham.errors.HAMError`. Raise the most specific one
  (for example `InvalidSpacePath`, `SpaceNotFound`, `MemoryNotFound`, `MountCycle`) or
  add a new subclass.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `ci:`, `chore:`).
- All changes reach `main` through pull requests. See [CONTRIBUTING.md](CONTRIBUTING.md).

### Scope

Keep v0.x small. Embeddings, new backends, a memory router and similar features are on
the [roadmap](ROADMAP.md) and need an issue and agreement on the design before code. Do
not add them as part of an unrelated change.

## Part B: Snippet for your own projects

Connect HAM to your client first ([docs/clients.md](docs/clients.md)), then paste this
into your project's `AGENTS.md` (Codex and other agents) or `CLAUDE.md` (Claude Code).
Adjust it to taste.

```markdown
## Memory (HAM)

This project uses HAM (Hierarchical Agent Memory) through the `ham_*` MCP tools. HAM is
long-term memory shared across sessions and across agents. Use it as follows.

- At the start of every task, call `ham_context` and follow the instructions,
  preferences and decisions it returns.
- Before making a decision that may already have been made, call `ham_recall` with a
  short query.
- When something durable comes up, call `ham_remember` with the matching `kind`:
  - `decision`: a choice that was made, with the reason.
  - `preference`: how the user likes things done.
  - `instruction`: a standing rule for this project.
  - `fact`: something stable about the project or its environment.
- Keep each memory short and self-contained, so it makes sense months later to a
  different agent. Do not store chit-chat, temporary task state, or secrets such as API
  keys, passwords or tokens.
- If a memory is wrong or outdated, call `ham_supersede` with its id and the corrected
  content. Do not add a second, conflicting memory.
- Only call `ham_forget` when the user asks you to remove something.
- Use the default space unless the user names a different one.
```
