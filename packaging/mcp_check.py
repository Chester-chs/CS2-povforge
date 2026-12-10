"""Release check: the packaged povforge-cli.exe answers MCP over stdin/stdout, as Claude Code,
Codex or Cherry Studio would start it, and its tools reach the app the workflow started. With
--http it checks the app's local address too (POVFORGE_STATE names the app's folder).

    python packaging/mcp_check.py packaging/dist/PovForge/povforge-cli.exe [--http]
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp import Client
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client


def _check(tools, status, how: str) -> None:
    if len(tools) != 13:
        raise SystemExit(f"{how}: {len(tools)} tools instead of 13: {[t.name for t in tools]}")
    if status.is_error:
        raise SystemExit(f"{how}: povforge_status failed: {status.content[0].text}")
    print(f"MCP over {how} OK: {len(tools)} tools, the app answers as {json.loads(status.content[0].text)['version']}")


async def over_stdio(exe: str) -> None:
    params = StdioServerParameters(command=exe, args=["mcp"], env=dict(os.environ))
    async with Client(params) as client:
        _check((await client.list_tools()).tools, await client.call_tool("povforge_status", {}), "stdio")


async def over_http(state: Path) -> None:
    port = json.loads((state / "app.json").read_text(encoding="utf-8")).get("agent_http_port", 18765)
    deadline = time.monotonic() + 30
    while not (state / "agent-http.json").exists():
        if time.monotonic() > deadline:
            raise SystemExit("the app made no token for its local address")
        await asyncio.sleep(0.5)
    token = json.loads((state / "agent-http.json").read_text(encoding="utf-8"))["token"]
    url = f"http://127.0.0.1:{port}/mcp"
    while True:
        try:
            async with create_mcp_http_client(headers={"Authorization": f"Bearer {token}"}) as http:
                async with streamable_http_client(url, http_client=http) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        _check((await session.list_tools()).tools, await session.call_tool("povforge_status", {}),
                               f"http {url}")
                        return
        except Exception:
            if time.monotonic() > deadline:
                raise
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(over_stdio(sys.argv[1]))
    if "--http" in sys.argv[2:]:
        asyncio.run(over_http(Path(os.environ["POVFORGE_STATE"]) / "povforge"))
