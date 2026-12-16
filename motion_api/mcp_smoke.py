"""Exercise the local MCP server without requesting GPU inference."""

import asyncio
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    headers = {"Authorization": "Bearer " + os.environ["MOTION_API_KEY"].strip()}
    async with (
        httpx.AsyncClient(headers=headers, trust_env=False, timeout=30) as client,
        streamable_http_client("http://127.0.0.1:28003/mcp", http_client=client) as (
            read,
            write,
            _,
        ),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        names = {t.name for t in (await session.list_tools()).tools}
        print("Tools:", sorted(names))
        if not {"motion_status", "generate_motion", "generate_motion_from_voice", "describe_motion"} <= names:
            raise RuntimeError("Missing motion tools")
        status = await session.call_tool("motion_status", {})
        if status.isError or not status.structuredContent:
            raise RuntimeError("motion_status failed")
        print(status.structuredContent)


if __name__ == "__main__":
    asyncio.run(main())
