# HAM v0.1 — design spec

This is the design spec that v0.1 was built from, kept for reference. Where the
implementation differs in detail, the [README](../README.md) and
[docs/concepts.md](concepts.md) describe the actual behaviour.

Project: **Hierarchical Agent Memory (HAM)** — a persistent, hierarchical, portable memory layer that lives *below* AI agents.
Tagline: **"Agents are ephemeral. Context persists."**
Owner / primary maintainer: Manuel Pérez Angenscheidt (GitHub: `mperez14ang`).
Repo: `github.com/mperez14ang/hierarchical-agent-memory` — public, MIT license.
All repo content is in **English**.

Explicit non-goal: HAM is **not** another coding agent. It is the memory layer under agents (Codex, Claude Code first; later Hermes, OpenCode, Cursor and any MCP client).

## Design principles
1. Smallest core that is useful on day one. Local-first, zero external services, one SQLite file.
2. Few dependencies: the official MCP Python SDK (`mcp`) plus the standard library. No ORM, no web framework. `argparse` for the CLI.
3. Everything a memory says comes with provenance (who wrote it, from which client, when).
4. Portable: full export/import as JSONL so memory can move between machines and backends.
5. Python >= 3.10. Distribution name: `hierarchical-agent-memory`; import package: `ham`; console script: `ham`. Build backend: hatchling. Use `src/` layout.

## Core concepts

### Space
A hierarchical container of context, addressed by a slash path: `work`, `work/acme`, `work/acme/api`.
- Path rules: lowercase `[a-z0-9._-]` segments separated by `/`, no leading/trailing slash, max depth 8.
- Creating `a/b/c` implicitly creates `a` and `a/b`.
- **Inheritance:** a recall in space `a/b/c` searches `a/b/c`, then `a/b`, then `a` (ancestors). Results closer to the requested space rank higher (scope distance penalty).
- **Mounts:** a space can mount another space read-only (e.g. `work/project-x` mounts `shared/python-conventions`). Only the mounted space itself is included in recall (not its ancestors or descendants), ranked with a penalty equal to a distance-2 ancestor. Mounts are not transitive in v0.1. Prevent cycles.
- Space has: `path`, `description` (optional), `created_at`.

### Memory
- `id`: string, sortable time-based (ULID-like or `uuid7`-style; implement with stdlib, e.g. 48-bit ms timestamp + random, base32 Crockford, 26 chars).
- `space`: space path.
- `content`: text (required, max 8,000 chars).
- `kind`: one of `fact`, `decision`, `preference`, `instruction`, `note` (default `note`).
- `tags`: list of short strings.
- `pinned`: bool — pinned memories always appear in `context()` briefings.
- Provenance: `source_client` (e.g. `codex`, `claude-code`, `cli`), `source_agent` (free text, optional), `source_session` (optional), `created_at`, `updated_at` (ISO-8601 UTC).
- `supersedes`: id of the memory this one replaces (for corrections). A superseded memory is marked `status = superseded` and hidden from recall/context by default but kept for history.
- `status`: `active` | `superseded` | `archived`.

### Storage
- SQLite file at `$HAM_HOME/ham.db`, default `~/.ham/ham.db`. WAL mode. Schema versioned with `PRAGMA user_version` and a tiny migration function.
- Full-text search with **FTS5** over `content` + `tags` (external content table + triggers). Ranking = bm25 combined with scope distance penalty and a small recency boost; document the formula in code.
- If the query is empty, recall returns most recent active memories in scope.

## Python API (module `ham.core` exposes class `HAM`)
```python
ham = HAM(db_path=None)            # None -> $HAM_HOME/ham.db
ham.create_space(path, description=None) -> Space
ham.list_spaces(prefix=None) -> list[Space]
ham.mount(space, target) / ham.unmount(space, target)
ham.remember(space, content, kind="note", tags=(), pinned=False, source_client="api", source_agent=None, source_session=None, supersedes=None) -> Memory
ham.recall(space, query="", limit=10, kinds=None, tags=None, include_inherited=True, include_mounts=True) -> list[RecallHit]   # hit has memory, score, origin ("self" | "ancestor" | "mount"), origin_space
ham.context(space, limit=20) -> Briefing  # pinned + instructions/preferences/decisions in scope chain + most recent; renders to markdown via Briefing.to_markdown()
ham.get(id) -> Memory | None
ham.supersede(id, new_content, **kw) -> Memory
ham.archive(id) / ham.delete(id)
ham.export_jsonl(fp, space_prefix=None) / ham.import_jsonl(fp) -> int
```
Dataclasses in `ham.models`. Errors: `ham.errors.HAMError` subclasses (`InvalidSpacePath`, `SpaceNotFound`, `MemoryNotFound`, `MountCycle`).

## Default space resolution (for MCP server and CLI)
1. Explicit argument.
2. `HAM_SPACE` env var.
3. Nearest `.ham.toml` walking up from the current working directory, key `space = "..."` (parse with `tomllib`; on 3.10 use a tiny fallback parser for the single key, or depend on `tomli` only for <3.11).
4. Fallback `default`.

## MCP server (`ham serve`, stdio transport)
Use the official `mcp` Python SDK (check the installed version's actual API; latest is 2.x — verify how to declare tools; do not assume 1.x `FastMCP` import paths without checking).
Tools (names prefixed `ham_`):
- `ham_remember(content, kind?, tags?, pinned?, space?)`
- `ham_recall(query, space?, limit?, kinds?, tags?)`
- `ham_context(space?)` — returns the markdown briefing; agents should call this at session start.
- `ham_supersede(id, new_content)`
- `ham_forget(id, hard?)` — archive by default, delete if hard=true.
- `ham_spaces(prefix?)`
- `ham_create_space(path, description?)`
- `ham_mount(space, target)`
`source_client` is taken from env `HAM_CLIENT` (set in each client's config: `codex`, `claude-code`), default `mcp`.
Tool descriptions must be written for agents: say *when* to call each tool (e.g. remember durable decisions/preferences, not chit-chat; call `ham_context` at the start of a task).

## CLI (`ham`, argparse)
`ham init [--space PATH]` (writes `.ham.toml` in cwd) · `ham serve` · `ham remember TEXT [--space] [--kind] [--tag ...] [--pin]` · `ham recall [QUERY] [--space] [--limit] [--json]` · `ham context [--space]` · `ham spaces [PREFIX]` · `ham mount SPACE TARGET` · `ham forget ID [--hard]` · `ham export [--space-prefix] > file.jsonl` · `ham import file.jsonl` · `ham --version`.

## Client setup (document in README; verify the current exact syntax from official docs before writing)
- Codex: `~/.codex/config.toml` → `[mcp_servers.ham]` with `command`, `args = ["serve"]`, `env = { HAM_CLIENT = "codex" }`.
- Claude Code: `claude mcp add ham ...` with env `HAM_CLIENT=claude-code`.
- Plus an `AGENTS.md` snippet users can paste so agents call `ham_context` at start and `ham_remember` for durable facts.

## Quality bar
- pytest suite: spaces & path validation, inheritance ordering, mounts & cycle prevention, FTS ranking sanity, supersede/archive behavior, export→import round trip, default-space resolution, MCP tools callable in-process, CLI smoke tests. Target ≥ 85% coverage of `src/ham`.
- `ruff` clean (line length 100). Type hints everywhere.
- No network access at runtime.

## Full vision (goes in ROADMAP.md, not in v0.1 code)
Spaces with richer inheritance rules and mounts (transitive, writable mounts), provenance graph, memory router (decides what to store, where, and with which kind), retrieval upgrades (local embeddings, hybrid BM25 + vectors, re-ranking), swappable backends (Cognee as the first external backend, PostgreSQL + pgvector), contradiction detection and resolution, consolidation / "dreaming" jobs that propose merges and expirations, multi-user and sharing with permissions, agent handoffs (session summaries passed between agents), standalone HTTP API next to MCP, Docker packaging, richer CLI/TUI, benchmark and metrics (does memory reduce rework? retrieval precision/recall on a task suite), more clients (Hermes, OpenCode, Cursor, any MCP client). Principle from the owner: build the smallest core that is useful, technically interesting, extensible and fun to build; defer the rest.
