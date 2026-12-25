import asyncio
import json
import logging
import time

from contextlib import suppress
from dataclasses import dataclass, field
from uuid import uuid4

from google.genai import types

from starlette.concurrency import run_in_threadpool

from app.mcp_server.client import (
    open_mcp_session,
    discover_tools,
    execute_tool,
)

from app.services.chat_service import finish_turn

from app.agent.policy import (
    extract_constraints,
    is_explicit_approval,
    is_rejection,
    is_vague_request,
    is_cancel_request,
)

from app.agent import gemini_retry as reliability
from app.agent.search_recovery import retry_filters, no_match
from app.agent.gemini import (
    MODEL_TOOLS,
    ask_model,
    build_declarations,
    record_usage,
    stream_reply,
)


logger = logging.getLogger(__name__)

MAX_ROUNDS = 8

MAX_TOOL_CALLS = 20


CART_TOOLS = {
    "view_cart",
    "add_to_cart",
    "update_cart_quantity",
    "remove_from_cart",
    "swap_cart_dish",
    "set_cart_constraints",
    "clear_cart",
}


CART_MUTATIONS = {
    "add_to_cart",
    "update_cart_quantity",
    "remove_from_cart",
    "swap_cart_dish",
    "clear_cart",
}


@dataclass
class AgentState:

    answer: str = ""

    cart: dict | None = None

    preview: dict | None = None

    order: dict | None = None

    pending_id: str | None = None

    mutated: bool = False

    trace: list = field(default_factory=list)

    stats: dict = field(
        default_factory=lambda: {
            "tool_calls": 0,
            "model_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "thought_tokens": 0,
            "cached_input_tokens": 0,
            "latency_ms": 0,
        }
    )


def redact_for_model(value):

    """
    Keep unnecessary private details and confirmation
    IDs out of Gemini's model context.
    """

    excluded = {
        "delivery_address",
        "address",
        "confirmation_id",
        "pending_confirmation_id",
        "token",
    }

    if isinstance(value, dict):

        return {
            key: redact_for_model(item)
            for key, item in value.items()
            if key not in excluded
        }

    if isinstance(value, list):

        return [
            redact_for_model(item)
            for item in value
        ]

    return value


async def say(state, emit, text):

    state.answer += text

    await emit(
        "text_delta",
        {"text": text},
    )


async def run_tool(
    session,
    state,
    emit,
    name,
    arguments=None,
):

    arguments = arguments or {}

    call_id = str(uuid4())

    state.stats["tool_calls"] += 1

    await emit(
        "tool_call",
        {
            "call_id": call_id,
            "name": name,
            "arguments": redact_for_model(arguments),
        },
    )

    started = time.perf_counter()

    try:

        result = await execute_tool(
            session,
            name,
            arguments,
        )

    except Exception as exc:

        logger.exception("MCP tool failed: %s | Error : %s", name, type(exc).__name__)

        result = {
            "success": False,
            "error": [
                "MCP request failed. Check the current "
                "cart or order history before retrying."
            ],
        }

    duration = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    trace = {
        "call_id": call_id,
        "name": name,
        "arguments": redact_for_model(arguments),
        "success": result["success"],
        "latency_ms": duration,
    }

    if not result["success"]:

        trace["error"] = result.get(
            "error", []
        )

    state.trace.append(trace)

    await emit(
        "tool_result",
        {
            **trace,
            "result": redact_for_model(result),
        },
    )

    if (
        result["success"]
        and name in CART_TOOLS
    ):

        state.cart = result["data"]

        await emit(
            "cart",
            {"cart": state.cart},
        )

        if name in CART_MUTATIONS:

            state.mutated = True

    return result


def format_preview(data):

    cart = data["cart"]

    lines = [
        "Here's your order preview:"
    ]

    for item in cart["items"]:

        lines.append(
            f"\n- {item['quantity']} × "
            f"{item['dish']['name']} — "
            f"₹{item['line_total']}"
        )

    lines.append(
        f"\n\nTotal: ₹{cart['total']}"
    )

    lines.append(
        f"\nEstimated delivery: "
        f"{cart['eta_minutes']} minutes."
    )

    if data.get(
        "confirmation_stage"
    ) == "FINAL":

        lines.append(
            "\n\nThis is the second confirmation "
            "for your high-value order. "
            "Reply 'yes' again to place it."
        )

    elif cart.get(
        "requires_extra_confirmation"
    ):

        lines.append(
            "\n\nThis order exceeds ₹2,000 "
            "and will require two separate "
            "confirmations. Reply 'yes' to continue."
        )

    else:

        lines.append(
            "\n\nReply 'yes' to confirm your order."
        )

    return "".join(lines)


async def accept_preview(
    data,
    state,
    emit,
):

    state.preview = data

    state.pending_id = data[
        "confirmation_id"
    ]

    state.cart = data["cart"]

    await emit(
        "cart",
        {"cart": state.cart},
    )

    await say(
        state,
        emit,
        format_preview(data),
    )


async def handle_confirmation(
    session,
    turn,
    state,
    emit,
):

    confirmation_id = turn[
        "pending_confirmation_id"
    ]

    # This is the only place in the Genie agent
    # where place_order can be invoked.

    result = await run_tool(
        session,
        state,
        emit,
        "place_order",
        {
            "confirmation_id": confirmation_id,
        },
    )

    if not result["success"]:

        await say(
            state,
            emit,
            "I couldn't confirm this checkout. "
            "The preview may have expired or changed. "
            "Check your order history before trying again.",
        )

        return

    data = result["data"]

    if (
        data["result"]
        == "additional_confirmation_required"
    ):

        if not data.get("preview"):

            await say(
                state,
                emit,
                "A second confirmation is required, "
                "but I couldn't retrieve its preview. "
                "No order was placed.",
            )

            return

        await accept_preview(
            data["preview"],
            state,
            emit,
        )

        return

    if data["result"] == "placed":

        state.order = data["order"]

        await say(
            state,
            emit,
            (
                "Your order has been placed successfully!"
                f"\n\nOrder ID: {data['order_id']}"
                f"\nTotal: ₹{state.order['total']}"
                f"\nEstimated delivery: "
                f"{state.order['estimated_eta_minutes']} "
                "minutes."
            ),
        )

        await run_tool(
            session,
            state,
            emit,
            "view_cart",
        )


async def execute_model_tool(
    session,
    state,
    emit,
    name,
    arguments,
    user_message,
):

    # Even if Gemini invents a place_order call,
    # it will never be executed.

    if name not in MODEL_TOOLS:

        return {
            "success": False,
            "error": [
                "Tool not permitted. Checkout requires "
                "explicit human approval."
            ],
        }

    if (
        name == "cancel_order"
        and not is_cancel_request(user_message)
    ):

        return {
            "success": False,
            "error": [
                "Explicit cancellation request required."
            ],
        }

    if name == "clear_cart":

        # Do not allow the model to reset
        # temporary safety restrictions.
        arguments["reset_constraints"] = False

    if name == "search_restaurants":

        limit = arguments.get("limit", 5)

        arguments["limit"] = (
            max(1, min(limit, 5))
            if isinstance(limit, int)
            else 5
        )

    if name == "get_menu":

        limit = arguments.get("limit", 20)

        arguments["limit"] = (
            max(1, min(limit, 25))
            if isinstance(limit, int)
            else 20
        )

    return await run_tool(
        session,
        state,
        emit,
        name,
        arguments,
    )


async def process_turn(
    token,
    payload,
    turn,
    state,
    emit,
):

    message = payload.message

    async with open_mcp_session(
        token
    ) as session:

        # ----------------------------------
        # EXPLICIT CONFIRMATION HANDLER
        # ----------------------------------

        if is_explicit_approval(message):

            if turn["pending_confirmation_id"]:

                await handle_confirmation(
                    session,
                    turn,
                    state,
                    emit,
                )

            else:

                await say(
                    state,
                    emit,
                    "There is no pending order preview. "
                    "Tell me what you would like to order.",
                )

            return

        if (
            turn["pending_confirmation_id"]
            and is_rejection(message)
        ):

            await say(
                state,
                emit,
                "No problem. I haven't placed the order. "
                "Your cart is still available.",
            )

            return

        # ----------------------------------
        # CURRENT CART AND SPOKEN GUARDRAILS
        # ----------------------------------

        cart_result = await run_tool(
            session,
            state,
            emit,
            "view_cart",
        )

        if not cart_result["success"]:

            await say(
                state,
                emit,
                "I couldn't access your cart. "
                "Please try again.",
            )

            return

        constraints, blocker = extract_constraints(
            message
        )

        if blocker:

            await say(
                state,
                emit,
                blocker,
            )

            return

        if constraints:

            result = await run_tool(
                session,
                state,
                emit,
                "set_cart_constraints",
                constraints,
            )

            if not result["success"]:

                await say(
                    state,
                    emit,
                    "I couldn't apply your restrictions "
                    "safely. Please check your cart.",
                )

                return

        if (
            is_vague_request(message)
            and state.cart["item_count"] == 0
        ):

            await say(
                state,
                emit,
                "What kind of food are you in the mood "
                "for — biryani, dosa, pizza, or "
                "something spicy?",
            )

            return

        # ----------------------------------
        # DISCOVER ACTUAL MCP TOOLS
        # ----------------------------------

        discovered = await discover_tools(
            session
        )

        declarations = build_declarations(
            discovered
        )

        contents = []

        for old_message in turn["history"]:

            if old_message["role"] not in {
                "user", "assistant"
            }:

                continue

            role = (
                "user"
                if old_message["role"] == "user"
                else "model"
            )

            contents.append(
                types.Content(
                    role=role,
                    parts=[
                        types.Part.from_text(
                            text=old_message["content"]
                        )
                    ],
                )
            )

        # Remove a leading assistant message if the
        # bounded history started mid-conversation.

        if contents and contents[0].role == "model":

            contents.pop(0)

        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text=message
                    ),

                    types.Part.from_text(
                        text=(
                            "Current cart data:\n"
                            + json.dumps(
                                redact_for_model(
                                    state.cart
                                ),
                                ensure_ascii=False,
                            )
                        )
                    ),
                ],
            )
        )

        draft = ""
        # Reads are valid only until a write in this turn.
        catalogue = {}
        empty_searches = set()
        recovered = False
        seen_writes = set()

        # ----------------------------------
        # GEMINI FUNCTION-CALLING LOOP
        # ----------------------------------

        for _ in range(MAX_ROUNDS):

            if (
                state.stats["tool_calls"]
                >= MAX_TOOL_CALLS
            ):
                break

            state.stats["model_calls"] += 1

            response = await ask_model(
                contents,
                declarations,
            )

            if reliability.turn_model.get():
                state.stats["generation_model"] = reliability.turn_model.get()
            record_usage(
                state.stats,
                response.usage_metadata,
            )

            if not response.candidates:

                break

            content = response.candidates[0].content

            if not content or not content.parts:

                break

            function_calls = [
                part.function_call
                for part in content.parts
                if part.function_call
            ]

            if not function_calls:

                draft = "".join(
                    part.text or ""
                    for part in content.parts
                    if not getattr(
                        part,
                        "thought",
                        False,
                    )
                )

                break

            # Preserve Gemini's original content,
            # including function-call thought signatures.

            contents.append(content)

            function_responses = []
            stalled = True

            for function_call in function_calls:

                if (
                    state.stats["tool_calls"]
                    >= MAX_TOOL_CALLS
                ):
                    break

                tool_name = function_call.name

                arguments = dict(
                    function_call.args or {}
                )

                signature = (tool_name, json.dumps(arguments, sort_keys=True))
                read = tool_name in {"search_restaurants", "get_menu"}
                write = tool_name in CART_MUTATIONS or tool_name == "cancel_order"
                cached = read and signature in catalogue
                if not cached or tool_name != "search_restaurants":
                    stalled = False
                if cached:
                    result = catalogue[signature]
                elif write and signature in seen_writes:
                    result = {"success": False, "error": [
                        "Duplicate edit skipped. Check view_cart before any other edit."
                    ]}
                else:
                    if write:
                        seen_writes.add(signature)
                    if write or tool_name == "set_cart_constraints":
                        catalogue.clear()
                        empty_searches.clear()
                    result = await execute_model_tool(
                        session, state, emit, tool_name, arguments, message,
                    )
                    if read and result["success"]:
                        catalogue[signature] = result
                if tool_name == "search_restaurants" and result["success"]:
                    if result["data"].get("results") == []:
                        empty_searches.add(signature)
                        wider = retry_filters(arguments, message, state.cart)
                        if (wider is not None and not recovered and not state.mutated
                                and state.stats["tool_calls"] < MAX_TOOL_CALLS):
                            recovered = True
                            key = (tool_name, json.dumps(wider, sort_keys=True))
                            if key not in catalogue:
                                retry = await execute_model_tool(
                                    session, state, emit, tool_name, wider, message)
                                if retry["success"]:
                                    catalogue[key] = retry
                            if key in catalogue:
                                result = {**catalogue[key], "search_note":
                                          "Generic meal label removed. Keep every restriction. "
                                          "Prefer light options if requested."}
                                catalogue[signature] = result
                                if result["data"].get("results") == []:
                                    empty_searches.add(key)
                                else:
                                    empty_searches.clear()
                    else:
                        empty_searches.clear()
                        stalled = False

                if (
                    tool_name == "preview_order"
                    and result["success"]
                ):

                    await accept_preview(
                        result["data"],
                        state,
                        emit,
                    )

                    return

                function_responses.append(
                    types.Part(
                        function_response=(
                            types.FunctionResponse(
                                id=function_call.id,
                                name=tool_name,
                                response=redact_for_model(
                                    result
                                ),
                            )
                        )
                    )
                )

            # A cache-only loop is stalled, not another independent search.
            # Allow Gemini to use a successful menu or a non-empty result.
            if (not state.mutated and empty_searches and
                    (stalled or len(empty_searches) >= 2) and
                    all(call.name == "search_restaurants" for call in function_calls) and
                    all(part.function_response.response.get("success") and
                        part.function_response.response["data"].get("results") == []
                        for part in function_responses)):
                await say(state, emit, no_match(state.cart))
                return

            if (
                len(function_responses)
                != len(function_calls)
            ):
                break

            contents.append(
                types.Content(
                    role="user",
                    parts=function_responses,
                )
            )

        # ----------------------------------
        # AUTOMATIC PREVIEW AFTER CART EDIT
        # ----------------------------------

        if (
            state.mutated
            and state.cart
            and state.cart.get("checkout_ready")
        ):

            result = await run_tool(
                session,
                state,
                emit,
                "preview_order",
            )

            if result["success"]:

                await accept_preview(
                    result["data"],
                    state,
                    emit,
                )

                return

        # ----------------------------------
        # STREAM FINAL NATURAL-LANGUAGE REPLY
        # ----------------------------------

        if not draft:

            draft = (
                "I couldn't complete the request. "
                "Please narrow down your food preference "
                "or check your current cart."
            )

        async def on_delta(text):

            await say(
                state,
                emit,
                text,
            )

        try:
            await stream_reply(draft, on_delta, state.stats)
        except Exception as exc:
            # A failed presentation pass must never replay the tool loop.
            if state.answer or not reliability.reason_for(exc):
                raise
            logger.warning("Presentation unavailable, using completed draft")
            await say(state, emit, draft)


def encode_sse(event, data):

    payload = {
        "type": event,
        **data,
    }

    return (
        f"event: {event}\n"
        f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
    )


async def stream_agent(
    user_id,
    token,
    payload,
    turn,
):

    state = AgentState()

    queue = asyncio.Queue()

    started = time.perf_counter()

    async def emit(event, data):

        await queue.put(
            (event, data)
        )

    async def worker():
        reliability.turn_model.set(None)

        try:

            await emit(
                "meta",
                {
                    "conversation_id": turn[
                        "conversation_id"
                    ],
                },
            )

            async with asyncio.timeout(150):

                await process_turn(
                    token,
                    payload,
                    turn,
                    state,
                    emit,
                )

        except asyncio.CancelledError:

            state.pending_id = None
            state.preview = None

            raise

        except Exception as exc:

            message = reliability.failure_message(exc)
            if message:
                logger.warning("Agent unavailable: %s", message)
            else:
                logger.exception("Agent request failed: %s", type(exc).__name__)
                message = "The agent could not finish the request."
            state.pending_id = None
            state.preview = None
            await emit("error", {"message": message})
            await say(state, emit, "\n" + message +
                      " Check your cart and order history before retrying.")

        finally:

            state.stats["latency_ms"] = round(
                (time.perf_counter() - started)
                * 1000,
                2,
            )

            persisted = False

            try:

                persisted = await run_in_threadpool(
                    finish_turn,

                    user_id,
                    turn,
                    state.answer,
                    state.pending_id,

                    {
                        "tool_trace": state.trace,
                        "metrics": state.stats,
                        "preview": state.preview,
                        "order": state.order,
                    },
                )

            except Exception:

                logger.error(
                    "Failed to persist chat turn"
                )

            if persisted:

                if state.preview:

                    await emit(
                        "preview",
                        {"preview": state.preview},
                    )

                if state.order:

                    await emit(
                        "order",
                        {"order": state.order},
                    )

            else:

                await emit(
                    "error",
                    {
                        "message": (
                            "Conversation could not be saved."
                        )
                    },
                )

            await emit(
                "done",
                {
                    "conversation_id": turn[
                        "conversation_id"
                    ],

                    "pending_confirmation_id": (
                        state.pending_id
                        if persisted
                        else None
                    ),

                    "metrics": state.stats,

                    "saved": persisted,
                },
            )

            await queue.put(
                ("__end__", {})
            )

    task = asyncio.create_task(
        worker()
    )

    try:

        while True:

            try:

                event, data = await asyncio.wait_for(
                    queue.get(),
                    timeout=10,
                )

            except asyncio.TimeoutError:

                yield ": heartbeat\n\n"

                continue

            if event == "__end__":

                break

            yield encode_sse(
                event,
                data,
            )

    finally:

        if not task.done():

            task.cancel()

        with suppress(asyncio.CancelledError):

            await task
