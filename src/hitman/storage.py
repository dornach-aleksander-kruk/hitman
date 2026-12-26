"""File storage: one YAML file per request and per environment.

Layout::

    <root>/collections/<collection>/<request>.yaml
    <root>/environments/<environment>.yaml
"""

from __future__ import annotations

import contextlib
import os
import re
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from hitman.models import AUTH_TYPES, BODY_TYPES, METHODS, Auth, Environment, KeyValue, Request

_INVALID_NAME = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


class StorageError(Exception):
    """A file or name that cannot be used."""


class _Dumper(yaml.SafeDumper):
    pass


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_str)


def validate_name(name: str) -> str:
    name = name.strip()
    if not name or name.startswith(".") or _INVALID_NAME.search(name):
        raise StorageError(f"Invalid name: {name!r}")
    return name


class Storage:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.collections_dir = root / "collections"
        self.environments_dir = root / "environments"

    # Requests

    def list_collections(self) -> list[str]:
        if not self.collections_dir.is_dir():
            return []
        return sorted(
            p.name
            for p in self.collections_dir.iterdir()
            if p.is_dir() and not p.name.startswith(".")
        )

    def list_requests(self, collection: str) -> list[str]:
        return sorted(p.stem for p in (self.collections_dir / collection).glob("*.yaml"))

    def request_exists(self, collection: str, name: str) -> bool:
        return self._request_path(collection, name).exists()

    def load_request(self, collection: str, name: str) -> Request:
        path = self._request_path(collection, name)
        data = self._read(path)
        try:
            request = Request(
                name=name,
                method=str(data.get("method", "GET")).upper(),
                url=_text(data.get("url")),
                params=[_pair(p) for p in data.get("params") or []],
                headers=[_pair(h) for h in data.get("headers") or []],
                auth=Auth(**{k: _text(v) for k, v in (data.get("auth") or {}).items()}),
                body_type=str(data.get("body_type", "none")),
                body=_text(data.get("body")),
                tests=_lines(data.get("tests")),
            )
        except (TypeError, KeyError, AttributeError) as error:
            raise StorageError(f"Invalid request file {path}: {error}") from error
        if (
            request.method not in METHODS
            or request.auth.type not in AUTH_TYPES
            or request.body_type not in BODY_TYPES
        ):
            raise StorageError(f"Invalid request file {path}: unknown method, auth or body type")
        return request

    def save_request(self, collection: str, request: Request) -> None:
        data = asdict(request)
        del data["name"]  # the file name is the request name
        self._write(self._request_path(collection, request.name), data)

    def move_request(self, source: tuple[str, str], target: tuple[str, str]) -> None:
        """Rename a request and/or move it to another collection, never overwriting."""
        old, new = self._request_path(*source), self._request_path(*target)
        if old == new:
            return
        try:
            # On case-insensitive disks "a" and "A" are the same file: allow that rename.
            if new.exists() and not new.samefile(old):
                raise StorageError(f"Request already exists: {' / '.join(target)}")
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
        except OSError as error:
            raise StorageError(f"Cannot move {old}: {error}") from error
        self._remove_if_empty(old.parent)

    def delete_request(self, collection: str, name: str) -> None:
        path = self._request_path(collection, name)
        self._delete(path)
        self._remove_if_empty(path.parent)

    # Environments

    def list_environments(self) -> list[str]:
        return sorted(p.stem for p in self.environments_dir.glob("*.yaml"))

    def load_environment(self, name: str) -> Environment:
        path = self._environment_path(name)
        variables = self._read(path).get("variables") or {}
        if not isinstance(variables, dict):
            raise StorageError(f"Invalid environment file {path}: variables must be a mapping")
        return Environment(name, {str(k): _text(v) for k, v in variables.items()})

    def save_environment(self, environment: Environment) -> None:
        self._write(self._environment_path(environment.name), {"variables": environment.variables})

    def delete_environment(self, name: str) -> None:
        self._delete(self._environment_path(name))

    # Files

    def _request_path(self, collection: str, name: str) -> Path:
        return self.collections_dir / validate_name(collection) / f"{validate_name(name)}.yaml"

    def _environment_path(self, name: str) -> Path:
        return self.environments_dir / f"{validate_name(name)}.yaml"

    @staticmethod
    def _delete(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            raise StorageError(f"Cannot delete {path}: {error}") from error

    @staticmethod
    def _remove_if_empty(directory: Path) -> None:
        with contextlib.suppress(OSError):  # rmdir refuses to remove a non-empty directory
            directory.rmdir()

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
            raise StorageError(f"Cannot read {path}: {error}") from error
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise StorageError(f"Cannot read {path}: expected a mapping")
        return data

    @staticmethod
    def _write(path: Path, data: dict[str, Any]) -> None:
        """Write atomically. mkstemp creates the file as 0600, as it may hold secrets."""
        temporary: str | None = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                yaml.dump(data, file, Dumper=_Dumper, sort_keys=False, allow_unicode=True)
            os.replace(temporary, path)
        except OSError as error:
            if temporary:
                Path(temporary).unlink(missing_ok=True)
            raise StorageError(f"Cannot write {path}: {error}") from error


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _lines(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise TypeError("tests must be a list")
    return [_text(line) for line in value]


def _pair(data: dict[str, Any]) -> KeyValue:
    return KeyValue(str(data["key"]), _text(data.get("value")), bool(data.get("enabled", True)))
