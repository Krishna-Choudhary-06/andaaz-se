"""CLI entrypoint for `python -m src.audio`."""

from .extractor import _main

if __name__ == "__main__":
    raise SystemExit(_main())
