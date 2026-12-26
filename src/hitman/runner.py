"""Run a request from start to finish; shared by the UI and the MCP server."""

from __future__ import annotations

from collections.abc import Mapping

from hitman.assertions import TestResult, run_tests
from hitman.http_client import send
from hitman.models import Request, Response
from hitman.variables import resolve_request


async def run_request(
    request: Request, variables: Mapping[str, str]
) -> tuple[Response, list[TestResult]]:
    resolved = resolve_request(request, variables)
    response = await send(resolved)
    return response, run_tests(resolved.tests, response)
