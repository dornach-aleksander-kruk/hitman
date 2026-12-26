"""MCP server: lets AI agents use the saved requests.

Agents see the names of environment variables but not their values. By default they can only send
requests the user has saved. Saving new ones needs ``--allow-write``, because an agent that chooses
the URL could send secrets such as ``{{token}}`` anywhere.
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from hitman.http_client import RequestError
from hitman.models import Auth, KeyValue, Request
from hitman.runner import run_request
from hitman.storage import Storage, StorageError
from hitman.variables import UnresolvedVariablesError

MASK = "***"
MAX_BODY_CHARS = 50_000
_SENSITIVE_WORDS = ("auth", "cookie", "token", "key", "secret", "password")


def _mask(value: str) -> str:
    """Hide a literal secret; a reference such as ``{{token}}`` is safe to show."""
    return value if not value or value.startswith("{{") and value.endswith("}}") else MASK


def _describe_pairs(pairs: list[KeyValue]) -> list[dict[str, Any]]:
    return [
        {
            "key": p.key,
            "value": _mask(p.value)
            if any(word in p.key.lower() for word in _SENSITIVE_WORDS)
            else p.value,
            "enabled": p.enabled,
        }
        for p in pairs
    ]


def create_server(storage: Storage, *, allow_write: bool = False) -> MCPServer:
    server = MCPServer(
        "hitman",
        instructions="Saved REST requests of the user. List them first, then send them by name.",
    )

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def list_requests() -> dict[str, list[str]]:
        """List saved request names by collection."""
        return {name: storage.list_requests(name) for name in storage.list_collections()}

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def list_environments() -> dict[str, list[str]]:
        """List environments with the names of their variables. Values are never shown."""
        try:
            return {
                name: list(storage.load_environment(name).variables)
                for name in storage.list_environments()
            }
        except StorageError as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def get_request(collection: str, name: str) -> dict[str, Any]:
        """Show a saved request. Literal credentials are replaced with ***."""
        try:
            request = storage.load_request(collection, name)
        except StorageError as error:
            raise ToolError(str(error)) from error
        return {
            "method": request.method,
            "url": request.url,
            "params": _describe_pairs(request.params),
            "headers": _describe_pairs(request.headers),
            "auth": {
                "type": request.auth.type,
                "token": _mask(request.auth.token),
                "username": request.auth.username,
                "password": _mask(request.auth.password),
            },
            "body_type": request.body_type,
            "body": request.body,
            "tests": request.tests,
        }

    @server.tool(annotations=ToolAnnotations(destructive_hint=True, open_world_hint=True))
    async def send_request(
        collection: str, name: str, environment: str | None = None
    ) -> dict[str, Any]:
        """Send a saved request and return the response with its test results.

        This really calls the API, so POST, PUT, PATCH and DELETE can change data.
        """
        try:
            request = storage.load_request(collection, name)
            variables = storage.load_environment(environment).variables if environment else {}
            response, results = await run_request(request, variables)
        except (StorageError, UnresolvedVariablesError, RequestError) as error:
            raise ToolError(str(error)) from error
        return {
            "status": response.status,
            "reason": response.reason,
            "elapsed_ms": round(response.elapsed_ms),
            "headers": [f"{key}: {value}" for key, value in response.headers],
            "body": response.text[:MAX_BODY_CHARS],
            "body_truncated": len(response.text) > MAX_BODY_CHARS,
            "tests": [{"test": r.test, "passed": r.passed, "detail": r.detail} for r in results],
        }

    if allow_write:

        @server.tool(annotations=ToolAnnotations(destructive_hint=True))
        def save_request(
            collection: str,
            name: str,
            url: str,
            method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"] = "GET",
            params: dict[str, str] | None = None,
            headers: dict[str, str] | None = None,
            bearer_token: str = "",
            body_type: Literal["none", "json", "text", "form"] = "none",
            body: str = "",
            tests: list[str] | None = None,
            overwrite: bool = False,
        ) -> str:
            """Save a request.

            Use {{name}} for environment variables, also for secrets such as bearer_token.
            Tests are lines like: status == 200, time < 500, json user.name == "Ada",
            header content-type contains json. A form body has one name=value pair per line.
            """
            request = Request(
                name=name,
                method=method,
                url=url,
                params=[KeyValue(k, v) for k, v in (params or {}).items()],
                headers=[KeyValue(k, v) for k, v in (headers or {}).items()],
                auth=Auth("bearer", token=bearer_token) if bearer_token else Auth(),
                body_type=body_type,
                body=body,
                tests=tests or [],
            )
            values = [bearer_token, *(p.value for p in request.params + request.headers)]
            if MASK in values:
                raise ToolError(f"{MASK} is a hidden value, not a real one: use a {{{{variable}}}}")
            try:
                if storage.request_exists(collection, name) and not overwrite:
                    raise ToolError("Request already exists; set overwrite to replace it")
                storage.save_request(collection, request)
            except StorageError as error:
                raise ToolError(str(error)) from error
            return f"Saved {collection} / {name}"

    return server
