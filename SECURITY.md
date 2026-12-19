# Security policy

## Supported versions

HAM is alpha software. Security fixes are made on `main` and released in the next
version. Only the latest release is supported.

| Version | Supported |
| --- | --- |
| 0.1.x | Yes |

## Reporting a vulnerability

Please report vulnerabilities privately. **Do not describe a security problem in a public
issue or pull request.**

Use GitHub's private vulnerability reporting:

1. Go to the repository's **Security** tab.
2. Click **Report a vulnerability**.
3. Describe the problem, the affected version or commit, steps to reproduce, and the
   impact you expect.

The report is visible only to you and the repository's maintainers. If the **Report a
vulnerability** button is not available, open an issue with the **Private contact
request** form, titled "Security contact request", with no details of the problem; the
maintainer will reach out to you privately. HAM is maintained by
one person, so responses are on a best-effort basis. You will be kept informed while the
problem is investigated and fixed, and can be credited in the published advisory if you
wish.

## What HAM stores and how to protect it

HAM is local-first. Understanding where data lives helps you decide what to protect:

- **The database.** All memory is stored in one SQLite file, `$HAM_HOME/ham.db`
  (`~/.ham/ham.db` by default), together with the `ham.db-wal` and `ham.db-shm` files that
  SQLite creates in WAL mode. HAM does not encrypt this file. It can contain anything your
  agents chose to remember: project details, decisions, names, internal URLs. Treat it as
  sensitive data, protect it with your operating system's file permissions and disk
  encryption, and be careful with backups and synced folders.
- **Exports.** `ham export` writes memory as plain-text JSONL. Handle exports like the
  database itself.
- **Secrets.** Do not store API keys, passwords, tokens or other credentials in memory.
  If one is stored by mistake, delete it permanently with `ham forget ID --hard` (archiving
  keeps the content in the database).
- **Network.** HAM makes no network requests at runtime. The MCP server (`ham serve`)
  communicates over stdio with the client that started it and does not listen on a
  network port.
- **Memory is input to agents.** Whatever is stored in HAM is later read by agents as
  context, and any connected client can write to it. Content from untrusted sources (web
  pages, issues, emails) that an agent stores can influence other agents later. Review
  memory you did not write yourself, for example with `ham recall` and `ham context`, and
  remove anything suspicious.

## Scope

In scope: the `hierarchical-agent-memory` package (the `ham` library, CLI and MCP
server) and this repository's workflows.

Out of scope: vulnerabilities in MCP clients (Codex, Claude Code and others), in Python
or SQLite themselves, or in third-party dependencies; please report those to their
maintainers. If you are unsure, report it here and it will be redirected.
