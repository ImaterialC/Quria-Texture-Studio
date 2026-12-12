"""Allow running Quria via `python -m quria`."""

from __future__ import annotations

import sys

from quria.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
