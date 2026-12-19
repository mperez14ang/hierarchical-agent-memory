# Connecting clients

HAM runs as a local MCP server over stdio: the client starts `ham serve` as a child
process and talks to it through stdin and stdout. Each client sets the environment
variable `HAM_CLIENT` so that memories record which client wrote them.

This page covers Codex and Claude Code, then the generic setup for any other MCP client.
The commands below were checked against the official documentation listed under
[Sources](#sources) in December 2026. If a client has changed its syntax since, its own
documentation wins.

## Before you start

1. Install HAM and check that the `ham` command works from a new terminal:

   ```bash
   ham --version
   ```

2. Clients start `ham` without activating your virtual environment. If `ham` only works
   inside a venv, either install it with `pipx` or `uv tool install` (see the
   [README](../README.md#quickstart)), or use the absolute path to the executable in the
   configurations below instead of `ham`. Find it with `which ham` (macOS and Linux) or
   `where ham` (Windows).

3. Optionally, run `ham init --space <path>` in your project so HAM knows which space to
   use there. See [Choosing the space](#choosing-the-space).

## Codex

The Codex CLI, the Codex IDE extension and the ChatGPT desktop app share one
configuration, so this setup applies to all of them.

### Option A: `codex mcp add`

```bash
codex mcp add ham --env HAM_CLIENT=codex -- ham serve
```

`--env` can be repeated for more variables, for example `--env HAM_SPACE=work/my-project`.
Everything after `--` is the command Codex runs to start the server.

### Option B: edit `config.toml`

Add this to `~/.codex/config.toml`:

```toml
[mcp_servers.ham]
command = "ham"
args = ["serve"]

[mcp_servers.ham.env]
HAM_CLIENT = "codex"
# Optional:
# HAM_SPACE = "work/my-project"
# HAM_HOME = "/path/to/ham-data"
```

The equivalent inline form `env = { HAM_CLIENT = "codex" }` under `[mcp_servers.ham]`
also works; it is the same TOML table.

Other options Codex supports for stdio servers include `cwd` (the directory to start the
server in), `startup_timeout_sec`, `tool_timeout_sec`, `enabled = false` (turn the server
off without removing it), and `enabled_tools` / `disabled_tools` (allow and deny lists).

A project can also have its own `.codex/config.toml`; Codex reads it only for trusted
projects.

### Check it

```bash
codex mcp list
```

Inside the Codex TUI, `/mcp` lists the active MCP servers.

## Claude Code

### Add the server

For all your projects (user scope):

```bash
claude mcp add --scope user --env HAM_CLIENT=claude-code --transport stdio ham -- ham serve
```

Notes on the syntax:

- Options (`--scope`, `--env`, `--transport`) go before the server name, `ham`.
- Everything after `--` is the command Claude Code runs to start the server.
- Keep another option, such as `--transport stdio`, between `--env` and the server name.
  `--env` accepts several `KEY=value` pairs, so a name placed right after it is read as
  another pair and rejected.

### Scopes

| Scope | Who sees it | Where it is stored |
| --- | --- | --- |
| `local` (default) | Only you, only in the current project | `~/.claude.json`, under the project's path |
| `project` | Everyone working in the project | `.mcp.json` in the project root |
| `user` | Only you, in all your projects | `~/.claude.json` |

For a server shared through the repository:

```bash
claude mcp add --scope project --env HAM_CLIENT=claude-code --transport stdio ham -- ham serve
```

This writes an entry like the following to `.mcp.json`, which you can also write by hand:

```json
{
  "mcpServers": {
    "ham": {
      "command": "ham",
      "args": ["serve"],
      "env": {
        "HAM_CLIENT": "claude-code"
      }
    }
  }
}
```

Two things to know about project scope:

- Claude Code asks each person for approval before it uses a project-scoped server. To
  reset those choices, run `claude mcp reset-project-choices`.
- Each person needs `ham` installed, and each person's HAM database is their own. In v0.1
  HAM memory is local to one machine; committing `.mcp.json` shares the configuration, not
  the memory.

### Check it

```bash
claude mcp list
claude mcp get ham
```

Inside Claude Code, `/mcp` shows server status. To remove the server:
`claude mcp remove ham --scope user` (use the scope you added it with).

## Other MCP clients

Any MCP client that can launch a local stdio server can use HAM. Configure it with:

| Field | Value |
| --- | --- |
| Command | `ham` (or the absolute path to it) |
| Arguments | `serve` (optionally `serve --space <path>`) |
| Environment | `HAM_CLIENT=<name of the client>`, optionally `HAM_SPACE` and `HAM_HOME` |
| Transport | stdio |

Many clients use a JSON shape similar to this one; check your client's documentation for
the exact file and keys:

```json
{
  "mcpServers": {
    "ham": {
      "command": "ham",
      "args": ["serve"],
      "env": { "HAM_CLIENT": "my-client" }
    }
  }
}
```

If `HAM_CLIENT` is not set, memories are recorded with the client name `mcp`.

Verified setup guides for more clients (such as Hermes, OpenCode and Cursor) are on the
[roadmap](../ROADMAP.md). Contributions are welcome; please link the client's official
documentation in the pull request.

## Telling agents to use HAM

Connecting the server makes the tools available. Agents use them more consistently when
your project instructions say when to call them. Paste the snippet from
[AGENTS.md, Part B](../AGENTS.md#part-b-snippet-for-your-own-projects) into your project's
`AGENTS.md` (read by Codex and other agents) or `CLAUDE.md` (read by Claude Code).

## Choosing the space

Tools that take an optional `space` argument fall back to a default space, resolved in
this order:

1. The `space` argument passed in the tool call.
2. The `--space` option of `ham serve`, if the client configuration passes one
   (`args = ["serve", "--space", "work/my-project"]`).
3. The `HAM_SPACE` environment variable of the server process.
4. The nearest `.ham.toml` file, searching upward from the directory the server was
   started in.
5. The space `default`.

The server resolves this default once, when it starts; the tool descriptions tell the
agent which space it is.

The `.ham.toml` lookup depends on the server's working directory. If your client starts
the server somewhere other than your project directory, the lookup will not find your
project's file. In that case pass `--space` to `ham serve`, set `HAM_SPACE` in the
server's environment, set `cwd` (in Codex), or have the agent pass `space` explicitly.
With a user-scoped server shared by many projects, `.ham.toml` files (or explicit
`space` arguments) are what keep each project's memories apart.

## Troubleshooting

- **`ham: command not found` or the server fails to start.** The client cannot find the
  executable. Use the absolute path from `which ham` as the command.
- **Checking the server by hand.** Run `ham serve` in a terminal. It waits for MCP messages
  on stdin; stop it with Ctrl+C. Errors at startup show up here.
- **Memories land in the wrong space.** Check `HAM_SPACE` in the client configuration and
  which `.ham.toml` is nearest to the server's working directory. `ham context` in your
  project directory shows what the CLI resolves.
- **Memories show the client as `mcp`.** `HAM_CLIENT` is not set in the client's
  configuration for this server.
- **Two clients see different memory.** They are using different `HAM_HOME` values (or
  none in one of them). Both must point to the same directory.

## Sources

- Codex, Model Context Protocol: <https://developers.openai.com/codex/mcp> (redirects to
  <https://learn.chatgpt.com/docs/extend/mcp?surface=cli>)
- Claude Code, Connect Claude Code to tools via MCP: <https://code.claude.com/docs/en/mcp>
