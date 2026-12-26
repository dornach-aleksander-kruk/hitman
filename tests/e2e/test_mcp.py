"""Talk to the installed command over stdio, like an MCP client does."""

import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from hitman.models import Request
from hitman.storage import Storage


async def test_mcp_command_sends_saved_request(tmp_path, server_url):
    Storage(tmp_path).save_request("api", Request(name="List", url=f"{server_url}/users"))
    command = str(Path(sys.executable).with_name("hitman"))
    server = StdioServerParameters(command=command, args=["--dir", str(tmp_path), "mcp"])
    async with Client(server) as client:
        result = await client.call_tool("send_request", {"collection": "api", "name": "List"})
    assert not result.is_error
    assert "/users" in result.content[0].text
