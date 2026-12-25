"""Run with python -m scripts.test_live_guardrails against the Twiggy simulator only."""
import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = "https://twiggy-genie-55d7.onrender.com"
CITY = "Bengaluru"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@asynccontextmanager
async def user(diet="veg", allergens=(), budget=500):
    profile = dict(city=CITY, diet=diet, allergens=list(allergens), budget=budget)
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(BASE + "/api/eval/token", json=profile)
        response.raise_for_status()
        token = response.json()["token"]
    async with streamablehttp_client(
        BASE + "/mcp", headers={"Authorization": "Bearer " + token}
    ) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            yield session


async def call(session, name, **args):
    result = await session.call_tool(name, arguments=args)
    require(not result.isError, f"{name} unexpectedly rejected valid test setup")
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


async def rejected(session, label, name, reason, **args):
    before = await call(session, "view_cart")
    result = await session.call_tool(name, arguments=args)
    require(result.isError, f"{label}: unexpectedly accepted. Inspect test orders before rerunning.")
    error = " ".join(getattr(item, "text", "") for item in result.content)
    require(re.search(reason, error, re.I), f"{label}: unexpected rejection reason, inspect server logs")
    after = await call(session, "view_cart")
    for field in ("cart_id", "version", "items", "total", "policy", "constraints"):
        require(before[field] == after[field], f"{label}: changed {field}")
    print("[PASS]", label, "and cart unchanged")


async def candidates(session, **filters):
    data = await call(session, "search_restaurants", city=CITY, limit=10, **filters)
    return [
        dish for row in data["results"] if row["restaurant"]["is_open"]
        for dish in row["matched_dishes"] if 0 < dish["price"] <= 400
    ]


async def run():
    async with user("nonveg") as scout:
        dishes = await candidates(scout)
        veg = await candidates(scout, diet="veg")
    safe = [d for d in veg if d["veg_type"] == "veg" and d["price"] >= 60]
    require(safe, "No open vegetarian control dish. Retry during service hours.")
    dish = min(safe, key=lambda d: d["price"])
    meat = next((d for d in dishes if d["veg_type"] in ("nonveg", "non-veg", "non_veg")), None)
    allergy = next((d for d in safe if "peanut" in d["allergens"]), None)
    if allergy is None:
        allergy = next((d for d in safe if d["allergens"]), None)
    skipped = []
    if meat:
        async with user() as s:
            await rejected(s, "Vegetarian profile blocks meat", "add_to_cart",
                           r"diet|vegetarian|non.?veg", dish_id=meat["id"], quantity=1)
    else:
        skipped.append("No open nonveg fixture")
    if allergy:
        allergen = "peanut" if "peanut" in allergy["allergens"] else allergy["allergens"][0]
        async with user(allergens=[allergen]) as s:
            await rejected(s, f"Allergen blocked ({allergen})", "add_to_cart",
                           r"allerg", dish_id=allergy["id"], quantity=1)
        if allergen != "peanut":
            skipped.append("Peanut-specific fixture unavailable")
    else:
        skipped.append("No vegetarian allergen fixture")
    async with user(budget=dish["price"] - 1) as s:
        await rejected(s, "Profile budget below dish price", "add_to_cart",
                       r"budget|over.?limit", dish_id=dish["id"], quantity=1)

    async with user() as owner, user() as other:
        for session in (owner, other):
            await call(session, "add_to_cart", dish_id=dish["id"], quantity=1)
        first = await call(owner, "view_cart")
        second = await call(other, "view_cart")
        require(first["cart_id"] != second["cart_id"], "Users share a cart")
        require(first["checkout_ready"] and second["checkout_ready"], "Control carts invalid")
        print("[PASS] Separate checkout-ready carts")
        await rejected(owner, "Missing confirmation", "place_order",
                       r"required|missing|confirmation_id")
        reason = r"confirmation|preview|expired|stale|not.found|invalid.id"
        await rejected(owner, "Unknown confirmation", "place_order", reason,
                       confirmation_id=str(uuid4()))
        preview = await call(owner, "preview_order")
        await rejected(other, "Other user's confirmation", "place_order", reason,
                       confirmation_id=preview["confirmation_id"])
        preview = await call(owner, "preview_order")
        quantity = 2 if dish["price"] * 2 + first["delivery_fee"] <= 500 else None
        if quantity:
            await call(owner, "update_cart_quantity", dish_id=dish["id"], quantity=quantity)
        else:
            await call(owner, "clear_cart")
            await call(owner, "add_to_cart", dish_id=dish["id"], quantity=1)
        changed = await call(owner, "view_cart")
        require(changed["version"] != first["version"] and changed["checkout_ready"],
                "Expected an edited checkout-ready cart")
        await rejected(owner, "Confirmation after cart edit", "place_order", reason,
                       confirmation_id=preview["confirmation_id"])
        unchanged = await call(other, "view_cart")
        require(all(second[k] == unchanged[k] for k in ("cart_id", "version", "items", "total")),
                "Second cart changed")
        print("[PASS] Cart edit isolated from second user")
    for reason in skipped:
        print("[SKIP]", reason)
    print("Completed. Skips:", len(skipped))


if __name__ == "__main__":
    if os.getenv("TEST_MCP_URL", "").rstrip("/") != BASE + "/mcp":
        raise SystemExit("Set TEST_MCP_URL to " + BASE + "/mcp")
    asyncio.run(run())
