"""Resolve ``{{name}}`` placeholders in requests."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace

from hitman.models import Auth, KeyValue, Request

_PLACEHOLDER = re.compile(r"\{\{\s*([^{}\s](?:[^{}\n]*[^{}\s])?)\s*\}\}")
_MAX_DEPTH = 10


class UnresolvedVariablesError(Exception):
    def __init__(self, names: set[str]) -> None:
        self.names = sorted(names)
        super().__init__(f"Unresolved variables: {', '.join(self.names)}")


def substitute(text: str, variables: Mapping[str, str], missing: set[str]) -> str:
    """Replace placeholders, following variables that refer to other variables."""

    def expand(value: str, depth: int) -> str:
        def lookup(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in variables or depth >= _MAX_DEPTH:
                missing.add(name)
                return match.group(0)
            return expand(variables[name], depth + 1)

        return _PLACEHOLDER.sub(lookup, value)

    return expand(text, 0)


def resolve_request(request: Request, variables: Mapping[str, str]) -> Request:
    """Return a copy with all variables filled in; raise if any used one is missing."""
    missing: set[str] = set()

    def sub(text: str) -> str:
        return substitute(text, variables, missing)

    def sub_pairs(pairs: list[KeyValue]) -> list[KeyValue]:
        return [KeyValue(sub(p.key), sub(p.value)) for p in pairs if p.enabled]

    auth = Auth(type=request.auth.type)
    if auth.type == "bearer":
        auth.token = sub(request.auth.token)
    elif auth.type == "basic":
        auth.username = sub(request.auth.username)
        auth.password = sub(request.auth.password)

    resolved = replace(
        request,
        url=sub(request.url),
        params=sub_pairs(request.params),
        headers=sub_pairs(request.headers),
        auth=auth,
        body=sub(request.body) if request.body_type != "none" else "",
        tests=[sub(line) for line in request.tests if not line.lstrip().startswith("#")],
    )
    if missing:
        raise UnresolvedVariablesError(missing)
    return resolved
