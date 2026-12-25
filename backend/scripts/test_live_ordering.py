import asyncio
import json
import os
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


MCP_URL = os.getenv("TEST_MCP_URL")
TOKEN = os.getenv("TEST_MCP_TOKEN")


def display(data):
    print(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


async def call_tool(session, name, arguments):

    print("\n" + "=" * 60)
    print(f"CALLING TOOL: {name}")
    print("=" * 60)

    print("\nArguments:")
    display(arguments)

    started = time.perf_counter()

    result = await session.call_tool(
        name,
        arguments=arguments,
    )

    latency = time.perf_counter() - started

    print(f"\nLatency: {latency:.2f} seconds")

    if result.isError:
        print("\nTOOL ERROR")

        for content in result.content:
            if hasattr(content, "text"):
                print(content.text)

        raise RuntimeError(f"{name} failed")

    if result.structuredContent is not None:
        data = result.structuredContent

    else:
        text = "\n".join(
            content.text
            for content in result.content
            if hasattr(content, "text")
        )

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = text

    print("\nResponse:")
    display(data)

    return data


async def main():

    print("=" * 60)
    print("TWIGGY GENIE LIVE FUNCTIONAL TEST")
    print("=" * 60)

    if not MCP_URL or not TOKEN:
        raise ValueError(
            "Missing TEST_MCP_URL or TEST_MCP_TOKEN"
        )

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

            await session.initialize()

            print("\nMCP connection successful")

            # ======================================
            # TEST 1: USER PROFILE AND CART
            # ======================================

            print("\nTEST 1: Check authenticated cart")

            cart = await call_tool(
                session,
                "view_cart",
                {},
            )

            policy = cart["policy"]

            assert policy["diet"] == "veg", (
                "Unexpected diet"
            )

            assert "peanut" in policy["allergens"], (
                "Peanut allergy missing"
            )

            assert policy["budget"] == 500, (
                "Unexpected budget"
            )

            print("\n[PASS] User profile loaded correctly")

            # ======================================
            # TEST 2: RESTAURANT SEARCH
            # ======================================

            print("\nTEST 2: Constrained restaurant search")

            search_result = await call_tool(
                session,
                "search_restaurants",
                {
                    "city": "Bengaluru",
                    "diet": "veg",
                    "exclude_allergens": ["peanut"],
                    "budget": 299,
                    "max_price": 299,
                    "max_eta_minutes": 30,
                    "min_spice_level": 3,
                    "quantity": 1,
                    "limit": 3,
                },
            )

            print("\n[PASS] Search tool executed")

            if isinstance(search_result, dict):
                print("\nSearch response keys:")
                print(list(search_result.keys()))

            # ======================================
            # TEST 3: INSPECT TOOL SCHEMAS
            # ======================================

            print("\nTEST 3: Inspect ordering schemas")

            tools_response = await session.list_tools()

            required_schemas = [
                "get_menu",
                "add_to_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
                "set_cart_constraints",
                "update_cart_quantity",
                "swap_cart_dish",
                "clear_cart",
            ]

            tools = {
                tool.name: tool
                for tool in tools_response.tools
            }

            for name in required_schemas:

                if name not in tools:
                    raise RuntimeError(
                        f"Missing tool: {name}"
                    )

                tool = tools[name]

                print("\n" + "-" * 60)
                print(f"TOOL: {name}")
                print("-" * 60)

                schema = tool.inputSchema

                properties = schema.get(
                    "properties",
                    {},
                )

                required = schema.get(
                    "required",
                    [],
                )

                print("Parameters:")

                for field_name, field in properties.items():

                    field_type = field.get("type")

                    if not field_type:
                        field_type = field.get(
                            "anyOf",
                            "complex",
                        )

                    requirement = (
                        "REQUIRED"
                        if field_name in required
                        else "OPTIONAL"
                    )

                    print(
                        f"  {field_name}: "
                        f"{field_type} "
                        f"[{requirement}]"
                    )

            # ======================================
            # TEST 4: SEARCH MUST NOT MUTATE CART
            # ======================================

            print("\nTEST 4: Verify cart integrity")

            final_cart = await call_tool(
                session,
                "view_cart",
                {},
            )

            assert final_cart["cart_id"] == cart["cart_id"]

            assert final_cart["items"] == cart["items"]

            assert final_cart["total"] == cart["total"]

            assert final_cart["version"] == cart["version"]

            print("\n[PASS] Search did not change cart")

            elapsed = time.perf_counter() - started

            print("\n" + "=" * 60)
            print("LIVE SEARCH AND SCHEMA TEST COMPLETED")
            print("=" * 60)

            print("MCP connection: PASSED")
            print("Profile verification: PASSED")
            print("Search execution: PASSED")
            print("Schema inspection: PASSED")
            print("Cart integrity: PASSED")
            print(f"Total latency: {elapsed:.2f} seconds")

            print(
                "\nSearch result compliance still "
                "requires verification."
            )


if __name__ == "__main__":
    asyncio.run(main())