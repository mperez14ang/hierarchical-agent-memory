# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Before
1.0, minor versions may contain breaking changes; they are listed here.

## [Unreleased]

## [0.1.0] - 2026-12-19

First public release: the core memory layer.

### Added

- Hierarchical spaces addressed by slash paths (`work/acme/api`), with path validation
  (lowercase `[a-z0-9._-]` segments, maximum depth 8) and implicit creation of parent
  spaces.
- Inheritance: recall in a space also searches its ancestors, ranking closer spaces
  higher.
- Read-only mounts between spaces. Mounts are not transitive, and mounts that would
  create a cycle (or that target an ancestor) are rejected.
- Memories with kinds (`fact`, `decision`, `preference`, `instruction`, `note`),
  normalized tags, pinning and time-sortable IDs.
- Provenance on every memory: source client, optional agent and session, and creation and
  update timestamps in UTC.
- Corrections with `supersede`, which keeps the replaced memory as history; archive and
  permanent delete.
- Local SQLite storage in `$HAM_HOME/ham.db` (default `~/.ham/ham.db`) with WAL mode,
  schema versioning and FTS5 full-text search ranked by relevance, scope distance and
  recency.
- Context briefings rendered as Markdown for agents to read at the start of a task:
  pinned memories, instructions, preferences and decisions in scope, and the most recent
  facts and notes.
- Default space resolution from an explicit argument, `HAM_SPACE`, the nearest
  `.ham.toml`, or `default`.
- MCP server over stdio (`ham serve`) with the tools `ham_context`, `ham_remember`,
  `ham_recall`, `ham_supersede`, `ham_forget`, `ham_spaces`, `ham_create_space` and
  `ham_mount`. The client name is read from `HAM_CLIENT`; `ham serve --space` sets the
  default space for tool calls.
- Command-line interface: `ham init`, `serve`, `remember`, `recall`, `context`, `spaces`,
  `mount`, `unmount`, `supersede`, `forget`, `export`, `import` and `--version`.
  `ham init` without `--space` derives the space from the directory name.
- Python API: `ham.HAM` (also `ham.core.HAM`) and the `ham.HAMError` exception hierarchy.
- JSONL export and import (`ham import -` reads stdin). Imports run in one transaction
  and skip memories that already exist, so re-importing a file is safe.
- Documentation: README, concepts, client setup for Codex and Claude Code, an `AGENTS.md`
  snippet for user projects, roadmap, and contribution and security policies.
- Support for Python 3.10 to 3.13. MCP Python SDK 2.x needs Python 3.11 or newer, so on
  Python 3.10 HAM depends on, and is tested with, the SDK's 1.x line.
- Continuous integration on Python 3.10, 3.11, 3.12 and 3.13.

[Unreleased]: https://github.com/mperez14ang/hierarchical-agent-memory/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/mperez14ang/hierarchical-agent-memory/releases/tag/v0.1.0
