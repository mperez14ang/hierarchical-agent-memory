# Concepts

This page explains how HAM organizes and retrieves memory in v0.1. For setup, see the
[README](../README.md) and [client setup](clients.md).

## Spaces

A space is a container of memories, addressed by a slash-separated path:

```
personal
work
work/acme
work/acme/api
shared/python-style
```

### Path rules

- A path is one or more segments separated by `/`.
- Each segment uses only lowercase letters, digits, `.`, `_` and `-` (`[a-z0-9._-]`).
- No leading or trailing slash, no empty segments, and no `.` or `..` segments.
- At most 8 segments deep.

| Path | Valid? | Why |
| --- | --- | --- |
| `work/acme/api` | Yes | |
| `shared/python-style` | Yes | |
| `/work/acme` | No | Leading slash |
| `work/acme/` | No | Trailing slash |
| `work//acme` | No | Empty segment |
| `work/../acme` | No | `..` segment |
| `Work/Acme` | No | Uppercase letters |
| `work/my project` | No | Space character |

An invalid path raises `InvalidSpacePath` in the Python API; the CLI and MCP tools report
the error.

### Implicit parents

Creating `work/acme/api` also creates `work` and `work/acme` if they do not exist. A
space has a `path`, an optional `description` and a `created_at` timestamp.

You rarely need to create spaces by hand: `ham remember` and `ham_remember` create the
target space if it is missing, and `ham init` creates the space it writes to `.ham.toml`.
Recall and briefings accept a space that does not exist yet; they simply search its
ancestors (and find nothing if there are none).

## Inheritance and ranking

Recall in a space searches that space and then its ancestors:

```
recall in work/acme/api
  -> work/acme/api   (distance 0, origin "self")
  -> work/acme       (distance 1, origin "ancestor")
  -> work            (distance 2, origin "ancestor")
```

Inheritance only goes up. Recall in `work` does not see memories stored in
`work/acme/api`. Store a memory at the highest level where it is true: a personal
preference belongs in `personal`, a team convention in `work`, a project decision in the
project's space.

### Search

Recall is keyword search with SQLite FTS5 over each memory's content and tags. The query
is split into words; punctuation and FTS5 operators in it have no special meaning, and a
memory matches if it contains any of the words (memories that match more of them rank
higher). The index uses the `porter unicode61` tokenizer, so matching is
case-insensitive, ignores diacritics and applies English (Porter) stemming: "deploying"
matches "deploy". Text in other languages is searchable too, but stemming follows English
rules, so inflected forms may not match each other. Matching is by words, not meaning;
semantic search is on the [roadmap](../ROADMAP.md).

### Score

For a non-empty query, each candidate is scored as:

```
score = relevance - 0.15 * distance + 0.05 * freshness
```

- **relevance** is the FTS5 BM25 score (negated, so higher is better) divided by the
  best BM25 score of the same query, so the best text match has relevance 1.0.
- **distance** is 0 for the requested space, 1 for its parent, 2 for its grandparent and
  so on; mounted spaces count as distance 2.
- **freshness** is 1.0 for a memory created now and halves every 30 days.

Between two equally relevant memories, the one from the closer space always wins (the
recency boost is at most 0.05, less than one level of distance), while a much better
text match in an ancestor can still outrank a weak match in the space itself. The
formula lives in [`src/ham/ranking.py`](../src/ham/ranking.py) and is expected to change
when hybrid retrieval arrives (see the [roadmap](../ROADMAP.md)).

When the query is empty (or has no words), recall returns the most recent active
memories in scope, newest first, regardless of distance.

Each recall hit carries the memory, its score, its `origin` (`self`, `ancestor` or
`mount`) and its `origin_space`, so the caller can see where a memory came from.

Recall can be narrowed with filters (MCP tool and Python API): `kinds` keeps memories of
**any** of the given kinds, and `tags` keeps memories that have **all** of the given
tags. In the Python API, `include_inherited=False` restricts recall to the space itself
and `include_mounts=False` leaves out mounted spaces. Superseded and archived memories
are never returned by recall.

## Mounts

A mount makes one space's memories visible in another space's recall, without copying
them. For example, several unrelated projects can mount `shared/python-style`:

```bash
ham mount work/acme/api shared/python-style
```

Mounts in v0.1 follow these rules:

- **Read-only.** A mount affects what recall and briefings see. Writes always go to the
  space you name.
- **Only the mounted space.** Recall and briefings include the memories stored directly
  in the mounted space, not in its ancestors or descendants. Mounting
  `shared/python-style` does not bring in `shared`.
- **Only the space's own mounts.** Recall in `work/acme/api` uses the mounts of
  `work/acme/api` itself, not the mounts of its ancestors. A mount on `work` does not
  reach `work/acme/api`.
- **Ranked like a grandparent.** Mounted memories get the same scope penalty as an
  ancestor at distance 2.
- **Not transitive.** If `a` mounts `b` and `b` mounts `c`, recall in `a` sees `b` but
  not `c`.
- **The target must exist.** The mounting space is created if needed, but the mounted
  space must already exist (create it with `ham_create_space` or by storing a memory in
  it).
- **No ancestors, no cycles.** Mounting an ancestor is rejected because its memories are
  already inherited. Mounting the space itself or one of its descendants, or any mount
  that would create a cycle through other mounts, is rejected with `MountCycle`.

Mounts are created with `ham mount`, the `ham_mount` MCP tool or `HAM.mount()`, and
removed with `ham unmount SPACE TARGET` or `HAM.unmount()`. There is no MCP tool to
remove a mount in v0.1. `ham spaces` lists each space's mounts.

## Memories

| Field | Description |
| --- | --- |
| `id` | 26-character, time-sortable identifier in the ULID layout (millisecond timestamp followed by random bits, Crockford base32). Sorting ids as strings sorts memories by creation time. |
| `space` | Path of the space the memory belongs to. |
| `content` | The text of the memory. Required, at most 8,000 characters. |
| `kind` | `fact`, `decision`, `preference`, `instruction` or `note` (default). |
| `tags` | A list of short strings, included in full-text search and usable as filters. Tags are normalized: trimmed, lowercased, inner whitespace replaced by `-`, duplicates removed (`"Deploy Pipeline"` becomes `deploy-pipeline`). At most 20 tags of at most 64 characters each. |
| `pinned` | If true, the memory always appears in the context briefing. |
| `status` | `active`, `superseded` or `archived`. |
| `supersedes` | The id of the memory this one replaces, if it is a correction. |
| Provenance | `source_client`, `source_agent`, `source_session`, `created_at`, `updated_at`. See below. |

### Kinds

| Kind | Use it for | Example |
| --- | --- | --- |
| `instruction` | A standing rule agents should follow. | "Run `ruff format` before committing." |
| `preference` | How someone likes things done. | "Prefer small pull requests." |
| `decision` | A choice that was made, ideally with the reason. | "Use SQLite for v1; no concurrent writers yet." |
| `fact` | Something true about the project or environment. | "Production runs in eu-west-1." |
| `note` | Anything else worth keeping. | "The flaky test is tracked in issue 42." |

Kinds matter for briefings: instructions, preferences and decisions from the whole scope
are considered for the context briefing, while facts and notes appear there only when
they are pinned or among the most recent memories.

Keep memories short and self-contained. A memory should make sense when it is read on
its own, months later, by a different agent.

## Provenance

Every memory records where it came from:

| Field | Meaning |
| --- | --- |
| `source_client` | The program that wrote it. For the MCP server this is the value of `HAM_CLIENT` (for example `codex` or `claude-code`), or `mcp` if unset. The CLI records `cli`; the Python API defaults to `api`. |
| `source_agent` | Optional free text naming the agent. |
| `source_session` | Optional session identifier. The MCP server generates one per server process, so memories written in the same agent session share it. |
| `created_at`, `updated_at` | ISO-8601 timestamps in UTC. |

Provenance lets you answer "who told my agents this, and when?" and is the basis for
later features such as contradiction detection.

## Context briefings

`ham_context`, `ham context` and `HAM.context()` build a briefing for a space: a Markdown
document meant to be read by an agent at the start of a task. It draws on the same scope
as recall (the space, its ancestors and the spaces it mounts) and has these sections:

- **Pinned**: every pinned memory in scope. Pinned memories are always included and do
  not count against the limit.
- **Instructions**, **Preferences** and **Decisions**: memories of those kinds, closest
  space first, then newest first.
- **Recent facts and notes**: the most recent facts and notes.

The limit is 20 memories (`HAM.context(space, limit=...)` changes it in the Python API;
the CLI and MCP tool use 20). About a quarter of the limit is kept for recent facts and
notes when there are enough of them; slots one group does not use go to the other.
Superseded and archived memories are not included. Every memory in the briefing shows
its id, so an agent can supersede or forget it.

## Corrections: supersede, archive, delete

| Operation | How | What happens | Recoverable |
| --- | --- | --- | --- |
| Supersede | `ham_supersede`, `HAM.supersede()` | A new memory is created with `supersedes` set to the old id. The old memory gets status `superseded` and is hidden from recall and briefings by default. | The old memory stays in the database as history. |
| Archive | `ham_forget`, `ham forget ID`, `HAM.archive()` | The memory gets status `archived` and is hidden from recall and briefings. | The memory stays in the database. |
| Delete | `ham_forget` with `hard=true`, `ham forget ID --hard`, `HAM.delete()` | The memory is removed from the database. | No. |

Use **supersede** when a memory was wrong or is outdated and there is a correct
replacement: this keeps the history of what changed. Use **archive** when a memory is no
longer relevant and nothing replaces it. Use **delete** only when the content must not be
kept at all, for example if a secret was stored by mistake.

## Default space resolution

When a CLI command or MCP tool call does not name a space, HAM resolves one in this
order:

1. An explicit argument (`--space` on the CLI, `space` in a tool call).
2. The `HAM_SPACE` environment variable.
3. The nearest `.ham.toml` file, searching from the current working directory upward.
   The file holds a single key:

   ```toml
   space = "work/acme/api"
   ```

   `ham init --space work/acme/api` writes this file in the current directory. Without
   `--space`, `ham init` uses the directory name (lowercased, with characters that are
   not allowed in paths replaced by `-`), nested under the space of the nearest
   `.ham.toml` in a parent directory if there is one.
4. The space `default`.

For the MCP server, `ham serve --space PATH` sets the default for tool calls that omit
`space`, ahead of `HAM_SPACE`. The default is resolved once, when the server starts, and
"current working directory" is the directory the client started the server in. See
[client setup](clients.md#choosing-the-space).

## Storage

All data is in one SQLite file, `$HAM_HOME/ham.db`, with `HAM_HOME` defaulting to
`~/.ham`. The database uses WAL mode, so you will also see `ham.db-wal` and `ham.db-shm`
files next to it while HAM is running. Full-text search uses SQLite's FTS5 extension. The
schema version is stored in `PRAGMA user_version`, and HAM migrates older databases when
it opens them.

HAM makes no network requests at runtime.

## Export and import (JSONL)

```bash
ham export > ham-backup.jsonl
ham export --space-prefix work/acme > acme.jsonl
ham import ham-backup.jsonl
```

The export is JSON Lines: UTF-8 text with one JSON object per line. The first line is a
header (`{"type": "header", "format": "ham-jsonl", "version": 1, ...}`), followed by one
`{"type": "space", ...}` record per space (with its description and mounts) and one
`{"type": "memory", ...}` record per memory of any status, oldest first. Memory records
carry the fields described in [Memories](#memories), including provenance, `status` and
`supersedes`, so history travels with the data. `--space-prefix work/acme` limits the
export to `work/acme` and the spaces below it; their mounts are kept even if the mounted
space is outside the prefix, and an import creates such a missing mount target as an
empty space.

`ham import FILE` (or `ham import -` for stdin) reads the same format:

- It reports the number of **memories added**; `HAM.import_jsonl()` returns that count.
- Memories whose id already exists are skipped, so importing the same file twice is
  safe. Existing space descriptions are kept.
- The whole file is imported in one transaction: if any line is invalid, nothing is
  imported and the error names the line.
- Records without `"type"` are read as memories, and for those only `space` and
  `content` are required, so a hand-written file such as
  `{"space": "work", "content": "We deploy on Fridays"}` is a valid import.

Use export and import to back up memory, move it to another machine, or, in later
versions, move it to another storage backend. The format is part of the alpha surface
and may gain fields before 1.0. Exports contain your memory in plain text; store them as
carefully as the database itself.
