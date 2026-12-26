import httpx
import pytest

from hitman.http_client import RequestError, pretty_body, send
from hitman.models import Auth, KeyValue, Request


async def capture(request: Request) -> httpx.Request:
    seen = []

    def handler(received: httpx.Request) -> httpx.Response:
        seen.append(received)
        return httpx.Response(200, json={"ok": True})

    await send(request, transport=httpx.MockTransport(handler))
    return seen[0]


async def test_params_extend_url_query():
    sent = await capture(
        Request(name="r", url="example.com/a?x=1", params=[KeyValue("y", "2"), KeyValue("y", "3")])
    )
    assert str(sent.url) == "http://example.com/a?x=1&y=2&y=3"


async def test_json_body_and_bearer():
    sent = await capture(
        Request(
            name="r",
            method="POST",
            url="http://x",
            auth=Auth("bearer", token="abc"),
            body_type="json",
            body='{"a": 1}',
        )
    )
    assert sent.headers["authorization"] == "Bearer abc"
    assert sent.headers["content-type"] == "application/json"
    assert sent.content == b'{"a": 1}'


async def test_basic_auth_and_form():
    sent = await capture(
        Request(
            name="r",
            method="POST",
            url="http://x",
            auth=Auth("basic", username="u", password="p"),
            body_type="form",
            body="a=1 2\n# b=3",
        )
    )
    assert sent.headers["authorization"] == "Basic dTpw"
    assert sent.content == b"a=1+2"


async def test_own_content_type_wins():
    sent = await capture(
        Request(
            name="r",
            method="POST",
            url="http://x",
            headers=[KeyValue("content-type", "application/vnd.api+json")],
            body_type="json",
            body="{}",
        )
    )
    assert sent.headers.get_list("content-type") == ["application/vnd.api+json"]


async def test_response_and_errors():
    transport = httpx.MockTransport(lambda _: httpx.Response(404, json={"a": 1}))
    response = await send(Request(name="r", url="http://x"), transport=transport)
    assert response.status == 404
    assert pretty_body(response) == ('{\n  "a": 1\n}', "json")

    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(RequestError, match="refused"):
        await send(Request(name="r", url="http://x"), transport=httpx.MockTransport(refuse))
    with pytest.raises(RequestError):
        await send(Request(name="r", url=""))
