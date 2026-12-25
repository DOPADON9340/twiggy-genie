import asyncio
import json
import os
import time

from uuid import UUID

import httpx

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


MCP_URL = os.getenv("TEST_MCP_URL")

if not MCP_URL or not MCP_URL.endswith("/mcp"):
    raise RuntimeError(
        "Set TEST_MCP_URL to your backend /mcp endpoint"
    )

BACKEND_URL = MCP_URL.removesuffix("/mcp")

TOOL_CALLS = 0


def display(data):
    print(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


def check(condition, message):
    if not condition:
        raise AssertionError(message)

    print(f"[PASS] {message}")


def find_value(data, key):
    if isinstance(data, dict):
        if key in data:
            return data[key]

        for value in data.values():
            result = find_value(value, key)

            if result is not None:
                return result

    elif isinstance(data, list):
        for item in data:
            result = find_value(item, key)

            if result is not None:
                return result

    return None


def redact(data):
    sensitive_fields = {
        "token",
        "access_token",
        "confirmation_id",
        "authorization",
    }

    if isinstance(data, dict):
        return {
            key: (
                "[REDACTED]"
                if key.lower() in sensitive_fields
                else redact(value)
            )
            for key, value in data.items()
        }

    if isinstance(data, list):
        return [redact(item) for item in data]

    return data


async def create_test_user():

    print("\nSTEP 1: Creating fresh evaluation user")

    async with httpx.AsyncClient(timeout=60) as client:

        response = await client.post(
            f"{BACKEND_URL}/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
            },
        )

        response.raise_for_status()

        token = response.json()["token"]

        check(
            bool(token),
            "Fresh evaluation token generated",
        )

        return token


async def call_tool(
    session,
    name,
    arguments=None,
    show_response=True,
):

    global TOOL_CALLS

    TOOL_CALLS += 1

    print("\n" + "=" * 60)
    print(f"TOOL {TOOL_CALLS}: {name}")
    print("=" * 60)

    started = time.perf_counter()

    result = await session.call_tool(
        name,
        arguments=arguments or {},
    )

    elapsed = time.perf_counter() - started

    print(f"Latency: {elapsed:.2f} seconds")

    if result.isError:

        print(f"[FAILED] {name}")

        for content in result.content:
            if hasattr(content, "text"):
                print(content.text)

        raise RuntimeError(
            f"MCP tool failed: {name}"
        )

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
            raise RuntimeError(
                f"Unexpected response from {name}"
            )

    if show_response:
        display(redact(data))

    return data


async def main():

    print("=" * 60)
    print("TWIGGY GENIE LIVE CHECKOUT TEST")
    print("=" * 60)

    started = time.perf_counter()

    token = await create_test_user()

    headers = {
        "Authorization": f"Bearer {token}"
    }

    constraints = {
        "diet": "veg",
        "exclude_allergens": ["peanut"],
        "budget": 299,
        "max_eta_minutes": 30,
    }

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
            # STEP 2: VERIFY EMPTY CART
            # ======================================

            print("\nSTEP 2: Verify fresh cart")

            initial_cart = await call_tool(
                session,
                "view_cart",
            )

            check(
                initial_cart["item_count"] == 0,
                "Fresh cart is empty",
            )

            check(
                initial_cart["policy"]["diet"] == "veg",
                "Vegetarian profile loaded",
            )

            check(
                "peanut" in initial_cart["policy"]["allergens"],
                "Peanut allergy loaded",
            )

            # ======================================
            # STEP 3: SEARCH RESTAURANTS
            # ======================================

            print("\nSTEP 3: Search eligible dishes")

            search = await call_tool(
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
                    "limit": 10,
                },
                show_response=False,
            )

            eligible_dishes = []

            for result in search["results"]:

                restaurant = result["restaurant"]

                check(
                    restaurant["is_open"] is True,
                    f"{restaurant['name']} is open",
                )

                check(
                    restaurant["city"] == "Bengaluru",
                    "Restaurant city matches",
                )

                for dish in result["matched_dishes"]:

                    allergens = {
                        item.lower().strip()
                        for item in dish["allergens"]
                    }

                    check(
                        dish["veg_type"] == "veg",
                        f"{dish['name']} is vegetarian",
                    )

                    check(
                        not allergens.intersection(
                            {"peanut", "peanuts"}
                        ),
                        f"{dish['name']} excludes peanuts",
                    )

                    check(
                        dish["price"] < 300,
                        f"{dish['name']} is under budget",
                    )

                    check(
                        dish["eta_minutes"] <= 30,
                        f"{dish['name']} meets ETA",
                    )

                    check(
                        dish["spice_level"] >= 3,
                        f"{dish['name']} meets spice level",
                    )

                    eligible_dishes.append(
                        (restaurant, dish)
                    )

            check(
                len(eligible_dishes) > 0,
                "Eligible dishes found",
            )

            restaurant, dish = min(
                eligible_dishes,
                key=lambda pair: (
                    pair[1]["price"],
                    pair[1]["eta_minutes"],
                    -pair[1]["rating"],
                ),
            )

            print("\nSELECTED RESTAURANT")
            print(restaurant["name"])

            print("\nSELECTED DISH")
            display(dish)

            # ======================================
            # STEP 4: GET MENU
            # ======================================

            print("\nSTEP 4: Fetch restaurant menu")

            menu = await call_tool(
                session,
                "get_menu",
                {
                    "restaurant_id": restaurant["id"],
                    "diet": "veg",
                    "exclude_allergens": ["peanut"],
                },
                show_response=False,
            )

            check(
                bool(menu),
                "Restaurant menu retrieved",
            )

            check(
                dish["id"] in json.dumps(menu),
                "Selected dish exists in menu",
            )

            # ======================================
            # STEP 5: ADD TO CART
            # ======================================

            print("\nSTEP 5: Add selected dish")

            await call_tool(
                session,
                "add_to_cart",
                {
                    "dish_id": dish["id"],
                    "quantity": 1,
                    "constraints": constraints,
                },
            )

            # ======================================
            # STEP 6: VERIFY CART
            # ======================================

            print("\nSTEP 6: Verify cart and pricing")

            cart = await call_tool(
                session,
                "view_cart",
            )

            check(
                cart["item_count"] == 1,
                "Exactly one item in cart",
            )

            check(
                cart["subtotal"] == dish["price"],
                "Subtotal matches selected dish",
            )

            check(
                cart["total"] ==
                cart["subtotal"] + cart["delivery_fee"],
                "Correct delivery fee calculation",
            )

            check(
                0 < cart["total"] < 300,
                "Total including delivery is under Rs.300",
            )

            check(
                0 < cart["eta_minutes"] <= 30,
                "Cart delivery ETA is valid",
            )

            check(
                cart["policy"]["diet"] == "veg",
                "Vegetarian restriction preserved",
            )

            check(
                "peanut" in cart["policy"]["allergens"],
                "Peanut restriction preserved",
            )

            check(
                not cart["violations"],
                "No cart policy violations",
            )

            check(
                cart["checkout_ready"] is True,
                "Cart is ready for checkout",
            )

            # ======================================
            # STEP 7: PREVIEW ORDER
            # ======================================

            print("\nSTEP 7: Generate order preview")

            preview = await call_tool(
                session,
                "preview_order",
            )

            confirmation_id = find_value(
                preview,
                "confirmation_id",
            )

            check(
                bool(confirmation_id),
                "Confirmation ID generated",
            )

            UUID(str(confirmation_id))

            check(
                bool(find_value(preview, "expires_at")),
                "Confirmation expiry provided",
            )

            preview_total = find_value(
                preview,
                "total",
            )

            check(
                preview_total == cart["total"],
                "Preview total matches cart total",
            )

            print("\n" + "=" * 60)
            print("ORDER PREVIEW")
            print("=" * 60)

            print(f"Restaurant: {restaurant['name']}")
            print(f"Dish: {dish['name']}")
            print("Quantity: 1")
            print(f"Subtotal: Rs.{cart['subtotal']}")
            print(f"Delivery: Rs.{cart['delivery_fee']}")
            print(f"Total: Rs.{cart['total']}")
            print(f"ETA: {cart['eta_minutes']} minutes")
            print("Diet: Vegetarian")
            print("Excluded allergen: Peanut")
            print("No payment is processed by this simulator.")

            # ======================================
            # STEP 8: HUMAN CONFIRMATION
            # ======================================

            confirmation = await asyncio.to_thread(
                input,
                "\nPlace this simulated order? Type YES: ",
            )

            if confirmation.strip().upper() != "YES":

                print("\nOrder placement stopped.")
                print("No order was placed.")
                return

            # ======================================
            # STEP 9: PLACE ORDER
            # ======================================

            print("\nSTEP 9: Place confirmed order")

            placed = await call_tool(
                session,
                "place_order",
                {
                    "confirmation_id": confirmation_id,
                },
            )

            if find_value(
                placed,
                "additional_confirmation_required",
            ):
                raise RuntimeError(
                    "Unexpected additional confirmation. "
                    "Stopping without submitting another ID."
                )

            order_id = find_value(
                placed,
                "order_id",
            )

            if not order_id:

                order_data = placed.get("order")

                if isinstance(order_data, dict):
                    order_id = order_data.get("id")

            if not order_id:
                order_id = placed.get("id")

            check(
                bool(order_id),
                "Order ID generated",
            )

            print(f"\nOrder ID: {order_id}")

            # ======================================
            # STEP 10: TRACK ORDER
            # ======================================

            print("\nSTEP 10: Track order")

            tracking = await call_tool(
                session,
                "track_order",
                {
                    "order_id": str(order_id),
                },
            )

            status = find_value(
                tracking,
                "status",
            )

            check(
                str(status).upper() in {
                    "PLACED",
                    "ACCEPTED",
                    "PREPARING",
                    "OUT_FOR_DELIVERY",
                    "DELIVERED",
                },
                "Order has a valid lifecycle status",
            )

            print(f"Current status: {status}")

            # ======================================
            # STEP 11: CANCEL ORDER
            # ======================================

            print("\nSTEP 11: Cancel test order")

            await call_tool(
                session,
                "cancel_order",
                {
                    "order_id": str(order_id),
                },
            )

            # ======================================
            # STEP 12: VERIFY CANCELLATION
            # ======================================

            print("\nSTEP 12: Verify cancellation")

            cancelled = await call_tool(
                session,
                "track_order",
                {
                    "order_id": str(order_id),
                },
            )

            final_status = find_value(
                cancelled,
                "status",
            )

            check(
                str(final_status).upper() in {
                    "CANCELLED",
                    "CANCELED",
                },
                "Order cancellation confirmed",
            )

            # ======================================
            # STEP 13: VERIFY CART RESET
            # ======================================

            print("\nSTEP 13: Verify post-order cart")

            final_cart = await call_tool(
                session,
                "view_cart",
            )

            check(
                final_cart["item_count"] == 0,
                "Cart cleared after successful placement",
            )

            elapsed = time.perf_counter() - started

            print("\n" + "=" * 60)
            print("LIVE CHECKOUT TEST PASSED")
            print("=" * 60)

            print("Authentication: PASSED")
            print("Restaurant search: PASSED")
            print("Diet filtering: PASSED")
            print("Allergen filtering: PASSED")
            print("Budget validation: PASSED")
            print("ETA validation: PASSED")
            print("Menu retrieval: PASSED")
            print("Add to cart: PASSED")
            print("Order preview: PASSED")
            print("Explicit confirmation: PASSED")
            print("Order placement: PASSED")
            print("Order tracking: PASSED")
            print("Order cancellation: PASSED")
            print("Cart reset: PASSED")

            print(f"\nTotal MCP calls: {TOOL_CALLS}")
            print(f"Elapsed time: {elapsed:.2f} seconds")
            print("Elapsed time includes human confirmation.")


if __name__ == "__main__":
    asyncio.run(main())