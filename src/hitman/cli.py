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
    import_command = commands.add_parser("import", help="import Postman files")
    import_command.add_argument(
        "paths",
        nargs="+",
        type=Path,
        metavar="path",
        help="exported collection or environment, or a folder with them",
    )
    args = parser.parse_args(argv)
    storage = Storage(args.dir.expanduser())

    # Imported here, as each command needs only one of these large dependencies.
    if args.command == "mcp":
        from hitman.mcp_server import create_server

        create_server(storage, allow_write=args.allow_write).run()
    elif args.command == "import":
        from hitman.importer import ImportFailedError, import_postman

        try:
            print(import_postman(args.paths, storage))
        except ImportFailedError as error:
            parser.exit(1, f"{error}\n")
    else:
        from hitman.app import HitmanApp

        HitmanApp(storage).run()
