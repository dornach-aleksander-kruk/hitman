import json

import pytest
from mcp import Client

from hitman.mcp_server import create_server
from hitman.models import Auth, Environment, KeyValue, Request
from hitman.storage import Storage


@pytest.fixture
def storage(tmp_path, server_url):
    storage = Storage(tmp_path)
    storage.save_environment(Environment("dev", {"base": server_url, "token": "s3cret"}))
    storage.save_request(
        "api",
        Request(
            name="List",
            url="{{base}}/users",
            headers=[KeyValue("X-Api-Key", "literal"), KeyValue("Accept", "*/*")],
            auth=Auth("bearer", token="{{token}}"),
            tests=["status == 201", "status == 500"],
        ),
    )
    return storage


async def test_reads_without_leaking_secrets(storage):
    async with Client(create_server(storage)) as client:
        tools = {tool.name for tool in (await client.list_tools()).tools}
        assert tools == {"list_requests", "list_environments", "get_request", "send_request"}

        requests = await client.call_tool("list_requests", {})
        assert "List" in requests.content[0].text
        environments = await client.call_tool("list_environments", {})
        assert "token" in environments.content[0].text
        assert "s3cret" not in environments.content[0].text

        shown = await client.call_tool("get_request", {"collection": "api", "name": "List"})
        request = json.loads(shown.content[0].text)
        assert [h["value"] for h in request["headers"]] == ["***", "*/*"]
        assert request["auth"]["token"] == "{{token}}"


async def test_sends_and_reports_errors(storage):
    async with Client(create_server(storage)) as client:
        arguments = {"collection": "api", "name": "List"}
        sent = await client.call_tool("send_request", {**arguments, "environment": "dev"})
        result = json.loads(sent.content[0].text)
        assert result["status"] == 201
        assert [t["passed"] for t in result["tests"]] == [True, False]

        failed = await client.call_tool("send_request", arguments)
        assert failed.is_error
        assert "Unresolved variables: base, token" in failed.content[0].text


async def test_write_is_opt_in_and_never_overwrites_silently(storage):
    async with Client(create_server(storage, allow_write=True)) as client:
        new = {"collection": "api", "name": "New", "url": "{{base}}/x", "tests": ["status == 201"]}
        assert not (await client.call_tool("save_request", new)).is_error
        assert storage.load_request("api", "New").tests == ["status == 201"]

        again = await client.call_tool("save_request", {**new, "url": "http://other"})
        assert again.is_error
        assert storage.load_request("api", "New").url == "{{base}}/x"

        masked = await client.call_tool("save_request", {**new, "name": "M", "bearer_token": "***"})
        assert masked.is_error
