"""Command line entry point."""

from __future__ import annotations

import argparse
from pathlib import Path

from platformdirs import user_data_path

from hitman.app import HitmanApp
from hitman.storage import Storage


def main() -> None:
    parser = argparse.ArgumentParser(prog="hitman", description="Terminal REST client")
    parser.add_argument(
        "-d",
        "--dir",
        type=Path,
        default=user_data_path("hitman"),
        help="directory with collections and environments (default: %(default)s)",
    )
    args = parser.parse_args()
    HitmanApp(Storage(args.dir.expanduser())).run()
