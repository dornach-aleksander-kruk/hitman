"""Command line entry point."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from platformdirs import user_data_path

from hitman.storage import Storage


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="hitman", description="Terminal REST client")
    parser.add_argument(
        "-d",
        "--dir",
        type=Path,
        default=user_data_path("hitman"),
        help="directory with collections and environments (default: %(default)s)",
    )
    commands = parser.add_subparsers(dest="command", title="commands")
    mcp = commands.add_parser("mcp", help="run an MCP server for AI agents on stdio")
    mcp.add_argument(
        "--allow-write",
        action="store_true",
        help="let agents save requests; they can then send your variables to any URL",
    )
    args = parser.parse_args(argv)
    storage = Storage(args.dir.expanduser())

    # Imported here, as each command needs only one of these large dependencies.
    if args.command == "mcp":
        from hitman.mcp_server import create_server

        create_server(storage, allow_write=args.allow_write).run()
    else:
        from hitman.app import HitmanApp

        HitmanApp(storage).run()
