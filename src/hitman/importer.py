"""Import Postman files into the storage without overwriting anything."""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import unquote, urlparse

from hitman.models import Environment
from hitman.postman import PostmanData, PostmanError, convert
from hitman.storage import INVALID_NAME, Storage, StorageError

_MAX_NAME_LENGTH = 80


class ImportFailedError(Exception):
    """Nothing was imported."""


def import_postman(paths: Sequence[Path], storage: Storage) -> str:
    """Import files, or all JSON files in folders, and return a summary for the user."""
    data = PostmanData()
    # Read everything first, so a bad file does not leave half an import behind.
    for path in _json_files(paths):
        try:
            convert(json.loads(path.read_bytes()), data, path.name.split(".")[0])
        except (OSError, ValueError, RecursionError) as error:
            raise ImportFailedError(f"Cannot read {path}: {error}") from error
        except PostmanError as error:
            raise ImportFailedError(f"{path}: {error}") from error

    if not data.collections and not data.environments and not data.shared_variables:
        raise ImportFailedError("\n".join(["There is nothing to import", *_problems(data)]))
    notes = _place_shared_variables(data)
    try:
        lines = [*_save_collections(data, storage), *_save_environments(data, storage)]
    except StorageError as error:
        raise ImportFailedError(f"Import stopped halfway: {error}") from error
    return "\n".join([*lines, *notes, *_problems(data)])


def _problems(data: PostmanData) -> list[str]:
    lines = ["", "Check these:"] if data.problems else []
    for problem, names in data.problems.items():
        lines += [f"• {problem} ({len(names)}):", *(f"    {name}" for name in names)]
    return lines


def _json_files(paths: Sequence[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        path = path.expanduser()
        if path.is_dir():
            found = sorted(path.glob("*.json"))
            if not found:
                raise ImportFailedError(f"No JSON files in {path}")
            files += found
        else:
            files.append(path)
    return files


def _place_shared_variables(data: PostmanData) -> list[str]:
    """Hitman has one active environment, so shared variables are added to each imported one."""
    if not data.shared_variables:
        return []
    if not data.environments:
        data.environments = [Environment(n, v) for n, v in data.shared_variables.items()]
        return []
    shared: dict[str, str] = {}
    # In Postman, collection variables win over globals, and the environment wins over both.
    for name in sorted(data.shared_variables, key=lambda n: n != "Globals"):
        shared |= data.shared_variables[name]
    for environment in data.environments:
        environment.variables = shared | environment.variables
    return ["Collection and global variables were added to every imported environment"]


def _save_collections(data: PostmanData, storage: Storage) -> list[str]:
    lines = []
    taken = {name.casefold() for name in storage.list_collections()}
    for title, requests in data.collections.items():
        collection = _unique(title, taken)
        names: set[str] = set()
        for request in requests:
            request.name = _unique(request.name, names)
            storage.save_request(collection, request)
        lines.append(f"Collection {collection}: {len(requests)} requests")
    return lines


def _save_environments(data: PostmanData, storage: Storage) -> list[str]:
    lines = []
    taken = {name.casefold() for name in storage.list_environments()}
    for environment in data.environments:
        environment.name = _unique(environment.name, taken)
        storage.save_environment(environment)
        lines.append(f"Environment {environment.name}: {len(environment.variables)} variables")
    return lines


def _unique(name: str, taken: set[str]) -> str:
    """Make a valid file name that is not taken yet, ignoring case, and take it."""
    base = _clean(name)
    candidate, number = base, 2
    while candidate.casefold() in taken:
        candidate = f"{base} ({number})"
        number += 1
    taken.add(candidate.casefold())
    return candidate


def _clean(name: str) -> str:
    name = re.sub(r"\s+", " ", INVALID_NAME.sub("-", name)).strip(" .")
    return name[:_MAX_NAME_LENGTH].strip(" .") or "Unnamed"


def parse_typed_paths(text: str) -> list[Path]:
    """Accept one path, or what terminals paste for dropped files: quotes, escapes, file://."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("file://"):
        return [Path(unquote(urlparse(url).path)) for url in text.split()]
    if Path(text).expanduser().exists():
        return [Path(text)]
    try:
        return [Path(part) for part in shlex.split(text)]
    except ValueError:
        return [Path(text)]
