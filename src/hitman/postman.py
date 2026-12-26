"""Convert Postman exports (collection v2.0/v2.1, environments, globals) to Hitman models."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

from hitman.kvtext import format_pairs
from hitman.models import METHODS, Auth, Environment, KeyValue, Request

_STATUS_CHECK = re.compile(
    r"\.to\.have\.status\(\s*(\d{3})\s*\)"
    r"|(?:pm\.response|responseCode)\.code\s*\)?\s*(?:===?|\.to\.(?:eql|equal)\()\s*(\d{3})"
)
_DYNAMIC_VARIABLE = re.compile(r"\{\{\s*\$\w+\s*\}\}")
_PATH_VARIABLE = re.compile(r"(?<=/):([^/?#:]+)")
_RAW_CONTENT_TYPES = {
    "xml": "application/xml",
    "html": "text/html",
    "javascript": "application/javascript",
}


class PostmanError(Exception):
    """Not a Postman export that can be converted."""


@dataclass
class PostmanData:
    """The result of converting any number of files."""

    collections: dict[str, list[Request]] = field(default_factory=dict)
    environments: list[Environment] = field(default_factory=list)
    shared_variables: dict[str, dict[str, str]] = field(default_factory=dict)
    """Variables of whole collections and Postman globals, by collection name."""
    problems: dict[str, list[str]] = field(default_factory=dict)
    """What could not be converted, with the names of the affected requests."""

    def report(self, problem: str, name: str) -> None:
        names = self.problems.setdefault(problem, [])
        if name not in names:
            names.append(name)


def convert(document: Any, data: PostmanData, default_name: str) -> None:
    """Add one parsed JSON file to ``data``; ``default_name`` is for files without a name."""
    if isinstance(document, dict):  # files from the Postman API have a wrapper
        document = document.get("collection") or document.get("environment") or document
    try:
        if isinstance(document, dict) and isinstance(document.get("item"), list):
            info = document.get("info") or document
            name = _text(info.get("name")) or default_name
            variables = _variables(document.get("variable"))
            if variables:
                data.shared_variables.setdefault(name, {}).update(variables)
            _Collection(data).add_items(document, name, None)
        elif isinstance(document, dict) and isinstance(document.get("values"), list):
            variables = _variables(document["values"])
            if document.get("_postman_variable_scope") == "globals":
                data.shared_variables.setdefault("Globals", {}).update(variables)
            else:
                name = _text(document.get("name")) or default_name
                data.environments.append(Environment(name, variables))
        elif isinstance(document, dict) and isinstance(document.get("requests"), list):
            raise PostmanError("old Postman format, export it again as Collection v2.1")
        else:
            raise PostmanError("not a Postman collection or environment")
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise PostmanError(f"damaged Postman file ({error})") from error


class _Collection:
    def __init__(self, data: PostmanData) -> None:
        self.data = data

    def add_items(self, parent: dict[str, Any], path: str, inherited_auth: Any) -> None:
        """Add requests; a folder becomes a collection named ``Collection - Folder``."""
        auth = parent.get("auth") or inherited_auth
        if parent.get("event") and _scripts(parent):
            self.data.report("Collection and folder scripts are not imported", path)
        for item in parent["item"]:
            name = _text(item.get("name")) or "Unnamed"
            if "item" in item:
                self.add_items(item, f"{path} - {name}", auth)
            elif "request" in item:
                request = self._request(item, f"{path} / {name}", name, auth)
                if request:
                    self.data.collections.setdefault(path, []).append(request)

    def _request(
        self, item: dict[str, Any], label: str, name: str, inherited_auth: Any
    ) -> Request | None:
        source = item["request"]
        if isinstance(source, str):  # shorthand: only a URL
            source = {"url": source}
        method = (_text(source.get("method")) or "GET").upper()
        if method not in METHODS:
            self.data.report(f"Skipped, method {method} is not supported", label)
            return None

        request = Request(name=name, method=method)
        self._add_url(request, source.get("url"), label)
        header = source.get("header")
        if isinstance(header, str):
            header = [
                {"key": k, "value": v}
                for k, _, v in (line.partition(":") for line in header.splitlines())
            ]
        request.headers = self._pairs(header, label)
        self._add_auth(request, source.get("auth") or inherited_auth, label)

        # Like Postman, ignore a leftover body in GET and HEAD unless it is enabled explicitly.
        keeps_body = (item.get("protocolProfileBehavior") or {}).get("disableBodyPruning")
        if method not in ("GET", "HEAD") or keeps_body:
            self._add_body(request, source.get("body"), label)
        self._add_tests(request, item, label)

        if _DYNAMIC_VARIABLE.search(repr(request)):
            self.data.report("Uses dynamic variables like {{$guid}}, not supported", label)
        return request

    def _add_url(self, request: Request, url: Any, label: str) -> None:
        if not isinstance(url, dict):
            url = {"raw": _text(url)}
        raw = _text(url.get("raw")) or _build_url(url)
        address, _, query = raw.partition("#")[0].partition("?")
        items = url.get("query")
        if items is None:
            items = [
                {"key": key, "value": value}
                for key, _, value in (part.partition("=") for part in query.split("&"))
            ]
        request.params = self._pairs(items, label)
        for pair in request.params:  # Postman stores them encoded; Hitman encodes when sending
            pair.key, pair.value = unquote(pair.key), unquote(pair.value)

        values = {_text(v.get("key")): _text(v.get("value")) for v in url.get("variable") or []}

        def fill(match: re.Match[str]) -> str:
            key = match.group(1)
            if values.get(key):
                return values[key]
            self.data.report("Path variables without a value became {{name}}", label)
            return f"{{{{{key}}}}}"

        request.url = _PATH_VARIABLE.sub(fill, address)

    def _add_auth(self, request: Request, auth: Any, label: str) -> None:
        kind = _text((auth or {}).get("type")) or "noauth"
        details = _auth_details((auth or {}).get(kind))
        if kind == "bearer":
            request.auth = Auth("bearer", token=details.get("token", ""))
        elif kind == "oauth2" and details.get("accessToken"):
            request.auth = Auth("bearer", token=details["accessToken"])
        elif kind == "basic":
            request.auth = Auth(
                "basic",
                username=details.get("username", ""),
                password=details.get("password", ""),
            )
        elif kind == "apikey" and details.get("key"):
            pair = KeyValue(details["key"], details.get("value", ""))
            target = request.params if details.get("in") == "query" else request.headers
            target.append(pair)
        elif kind != "noauth":
            self.data.report(f"Auth type {kind} is not supported, set it up by hand", label)

    def _add_body(self, request: Request, body: Any, label: str) -> None:
        if not body or body.get("disabled"):
            return
        mode = body.get("mode")
        if mode == "raw" and body.get("raw"):
            request.body = _text(body["raw"])
            language = ((body.get("options") or {}).get("raw") or {}).get("language")
            types = [h.value for h in request.headers if h.key.lower() == "content-type"]
            is_json = language == "json" or any("json" in value for value in types)
            request.body_type = "json" if is_json else "text"
            if language in _RAW_CONTENT_TYPES and not types:
                request.headers.append(KeyValue("Content-Type", _RAW_CONTENT_TYPES[language]))
        elif mode == "urlencoded" and body.get("urlencoded"):
            request.body = format_pairs(self._pairs(body["urlencoded"], label), "=")
            request.body_type = "form"
        elif mode == "graphql" and body.get("graphql"):
            query = json.dumps(_text(body["graphql"].get("query")), ensure_ascii=False)
            variables = body["graphql"].get("variables") or "{}"
            if not isinstance(variables, str):
                variables = json.dumps(variables, ensure_ascii=False)
            request.body = f'{{\n  "query": {query},\n  "variables": {variables}\n}}'
            request.body_type = "json"
        elif mode in ("formdata", "file") and body.get(mode):
            self.data.report("File and multipart bodies are not supported, body left out", label)

    def _add_tests(self, request: Request, item: dict[str, Any], label: str) -> None:
        scripts = _scripts(item)
        codes = {a or b for script in scripts for a, b in _STATUS_CHECK.findall(script)}
        if len(codes) == 1:  # several codes mean alternatives or conditions
            request.tests = [f"status == {codes.pop()}"]
        if scripts:
            self.data.report("Scripts are not imported, except simple status checks", label)

    def _pairs(self, items: Iterable[Any] | None, label: str) -> list[KeyValue]:
        pairs = []
        for item in items or []:
            key, value = _text(item.get("key")).strip(), _text(item.get("value")).strip()
            if not key:
                continue
            if "\n" in value:  # Hitman edits pairs as single lines
                self.data.report("Line breaks inside values were replaced with spaces", label)
                value = " ".join(value.splitlines())
            pairs.append(KeyValue(key, value, not item.get("disabled")))
        return pairs


def _variables(items: Any) -> dict[str, str]:
    return {
        _text(item.get("key") or item.get("id")).strip(): _text(item.get("value"))
        for item in items or []
        if (item.get("key") or item.get("id"))
        and not item.get("disabled")
        and item.get("enabled", True)
    }


def _scripts(item: dict[str, Any]) -> list[str]:
    scripts = []
    events = item.get("event") or []
    for event in [events] if isinstance(events, dict) else events:
        script = event.get("script") or []
        lines = (script.get("exec") or []) if isinstance(script, dict) else script
        code = lines if isinstance(lines, str) else "\n".join(map(_text, lines))
        code = re.sub(r"^\s*//.*$", "", code, flags=re.MULTILINE)
        if code.strip() and not event.get("disabled"):
            scripts.append(code)
    return scripts


def _auth_details(details: Any) -> dict[str, str]:
    """v2.1 has a list of keys and values, v2.0 a plain object."""
    if isinstance(details, list):
        return {_text(d.get("key")): _text(d.get("value")) for d in details}
    return {key: _text(value) for key, value in (details or {}).items()}


def _build_url(url: dict[str, Any]) -> str:
    host, path = url.get("host") or "", url.get("path") or ""
    if isinstance(host, list):
        host = ".".join(host)
    if isinstance(path, list):
        path = "/".join(p if isinstance(p, str) else _text(p.get("value")) for p in path)
    protocol = f"{url['protocol']}://" if url.get("protocol") else ""
    port = f":{url['port']}" if url.get("port") else ""
    return f"{protocol}{host}{port}" + (f"/{path.lstrip('/')}" if path else "")


def _text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
