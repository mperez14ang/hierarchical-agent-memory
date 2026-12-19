# Roadmap

HAM's long-term goal is a memory layer that any agent can rely on: persistent across
sessions, organized by scope, explicit about where each memory came from, and portable
between tools, machines and storage backends.

v0.1 is a deliberately small core. This roadmap describes where the project is going and
roughly in what order. It is a plan, not a promise: priorities will move as real usage
shows what matters, and items may be split, merged or dropped. Until 1.0, minor versions
may include breaking changes; they will be listed in the [changelog](CHANGELOG.md).

## v0.1: Core (done)

The smallest version that is useful every day:

- Hierarchical **spaces** with inheritance, so a memory stored in `work` applies to every
  project under it.
- Read-only, non-transitive **mounts** to share a space across unrelated projects.
- **Memories** with kinds (`fact`, `decision`, `preference`, `instruction`, `note`),
  tags, pinning and full **provenance**.
- **Corrections** through supersede, with history kept; archive and hard delete.
- Local **SQLite** storage with FTS5 keyword search, ranked by relevance, scope distance
  and recency.
- An **MCP server** (`ham serve`) with eight tools, a **CLI** and a **Python API**.
- **JSONL export and import.**
- Documented setup for **Codex** and **Claude Code**.

## v0.2: Better retrieval

- **Local embeddings.** Compute vector representations of memories on the user's machine,
  with no external service. Keyword search misses paraphrases: a memory about "releases"
  should be found by a query about "deploying". Embedding support will be an optional
  install so the core stays light.
- **Hybrid search.** Combine BM25 keyword scores with vector similarity. Keywords are
  precise for names, identifiers and error messages; vectors handle meaning. Using both
  is more robust than either alone.
- **Re-ranking.** Re-order the top candidates with a more careful scoring step before they
  reach the agent. Agents have limited context, so the first few results matter most.

## v0.3: Memory that maintains itself

- **Memory router.** Decide what is worth storing, in which space, and with which kind,
  instead of relying on each agent to get this right. Today the quality of memory depends
  on how well each agent follows instructions; a router makes it consistent.
- **Contradiction detection and resolution.** Notice when a new memory conflicts with an
  existing one (for example two different decisions about the same database) and either
  propose a supersede or ask. Silent contradictions are the main way a long-lived memory
  goes bad.
- **Consolidation ("dreaming").** Background jobs that review memory and propose merges of
  near-duplicates and expiry of stale items. Proposals are reviewable, not silent
  rewrites, so the user stays in control of what their agents believe.

## v0.4: Backends and deployment

- **Storage backend interface.** Separate HAM's concepts (spaces, provenance, ranking)
  from where data is stored. SQLite stays the default.
- **Cognee** as the first external backend, to reuse an existing knowledge-graph memory
  engine rather than rebuild one.
- **PostgreSQL with pgvector**, for larger memory stores, servers and teams that already
  run Postgres.
- **Standalone HTTP API** next to MCP, for programs and services that are not MCP
  clients.
- **Docker packaging**, for running HAM as a shared service.

## v0.5: People and agents working together

- **Multi-user and sharing with permissions.** Let a team share spaces, with control over
  who can read and write each one. Today memory is per machine; teams need a shared
  source of truth.
- **Agent handoffs.** Pass a session summary from one agent to the next, so work started
  in one tool can continue in another without re-explaining.

## Ongoing

- **Benchmark and metrics.** Measure whether memory actually helps: does it reduce rework
  across sessions, and what are retrieval precision and recall on a fixed task suite?
  Without numbers, retrieval changes are guesswork. No results are published yet.
- **More clients.** Verified setup guides and testing for more MCP clients, such as
  Hermes, OpenCode and Cursor. HAM already works with any MCP client that can launch a
  stdio server; this is about documented, tested setups.

## Not yet scheduled

Ideas that are part of the long-term vision but have no milestone yet:

- **Richer spaces:** more flexible inheritance rules, transitive mounts and writable
  mounts.
- **Provenance graph:** track how memories derive from each other and from sessions,
  beyond the single `supersedes` link.
- **Richer CLI and a TUI** for browsing, reviewing and editing memory.

## Design principles and non-goals

- **Not a coding agent.** HAM is the memory layer underneath agents. It will not plan,
  edit code or run tasks.
- **Smallest useful core.** Each version should be useful on its own. Features are added
  when they make memory better for real use, not to complete a feature list.
- **Local-first.** The default setup needs no account, no server and no network access.
  Your memory is a file on your machine that you can inspect, back up and export.
- **Defer complexity until a real problem demands it.** Embeddings, external backends and
  multi-user support are planned, but each waits until the simpler version shows its
  limits.
- **Provenance and portability are not optional.** Every memory says where it came from,
  and all memory can be exported.

## How to influence the roadmap

- **Open an issue** using the feature request form, also for open-ended ideas and design
  questions. Describe the problem you have, not only the feature you want; that makes it
  easier to find the smallest fix.
- **Comment on existing issues** with your use case. Concrete examples carry more weight
  than votes.

Contributions to roadmap items are welcome, but please agree on the design in an issue
before writing a large change. See [CONTRIBUTING.md](CONTRIBUTING.md).
