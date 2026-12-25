from contextlib import asynccontextmanager

import httpx

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamable_http_client,
)

from app.config import settings


@asynccontextmanager
async def open_mcp_session(
    token: str,
    url: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
):

    server_url = (
        url or str(settings.mcp_server_url)
    )

    headers = {
        "Authorization": f"Bearer {token}",
    }

    async with httpx.AsyncClient(
        headers=headers,
        timeout=httpx.Timeout(
            30.0,
            read=60.0,
        ),
        transport=transport,
        follow_redirects=False,
    ) as http_client:

        async with streamable_http_client(
            server_url,
            http_client=http_client,
            terminate_on_close=False,
        ) as (
            read_stream,
            write_stream,
            _,
        ):

            async with ClientSession(
                read_stream,
                write_stream,
            ) as session:

                await session.initialize()

                yield session


async def execute_tool(
    session: ClientSession,
    tool_name: str,
    arguments: dict | None = None,
):

    result = await session.call_tool(
        tool_name,
        arguments or {},
    )

    if result.isError:

        return {
            "success": False,
            "error": [
                block.text
                for block in result.content
                if block.type == "text"
            ],
        }

    return {
        "success": True,
        "data": result.structuredContent,
    }


async def discover_tools(
    session: ClientSession,
):

    result = await session.list_tools()

    return [
        tool.model_dump(mode="json")
        for tool in result.tools
    ]