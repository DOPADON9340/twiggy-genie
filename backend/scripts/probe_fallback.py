"""Opt-in model probe. Two Gemini requests with simulated data, no MCP tools."""
import argparse
import asyncio
from google.genai import types
from app.agent.gemini import _generate


async def probe(model):
    declarations = [types.FunctionDeclaration(
        name="view_cart", description="Return the cart",
        parameters=types.Schema(type=types.Type.OBJECT, properties={})
    )]
    history = [types.Content(role="user", parts=[
        types.Part.from_text(text="Call view_cart now and tell me my cart total in digits.")
    ])]
    first = await _generate.__wrapped__(history, declarations, model=model)
    calls = first.function_calls or []
    if len(calls) != 1 or calls[0].name != "view_cart":
        raise SystemExit("Inconclusive. Expected one view_cart call. Leave fallback unset.")
    history.append(first.candidates[0].content)
    result = types.Part.from_function_response(
        name="view_cart", response={"total": 237, "item_count": 1, "currency": "INR"})
    if getattr(calls[0], "id", None):
        result.function_response.id = calls[0].id
    history.append(types.Content(role="user", parts=[result]))
    second = await _generate.__wrapped__(history, declarations, model=model)
    if second.function_calls or "237" not in (second.text or ""):
        raise SystemExit("Inconclusive tool result. Leave fallback unset.")
    print("PASS", model, "returned the simulated cart total. No order or cart change.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", help="Candidate Gemini model from your project's quota dashboard")
    try:
        asyncio.run(probe(parser.parse_args().model))
    except Exception as exc:
        raise SystemExit(f"Probe failed: {type(exc).__name__} {getattr(exc,'code','')}. Leave fallback unset.")
