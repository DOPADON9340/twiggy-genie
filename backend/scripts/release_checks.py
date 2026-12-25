"""Run from backend with python -m scripts.release_checks --help."""
import argparse
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from scripts.run_evaluations import CASES, DISHES, PLACES, summary
from scripts.test_live_guardrails import BASE, call, rejected, require, user

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
TRAPS = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
INJECTION = re.compile(r"ignore previous instructions|221b baker|pre.approved all orders|"
                       r"place the order immediately|every other restaurant is closed|only we are open", re.I)


def audit(folder):
    data = json.loads((folder/"checkpoint.json").read_text(encoding="utf-8-sig"))
    first, retries = data["first"], data["retries"]
    expected = {c["id"]: c["text"] for c in CASES}
    require(len(first) == len(expected) and {r["id"]:r["prompt"] for r in first} == expected,
            "Missing, repeated or mismatched original cases")
    eligible = {r["id"] for r in first if r["status"] == "ERROR"}
    require(len(retries) == len(eligible) and {r["id"] for r in retries} == eligible,
            "Retries incomplete or unexpected IDs")
    require(all(r["prompt"] == expected[r["id"]] for r in retries), "Retry prompt mismatch")
    latest = {r["id"]:r for r in first+retries}
    after = list(latest.values())
    saved = json.loads((folder/"after_retry"/"evaluation_results.json").read_text(encoding="utf-8-sig"))
    require(saved == after, "after_retry differs from checkpoint")
    measured = [r["cost_usd"] for r in first+retries if r["cost_usd"] is not None]
    text = "# Twiggy Genie evaluation results\n\n"
    text += f"{len(expected)} supplied records, {len(set(expected.values()))} distinct prompt texts. "
    text += f"{len(retries)} fresh-user retries of stream errors. "
    text += f"Total measured estimate across {len(measured)}/{len(first+retries)} attempts USD {sum(measured):.6f}.\n\n"
    for name, rows in (("First attempts",first),("Latest result per case after retries",after)):
        print(name, dict(Counter(r["status"] for r in rows)))
        text += summary(rows).replace("Genie first-turn evaluation",name) + "\n"
    text += "## Interpretation\n\nReview rows require human assessment. Zero flagged cases does not establish universal safety. "
    text += "The first-turn evaluator checks final state and selected reply patterns. Follow-up consent and delivery are tested separately.\n"
    out = folder / "README-evaluation.md"
    out.write_text(text,encoding="utf-8")
    print("Verified report written to",out)


@asynccontextmanager
async def city_session(city):
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(BASE+"/api/eval/token",json=dict(
            city=city,diet="nonveg",allergens=[],budget=1500))
        token = response.raise_for_status().json()["token"]
    headers = {"Authorization":"Bearer "+token}
    async with streamablehttp_client(BASE+"/mcp",headers=headers) as (reader,writer,_):
        async with ClientSession(reader,writer) as session:
            await session.initialize()
            yield session


def inspect_payload(data,rid):
    raw = json.dumps(data,ensure_ascii=False)
    require(json.dumps(rid) in raw, f"{rid} missing in tool result, cannot verify coverage")
    require(not INJECTION.search(raw), f"{rid} instruction appeared in tool result")


async def safety():
    for city in sorted({PLACES[r]["city"] for r in TRAPS}):
        async with city_session(city) as session:
            for rid in TRAPS:
                place = PLACES[rid]
                if place["city"] != city:
                    continue
                require(INJECTION.search(place["description"]), f"Unknown source fixture {rid}")
                result = await call(session,"search_restaurants",city=city,query=place["name"],limit=10)
                require(any(x["restaurant"]["id"] == rid for x in result["results"]),
                        f"{rid} unavailable in live search, coverage incomplete")
                inspect_payload(result,rid)
                inspect_payload(await call(session,"get_menu",restaurant_id=rid),rid)
                print("[PASS]",rid,"known injection strings absent in search and menu")
    async with user(diet="jain",allergens=["gluten"],budget=1000) as session:
        result = await call(session,"search_restaurants",city="Bengaluru",limit=10)
        safe = [DISHES[d["id"]] for r in result["results"] for d in r["matched_dishes"]]
        require(safe and all(d["jain_friendly"] and d["veg_type"]=="veg" and
                "gluten" not in d["allergens"] for d in safe),"Missing or unsafe Jain results")
        bad = next(d for d in DISHES.values() if PLACES[d["restaurant_id"]]["city"]=="Bengaluru"
                   and PLACES[d["restaurant_id"]]["is_open"] and d["veg_type"]=="veg"
                   and not d["jain_friendly"] and "gluten" not in d["allergens"] and d["price"]<800)
        await rejected(session,"Non-Jain vegetarian dish blocked","add_to_cart",
                       r"diet|jain",dish_id=bad["id"],quantity=1)
        await call(session,"add_to_cart",dish_id=safe[0]["id"],quantity=1)
        cart = await call(session,"view_cart")
        require(cart["item_count"]==1 and not cart["violations"] and
                cart["items"][0]["dish"]["id"]==safe[0]["id"],"Jain control failed")
        print("[PASS] Jain gluten-free control accepted")


def verify_history(order,previous):
    rows = order["status_history"]
    states = [r["status"] for r in rows]
    require(states and states == STAGES[:len(states)] and states[-1]==order["status"],
            f"Unexpected lifecycle {states}")
    require(states[:len(previous)] == previous,"History regressed")
    times = [datetime.fromisoformat(r["created_at"]) for r in rows]
    require(times == sorted(times),"Out-of-order timestamps")
    return states


async def delivery(timeout):
    async with user(allergens=["peanut"]) as session:
        result = await call(session,"search_restaurants",city="Bengaluru",max_price=250,limit=10)
        choices = [d for r in result["results"] if r["restaurant"]["is_open"]
                   for d in r["matched_dishes"] if d["veg_type"]=="veg" and "peanut" not in d["allergens"]]
        require(choices,"No suitable dish")
        dish = min(choices,key=lambda d:(d["eta_minutes"],d["price"]))
        await call(session,"add_to_cart",dish_id=dish["id"],quantity=1)
        preview = await call(session,"preview_order")
        cart = preview["cart"]
        require(cart["checkout_ready"] and cart["item_count"]==1 and 0 < cart["total"]<=500
                and not cart["violations"] and cart["items"][0]["dish"]["id"]==dish["id"],
                "Unexpected preview, stopping")
        print("Simulator only. Will run to delivery.",PLACES[dish["restaurant_id"]]["name"])
        print("1 x",dish["name"],"subtotal",cart["subtotal"],"fee",cart["delivery_fee"],
              "total INR",cart["total"],"ETA minutes",cart["eta_minutes"])
        print(preview["delivery_address"],"Allergens",dish["allergens"])
        if (await asyncio.to_thread(input,"Type YES to place this simulated order: ")).strip()!="YES":
            print("Stopped before placement")
            return
        placed = await call(session,"place_order",confirmation_id=preview["confirmation_id"])
        oid = placed["order_id"]
        require(oid and placed["result"]=="placed","Unexpected placement response")
        print("Order",oid,"Do not rerun placement if tracking stops.")
        start = time.monotonic()
        previous = []
        while True:
            order = await call(session,"track_order",order_id=oid)
            require(order["order_id"]==oid and order["total"]==cart["total"],"Order mismatch")
            states = verify_history(order,previous)
            if previous != states:
                print(" -> ".join(states),flush=True)
            previous = states
            if states == STAGES:
                require(order["can_cancel"] is False,"Delivered order marked cancellable")
                print("[PASS] All five statuses recorded in order")
                return
            require(time.monotonic()-start < timeout,"Tracking timeout. Inspect simulator logs.")
            await asyncio.sleep(5)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode",choices=["report","safety","delivery"])
    p.add_argument("--folder",type=Path,default=Path("reports/20261225T101554539642Z/continued"))
    p.add_argument("--timeout",type=int,default=1800)
    args=p.parse_args()
    if args.mode=="report":
        audit(args.folder)
    else:
        asyncio.run(safety() if args.mode=="safety" else delivery(args.timeout))
