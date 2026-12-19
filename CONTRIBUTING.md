# Contributing to HAM

Thanks for your interest in Hierarchical Agent Memory. Bug reports, documentation fixes,
tests and code are all welcome.

HAM is maintained by Manuel Pérez Angenscheidt ([@mperez14ang](https://github.com/mperez14ang)).
It is an alpha project with a small, deliberately limited scope; reading the
[README](README.md) and the [roadmap](ROADMAP.md) first will save you time.

## Before you start

- **Small fixes** (typos, clear bugs, missing tests): open a pull request directly.
- **Anything larger** (new features, behaviour changes, new dependencies, roadmap items):
  open an issue first and agree on the approach. This avoids work that cannot be merged.
- **Security problems:** do not open a public issue. Follow [SECURITY.md](SECURITY.md).

## Development setup

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/<your-username>/hierarchical-agent-memory.git
cd hierarchical-agent-memory
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

When you try HAM by hand while developing, point it at a throwaway data directory so you
do not mix test data into your real memory:

```bash
export HAM_HOME="$(mktemp -d)"
ham remember "test memory" --space scratch
ham recall --space scratch
```

## Tests and lint

CI runs these on Python 3.10, 3.11, 3.12 and 3.13. Run them locally before you push:

```bash
ruff check .
ruff format --check .            # run `ruff format .` to fix formatting
pytest --cov=ham --cov-fail-under=85
```

Guidelines:

- Every change needs tests. A bug fix needs a test that fails without the fix.
- Tests must not touch `~/.ham`. Use `tmp_path` and a temporary `HAM_HOME`.
- Coverage of `src/ham` must stay at or above 85%.
- Use type hints. Keep lines at most 100 characters (ruff enforces this).
- Do not add runtime dependencies without discussing it in an issue first.

[AGENTS.md](AGENTS.md) lists the full set of conventions. It is written for coding agents
but applies to everyone.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/):

```
<type>(<optional scope>): <short summary in the imperative>
```

Common types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `chore`.
Mark breaking changes with `!` after the type or a `BREAKING CHANGE:` footer.

Examples:

```
fix(cli): reject empty space path in ham init
test: cover mount cycle detection
docs: explain mount ranking in concepts.md
```

Use the same style for the pull request title.

## Pull request flow

1. Fork the repository and create a branch from `main`.
2. Make your change, with tests and documentation.
3. Add an entry under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) if the change is
   visible to users.
4. Open a pull request against `main` and fill in the template.

How changes are merged:

- **All changes land through pull requests to `main`**, including the maintainer's.
  Direct pushes to `main` are not allowed.
- **CI must pass.** The `test` job runs lint, formatting checks and the test suite on
  every supported Python version.
- **The maintainer reviews and merges.** [@mperez14ang](https://github.com/mperez14ang) is
  the code owner for the whole repository. Expect questions and requests for changes;
  they are part of the normal process.
- **External contributors:** in this repository, workflow runs on pull requests from
  contributors outside the project need maintainer approval before they start. If your
  checks show as waiting for approval, nothing is wrong; the maintainer will approve them.

## Documentation

If your change affects how HAM is used, update the docs in the same pull request:

- `README.md` for the quickstart, tool and command tables.
- `docs/concepts.md` for behaviour (spaces, ranking, mounts, corrections, formats).
- `docs/clients.md` for client setup. Link the client's official documentation for any
  setup instructions you add.

MCP tool descriptions are documentation too: agents read them to decide when to call a
tool. Keep them short, specific and focused on when to use the tool.

## Good first issues

Issues labelled
[`good first issue`](https://github.com/mperez14ang/hierarchical-agent-memory/labels/good%20first%20issue)
are small and self-contained. Good kinds of first contributions are:

- Clearer error messages, with a test.
- Tests for edge cases that are not covered yet.
- Documentation fixes and examples.
- A verified setup guide for another MCP client, linking its official docs.

If you want to work on an issue, comment on it first so two people do not do the same
work.

## Using coding agents

Contributions written with the help of coding agents are welcome. You are responsible for
the change: read it, run the checks, and be ready to explain it in review.

## Code of conduct and license

This project follows the [code of conduct](CODE_OF_CONDUCT.md). By contributing, you
agree that your contributions are licensed under the [MIT License](LICENSE).
