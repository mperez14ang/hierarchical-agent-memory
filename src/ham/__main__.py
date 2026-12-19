"""Allow ``python -m ham`` as an alias of the ``ham`` command."""

from ham.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
