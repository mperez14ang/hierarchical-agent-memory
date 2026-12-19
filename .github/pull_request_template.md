## Summary

<!-- What does this change do, and why? -->

## Related issue

<!-- For example: Closes #123. Larger changes should have an issue agreed on first. -->

## How was it tested?

<!-- Tests added or changed, and any manual checks (use a temporary HAM_HOME). -->

## Checklist

- [ ] The PR title follows Conventional Commits (for example `fix(cli): ...`).
- [ ] Tests are added or updated, and `pytest --cov=ham --cov-fail-under=85` passes.
- [ ] `ruff check .` and `ruff format --check .` pass.
- [ ] `CHANGELOG.md` has an entry under `[Unreleased]` (or this change is not user-visible).
- [ ] Docs are updated (`README.md`, `docs/concepts.md`, `docs/clients.md`) if behaviour,
      commands, tools or configuration changed.
- [ ] No new runtime dependencies, or they were agreed in an issue.
- [ ] MCP tool descriptions, if changed, still say when an agent should call the tool.
