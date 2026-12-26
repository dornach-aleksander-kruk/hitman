"""Send requests with httpx."""

from __future__ import annotations

import json
import time

import httpx

from hitman.kvtext import parse_pairs
from hitman.models import Request, Response


class RequestError(Exception):
    """The request could not be sent or no response came back."""


def build_request(client: httpx.AsyncClient, request: Request) -> httpx.Request:
    """Build an httpx request from one whose variables are already resolved."""
    url = request.url.strip()
    if not url:
        raise RequestError("URL is empty")
    if "://" not in url:
        url = f"http://{url}"

    headers = httpx.Headers([(h.key, h.value) for h in request.headers])
    if request.auth.type == "bearer":
        headers["Authorization"] = f"Bearer {request.auth.token}"

    content: bytes | None = None
    if request.body_type != "none":
        body = request.body
        if request.body_type == "form":
            pairs: list[tuple[str, str | int | float | bool | None]] = [
                (p.key, p.value) for p in parse_pairs(body, "=") if p.enabled
            ]
            body = str(httpx.QueryParams(pairs))
        content = body.encode()
        content_type = {
            "json": "application/json",
            "form": "application/x-www-form-urlencoded",
            "text": "text/plain; charset=utf-8",
        }[request.body_type]
        headers.setdefault("Content-Type", content_type)

    parsed = httpx.URL(url)
    if request.params:
        # Merge by hand: passing params= to httpx drops the query already in the URL.
        extra = [(p.key, p.value) for p in request.params]
        parsed = parsed.copy_with(params=[*parsed.params.multi_items(), *extra])

    built = client.build_request(request.method, parsed, headers=headers, content=content)
    if request.auth.type == "basic":
        auth = httpx.BasicAuth(request.auth.username, request.auth.password)
        built = next(auth.auth_flow(built))
    return built


async def send(
    request: Request,
    *,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Response:
    try:
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=True, transport=transport
        ) as client:
            built = build_request(client, request)
            started = time.perf_counter()
            response = await client.send(built)
            elapsed_ms = (time.perf_counter() - started) * 1000
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        raise RequestError(f"{type(error).__name__}: {error}") from error
    return Response(
        status=response.status_code,
        reason=response.reason_phrase,
        headers=response.headers.multi_items(),
        text=response.text,
        elapsed_ms=elapsed_ms,
        size=len(response.content),
        content_type=response.headers.get("content-type", ""),
    )


def pretty_body(response: Response) -> tuple[str, str | None]:
    """Return the body for display and its syntax-highlighting language, if known."""
    if "json" in response.content_type:
        try:
            return json.dumps(json.loads(response.text), indent=2, ensure_ascii=False), "json"
        except ValueError:
            pass
    return response.text, None
