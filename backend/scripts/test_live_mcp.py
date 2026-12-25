import asyncio
import json
import os
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


MCP_URL = os.getenv("TEST_MCP_URL")
TOKEN = os.getenv("TEST_MCP_TOKEN")


REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def main():
    print("=" * 60)
    print("TWIGGY GENIE LIVE MCP TEST")
    print("=" * 60)

    if not MCP_URL or not TOKEN:
        raise ValueError(
            "TEST_MCP_URL or TEST_MCP_TOKEN is missing"
        )

    print(f"\nMCP URL: {MCP_URL}")

    headers = {
        "Authorization": f"Bearer {TOKEN}"
    }

    started = time.perf_counter()

    async with streamablehttp_client(
        MCP_URL,
        headers=headers,
    ) as (read_stream, write_stream, _):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            print("\nSTEP 1: Connecting to MCP server")

            initialization = await session.initialize()

            print("Connection successful")
            print(
                "Server:",
                initialization.serverInfo.name,
            )

            print("\nSTEP 2: Discovering MCP tools")

            response = await session.list_tools()

            available_tools = {
                tool.name for tool in response.tools
            }

            for tool in response.tools:
                print(f"  [FOUND] {tool.name}")

            missing_tools = REQUIRED_TOOLS - available_tools

            if missing_tools:
                raise RuntimeError(
                    f"Missing tools: {sorted(missing_tools)}"
                )

            print("\nAll 8 mandatory MCP tools found")

            print("\nSTEP 3: Checking typed schemas")

            for tool in response.tools:
                if tool.name not in REQUIRED_TOOLS:
                    continue

                if not tool.inputSchema:
                    raise RuntimeError(
                        f"Missing input schema: {tool.name}"
                    )

                if not getattr(tool, "outputSchema", None):
                    raise RuntimeError(
                        f"Missing output schema: {tool.name}"
                    )

                print(f"  [PASS] {tool.name}")

            print("\nSTEP 4: Calling view_cart")

            cart = await session.call_tool(
                "view_cart",
                arguments={},
            )

            if cart.isError:
                raise RuntimeError(
                    f"Cart tool failed: {cart.content}"
                )

            if cart.structuredContent is not None:
                print(
                    json.dumps(
                        cart.structuredContent,
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            else:
                for content in cart.content:
                    if hasattr(content, "text"):
                        print(content.text)

            print("\nSTEP 5: Inspecting search schema")

            search_tool = next(
                tool
                for tool in response.tools
                if tool.name == "search_restaurants"
            )

            print(
                json.dumps(
                    search_tool.inputSchema,
                    indent=2,
                    ensure_ascii=False,
                )
            )

            elapsed = time.perf_counter() - started

            print("\n" + "=" * 60)
            print("LIVE MCP SMOKE TEST PASSED")
            print("=" * 60)

            print("Connection: PASSED")
            print("Authenticated request: PASSED")
            print("Mandatory tools: 8/8")
            print("Schema presence: PASSED")
            print("View cart: PASSED")
            print(f"Total latency: {elapsed:.2f} seconds")


if __name__ == "__main__":
    asyncio.run(main())