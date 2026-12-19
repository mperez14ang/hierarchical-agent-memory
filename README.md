# Hierarchical Agent Memory (HAM)

[![CI](https://github.com/mperez14ang/hierarchical-agent-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/mperez14ang/hierarchical-agent-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

**Agents are ephemeral. Context persists.**

Every agent session starts from zero: the decisions you made yesterday, the conventions
you explained last week and the preferences you repeat in every project are gone when
the session ends. The memory that some tools do keep is locked inside that one tool.
HAM is a local-first memory layer that sits under all your agents and is shared with
them over [MCP](https://modelcontextprotocol.io), so Codex, Claude Code and any other
MCP client read and write the same memory.

HAM is not a coding agent. It is the memory underneath one.

**Project status: alpha (v0.1).** v0.1 is the small core described below. The Python
API, storage schema and export format may change before 1.0. See the
[roadmap](ROADMAP.md).

## Quickstart

**1. Install.** HAM is not on PyPI yet, so install it from GitHub:

```bash
pip install git+https://github.com/mperez14ang/hierarchical-agent-memory
```

Your agents start `ham` as a separate process, so the `ham` command must be on your
`PATH`. Installing with `pipx install git+https://github.com/mperez14ang/hierarchical-agent-memory`
or `uv tool install git+https://github.com/mperez14ang/hierarchical-agent-memory` keeps it
isolated and on your `PATH`. Check with `ham --version`.

Requirements: Python 3.10 or newer, with an `sqlite3` module that includes FTS5 (standard
Python builds do; HAM says so if yours does not). The only runtime dependency is the
official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), plus `tomli`
on Python 3.10. MCP SDK 2.x needs Python 3.11 or newer, so on Python 3.10 HAM installs
and supports the SDK's 1.x line instead.

**2. Point a project at a space.** In your project directory:

```bash
ham init --space work/my-project
```

This writes a `.ham.toml` file, so HAM knows which space to use when it runs in this
directory or below it, and creates the space. Without `--space`, `ham init` derives the
space from the directory name, nested under the space of the nearest `.ham.toml` above it
if there is one (for example `work/my-project` if `~/work/.ham.toml` says
`space = "work"`).

**3. Connect Codex.**

```bash
codex mcp add ham --env HAM_CLIENT=codex -- ham serve
```

**4. Connect Claude Code.**

```bash
claude mcp add --scope user --env HAM_CLIENT=claude-code --transport stdio ham -- ham serve
```

**5. Try it.**

```bash
ham remember "Use pytest for all new tests" --kind instruction
ham context
```

Then start a session in Codex or Claude Code and ask it to call `ham_context`. To make
agents use HAM without being asked, paste the [agent snippet](AGENTS.md#part-b-snippet-for-your-own-projects)
into your project's `AGENTS.md` or `CLAUDE.md`.

Full client setup, including config-file alternatives and troubleshooting, is in
[docs/clients.md](docs/clients.md).

## Concepts

A short version. The details are in [docs/concepts.md](docs/concepts.md).

- **Spaces.** Memory lives in spaces addressed by slash paths, such as `personal`,
  `work/acme` or `work/acme/api`. Creating `work/acme/api` creates its parents too.
- **Inheritance.** Recall in `work/acme/api` also searches `work/acme` and `work`.
  Results from closer spaces rank higher. A preference stored in `personal` or `work`
  applies to every project below it.
- **Mounts.** A space can mount another space read-only, for example to share a set of
  conventions across unrelated projects. Recall and briefings then include the memories
  stored directly in the mounted space. Mounts are not transitive and cycles are rejected.
- **Provenance.** Every memory records which client wrote it (`codex`, `claude-code`,
  `cli`, ...), optionally which agent and session, and when. Corrections replace a memory
  with a new one and keep the old one as history.
- **Portability.** All memory is in one SQLite file on your machine and can be exported
  to and imported from JSONL.

```
personal                    preference   "Keep explanations short."
work                        fact         "We deploy with GitHub Actions."
└── work/acme               fact         "Acme repos are MIT-licensed."
    └── work/acme/api       decision     "New endpoints use FastAPI."
shared
└── shared/python-style     instruction  "Type hints everywhere; ruff, line length 100."

work/acme/api mounts shared/python-style (read-only)

Recall in work/acme/api searches, closest first:
  work/acme/api          the space itself
  work/acme              parent
  work                   grandparent
  shared/python-style    mount, ranked like a grandparent
```

Memory kinds: `fact`, `decision`, `preference`, `instruction`, `note` (default).
Pinned memories always appear in the `ham_context` briefing. Search is keyword-based
(SQLite FTS5 with English stemming); see [docs/concepts.md](docs/concepts.md#inheritance-and-ranking)
for the ranking formula.

## MCP tools

`ham serve` runs an MCP server over stdio with these tools. When `space` is omitted, the
default space is used (see [Configuration](#configuration)).

| Tool | Arguments | Use it to |
| --- | --- | --- |
| `ham_context` | `space?` | Get a Markdown briefing (pinned memories, instructions, preferences, decisions and the most recent facts and notes in scope). Call at the start of a task. |
| `ham_remember` | `content`, `kind?`, `tags?`, `pinned?`, `space?` | Store a durable decision, preference, instruction or fact. |
| `ham_recall` | `query`, `space?`, `limit?`, `kinds?`, `tags?` | Search memory in the space, its ancestors and its mounts. An empty `query` lists the most recent memories. `limit` is 1 to 50 (default 10). |
| `ham_supersede` | `id`, `new_content` | Correct a memory. The old one is kept as history and hidden by default. |
| `ham_forget` | `id`, `hard?` | Archive a memory, or delete it permanently with `hard=true`. |
| `ham_spaces` | `prefix?` | List spaces. |
| `ham_create_space` | `path`, `description?` | Create a space (and any missing parents), or set its description. |
| `ham_mount` | `space`, `target` | Mount the existing space `target` into `space`, read-only. |

## CLI

| Command | What it does |
| --- | --- |
| `ham init [--space PATH] [--force]` | Write `.ham.toml` in the current directory and create the space. Without `--space`, the space is derived from the directory name. `--force` overwrites an existing file. |
| `ham serve [--space PATH]` | Run the MCP server over stdio. `--space` sets the default space for tool calls. |
| `ham remember TEXT [--space] [--kind] [--tag ...] [--pin]` | Store a memory. The space is created if needed. |
| `ham recall [QUERY ...] [--space] [--limit] [--json]` | Search memory. With no query, list the most recent memories in scope. |
| `ham context [--space]` | Print the Markdown briefing for a space. |
| `ham spaces [PREFIX]` | List spaces. |
| `ham mount SPACE TARGET` | Mount `TARGET` into `SPACE`, read-only. |
| `ham unmount SPACE TARGET` | Remove that mount. |
| `ham supersede ID TEXT` | Replace a memory with a corrected one, keeping the old one as history. |
| `ham forget ID [--hard]` | Archive a memory, or delete it with `--hard`. |
| `ham export [--space-prefix PREFIX] > file.jsonl` | Export memory as JSONL to stdout. |
| `ham import FILE` | Import a JSONL export (`-` reads stdin). Memories that already exist are skipped. |
| `ham --version` | Print the installed version. |

Commands without `--space` use the default space (see [Configuration](#configuration)).
`ham COMMAND --help` shows every option.

## Python API

```python
from ham import HAM

ham = HAM()  # uses $HAM_HOME/ham.db, default ~/.ham/ham.db
ham.create_space("work/acme/api", description="Acme public API")
ham.remember("work/acme/api", "New endpoints use FastAPI.", kind="decision")
for hit in ham.recall("work/acme/api", "fastapi"):
    print(hit.origin, hit.origin_space, hit.memory.content)
print(ham.context("work/acme/api").to_markdown())
ham.close()
```

`HAM` is also importable as `ham.core.HAM` and works as a context manager. Errors are
subclasses of `ham.HAMError` (`InvalidSpacePath`, `SpaceNotFound`, `MemoryNotFound`,
`MountCycle`, ...). The API may change before 1.0.

## Configuration

| Setting | Purpose |
| --- | --- |
| `HAM_HOME` | Directory for HAM's data. The database is `$HAM_HOME/ham.db`. Default `~/.ham`. |
| `HAM_SPACE` | Default space when no space is given explicitly. |
| `HAM_CLIENT` | Client name recorded as provenance by `ham serve` (set it to `codex`, `claude-code`, ...). Default `mcp`. |
| `.ham.toml` | Project file with `space = "..."`, found by walking up from the current directory. |

The default space is resolved in this order: an explicit argument (`--space` on the CLI;
for MCP tool calls, the `space` argument and then `ham serve --space`), `HAM_SPACE`, the
nearest `.ham.toml`, then `default`.

## Why not just a CLAUDE.md / AGENTS.md file?

Instruction files are good at what they do, and HAM works alongside them. They are the
right place for a small set of rules that must load in every session. They are a poor
fit for the growing body of decisions and preferences that accumulates across projects:

- **Static vs. queryable.** A file is loaded whole into every session, so it has to stay
  small. HAM is searched, so agents pull in only what is relevant to the task.
- **One tool vs. shared.** `CLAUDE.md` is read by one tool and `AGENTS.md` by others. HAM
  is reached over MCP, so every connected client sees the same memory.
- **One repo vs. scoped.** A file lives in one repository. HAM spaces form a hierarchy,
  so a preference stored once in `personal` or `work` applies to every project below it,
  and mounts share conventions across projects without copying.
- **Anonymous vs. provenance.** A line in a file does not say who added it or when. Every
  HAM memory records the client, optional agent and session, and timestamps.
- **Overwritten vs. history.** Editing a file loses the old text unless you dig through
  version control. Superseding a memory keeps the old version, linked to the new one.

A practical setup: keep your instruction file short and include the
[HAM snippet](AGENTS.md#part-b-snippet-for-your-own-projects) so agents load context from
HAM at the start of each task.

## Data and privacy

HAM stores everything in a local SQLite file (`~/.ham/ham.db` by default) and makes no
network requests at runtime. The file is not encrypted by HAM. It can contain anything
your agents decided to remember, so treat it, and any JSONL export, as sensitive. Do not
store secrets such as API keys or passwords in memory. See [SECURITY.md](SECURITY.md).

## Roadmap

v0.1 is deliberately small. Next up are local embeddings and hybrid search, then a memory
router, contradiction detection and consolidation, then more storage backends. The full
plan, and how to influence it, is in [ROADMAP.md](ROADMAP.md).

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, tests and
the pull request flow, and [AGENTS.md](AGENTS.md) if you work with a coding agent. This
project follows a [code of conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE) © 2026 Manuel Pérez Angenscheidt
