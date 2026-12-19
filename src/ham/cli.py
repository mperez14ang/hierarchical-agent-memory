"""The ``ham`` command-line interface.

Run ``ham --help`` or ``ham COMMAND --help`` for usage. Commands that take ``--space``
fall back to the default space resolution described in :mod:`ham.config`. Memories
written from the CLI record ``source_client = "cli"``.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from ham._version import __version__
from ham.config import (
    CONFIG_FILENAME,
    DEFAULT_SPACE,
    find_config_space,
    render_config,
    resolve_space,
)
from ham.core import HAM
from ham.errors import HAMError
from ham.models import KINDS
from ham.paths import slugify_segment, validate_space_path
from ham.render import hits_text, spaces_text

CLI_CLIENT = "cli"


def _ham() -> HAM:
    return HAM()


def _out(text: str) -> None:
    sys.stdout.write(text if text.endswith("\n") else text + "\n")


def _err(text: str) -> None:
    sys.stderr.write(text + "\n")


def _use_utf8(stream: object, errors: str = "strict") -> None:
    """Make a standard text stream use UTF-8, the encoding of HAM's exports and briefings.

    On Windows, redirected and piped standard streams use the ANSI code page (such as
    cp1252) by default. That cannot encode every memory (or the arrows in briefings),
    and it would silently garble non-ASCII text in a JSONL import read from stdin.
    """
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("_", "-")
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None or encoding in ("utf-8", "utf8"):
        return
    try:
        reconfigure(encoding="utf-8", errors=errors)
    except (OSError, ValueError):  # pragma: no cover - a stream that cannot be changed
        pass


def _memories(count: int) -> str:
    return f"{count} {'memory' if count == 1 else 'memories'}"


# -- commands ----------------------------------------------------------------------


def suggest_space(cwd: Path) -> str:
    """Suggest a space for ``ham init`` in ``cwd`` when ``--space`` is not given.

    The directory name becomes a path segment, nested under the space of the nearest
    ``.ham.toml`` above ``cwd`` if there is one: ``~/work`` with ``space = "work"``
    and ``ham init`` in ``~/work/acme`` gives ``work/acme``.
    """
    segment = slugify_segment(cwd.name)
    found = find_config_space(cwd.parent) if cwd.parent != cwd else None
    if found is None:
        return segment or DEFAULT_SPACE
    parent_space = found[0]
    return f"{parent_space}/{segment}" if segment else parent_space


def cmd_init(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    config_path = cwd / CONFIG_FILENAME
    if config_path.exists() and not args.force:
        _err(f"ham: error: {config_path} already exists (use --force to overwrite).")
        return 1
    space = validate_space_path(args.space or suggest_space(cwd))
    config_path.write_text(render_config(space), encoding="utf-8")
    with _ham() as ham:
        ham.create_space(space)
    _out(f'Wrote {config_path} with space = "{space}".')
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from ham.server import serve  # Imported here so other commands do not load the SDK.

    serve(space=args.space)
    return 0


def cmd_remember(args: argparse.Namespace) -> int:
    with _ham() as ham:
        memory = ham.remember(
            resolve_space(args.space),
            args.text,
            kind=args.kind,
            tags=args.tag or (),
            pinned=args.pin,
            source_client=CLI_CLIENT,
        )
    _out(f"Remembered {memory.id} in {memory.space} ({memory.kind}).")
    return 0


def cmd_recall(args: argparse.Namespace) -> int:
    space = resolve_space(args.space)
    query = " ".join(args.query)
    with _ham() as ham:
        hits = ham.recall(space, query, limit=args.limit)
    if args.json:
        _out(json.dumps([hit.to_dict() for hit in hits], indent=2, ensure_ascii=False))
    else:
        _out(hits_text(hits, query=query, space=space))
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    with _ham() as ham:
        _out(ham.context(resolve_space(args.space)).to_markdown())
    return 0


def cmd_spaces(args: argparse.Namespace) -> int:
    with _ham() as ham:
        _out(spaces_text(ham.list_spaces(args.prefix)))
    return 0


def cmd_mount(args: argparse.Namespace) -> int:
    with _ham() as ham:
        ham.mount(args.space, args.target)
    _out(f"Mounted {args.target} into {args.space} (read-only).")
    return 0


def cmd_unmount(args: argparse.Namespace) -> int:
    with _ham() as ham:
        ham.unmount(args.space, args.target)
    _out(f"Unmounted {args.target} from {args.space}.")
    return 0


def cmd_supersede(args: argparse.Namespace) -> int:
    with _ham() as ham:
        memory = ham.supersede(args.id, args.text, source_client=CLI_CLIENT)
    _out(f"Superseded {args.id} with {memory.id} in {memory.space}.")
    return 0


def cmd_forget(args: argparse.Namespace) -> int:
    with _ham() as ham:
        if args.hard:
            ham.delete(args.id)
            _out(f"Deleted {args.id}.")
        else:
            memory = ham.archive(args.id)
            _out(f"Memory {args.id} is now {memory.status}.")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    with _ham() as ham:
        count = ham.export_jsonl(sys.stdout, space_prefix=args.space_prefix)
    _err(f"Exported {_memories(count)}.")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    with _ham() as ham:
        if args.file == "-":
            _use_utf8(sys.stdin)
            count = ham.import_jsonl(sys.stdin)
        else:
            with open(args.file, encoding="utf-8") as handle:
                count = ham.import_jsonl(handle)
    _out(f"Imported {_memories(count)}.")
    return 0


# -- parser ------------------------------------------------------------------------

Handler = Callable[[argparse.Namespace], int]


def _add_space_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--space",
        help="space path (default: $HAM_SPACE, then the nearest .ham.toml, then 'default')",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ham",
        description="Hierarchical Agent Memory: agents are ephemeral, context persists.",
    )
    parser.add_argument("--version", action="version", version=f"ham {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    def command(name: str, handler: Handler, help_text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(handler=handler)
        return sub

    init = command("init", cmd_init, "Write .ham.toml in the current directory.")
    init.add_argument("--space", help="space for this directory (default: derived from it)")
    init.add_argument("--force", action="store_true", help="overwrite an existing .ham.toml")

    _add_space_option(command("serve", cmd_serve, "Run the MCP server over stdio."))

    remember = command("remember", cmd_remember, "Store a memory.")
    remember.add_argument("text", help="the memory")
    _add_space_option(remember)
    remember.add_argument("--kind", choices=KINDS, default="note", help="default: note")
    remember.add_argument("--tag", action="append", help="tag (repeat for several)")
    remember.add_argument("--pin", action="store_true", help="always show it in briefings")

    recall = command("recall", cmd_recall, "Search memory (most recent if no query).")
    recall.add_argument("query", nargs="*", default=[], help="keywords")
    _add_space_option(recall)
    recall.add_argument("--limit", type=int, default=10, help="maximum results (default 10)")
    recall.add_argument("--json", action="store_true", help="print JSON")

    _add_space_option(command("context", cmd_context, "Print the briefing for a space."))

    spaces = command("spaces", cmd_spaces, "List spaces.")
    spaces.add_argument("prefix", nargs="?", help="only this space and the spaces below it")

    for name, handler, help_text in (
        ("mount", cmd_mount, "Mount TARGET into SPACE, read-only."),
        ("unmount", cmd_unmount, "Remove the mount of TARGET from SPACE."),
    ):
        sub = command(name, handler, help_text)
        sub.add_argument("space", metavar="SPACE")
        sub.add_argument("target", metavar="TARGET")

    supersede = command("supersede", cmd_supersede, "Replace a memory with a corrected one.")
    supersede.add_argument("id", metavar="ID")
    supersede.add_argument("text", help="the corrected memory")

    forget = command("forget", cmd_forget, "Archive a memory (or delete it with --hard).")
    forget.add_argument("id", metavar="ID")
    forget.add_argument("--hard", action="store_true", help="delete permanently")

    export = command("export", cmd_export, "Write memory as JSONL to stdout.")
    export.add_argument("--space-prefix", help="only this space and the spaces below it")

    import_ = command("import", cmd_import, "Import a JSONL export.")
    import_.add_argument("file", help="JSONL file, or - for stdin")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``ham`` console script. Returns the exit code."""
    _use_utf8(sys.stdout)
    _use_utf8(sys.stderr, errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (HAMError, ValueError, OSError, sqlite3.Error) as exc:
        _err(f"ham: error: {exc}")
        return 1
