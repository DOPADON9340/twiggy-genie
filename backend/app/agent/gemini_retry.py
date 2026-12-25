"""Bounded retries for Gemini generation only. Never decorate an MCP tool."""
import asyncio
import logging
import os
import random
import re
import time
from contextvars import ContextVar
from functools import wraps

import httpx
from dotenv import dotenv_values

log = logging.getLogger(__name__)
# Each Genie worker runs in its own asyncio task.
turn_model = ContextVar("turn_model", default=None)
cooldowns = {}  # process-local, keyed by configured model, never by user
fallback = os.getenv("TWIGGY_FALLBACK_MODEL")
if fallback is None:
    fallback = dotenv_values(".env", encoding="utf-8-sig").get("TWIGGY_FALLBACK_MODEL")
fallback = (fallback or "").strip()


class ModelUnavailable(RuntimeError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def reason_for(exc):
    if isinstance(exc, ModelUnavailable):
        return exc.reason
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    code = getattr(exc, "code", None)
    if code in (502, 503, 504):
        return "busy"
    if code != 429:
        return None
    msg = str(exc).lower().replace(" ", "")
    if "perday" in msg or "daily" in msg:
        return "daily"
    return "minute" if "perminute" in msg else "limited"


def retry_seconds(exc):
    # Google supplies retryDelay in seconds and sometimes a human-readable duration.
    msg = str(exc).lower()
    match = re.search(r"""retrydelay['"]?\s*:\s*['"]?(\d+(?:\.\d+)?)s""", msg)
    if match:
        return float(match[1])
    match = re.search(r"retry in\s+((?:\d+(?:\.\d+)?[hms]\s*)+)", msg)
    if match:
        return sum(float(n) * {"h": 3600, "m": 60, "s": 1}[unit]
                   for n, unit in re.findall(r"(\d+(?:\.\d+)?)([hms])", match[1]))
    return 0


def check_available(model):
    until, reason = cooldowns.get(model, (0, None))
    if until > time.monotonic():
        raise ModelUnavailable(reason)
    cooldowns.pop(model, None)


def remember(model, exc):
    reason = reason_for(exc)
    if reason not in ("daily", "minute", "limited"):
        return
    delay = retry_seconds(exc) or (900 if reason == "daily" else 60)
    until = time.monotonic() + delay + 1
    if until > cooldowns.get(model, (0, None))[0]:
        cooldowns[model] = (until, reason)


def retry_gemini(func):
    @wraps(func)
    async def wrapped(*args, **kwargs):
        model = kwargs.get("model")
        for attempt in range(3):
            if model:
                check_available(model)
            try:
                async with asyncio.timeout(30):
                    return await func(*args, **kwargs)
            except Exception as exc:
                reason = reason_for(exc)
                if not reason:
                    raise
                wait = max((6 if reason == "minute" else 2) * 2**attempt,
                           retry_seconds(exc) + 1)
                if attempt == 2 or reason not in ("minute", "busy") or wait > 25:
                    if model:
                        remember(model, exc)
                    raise
                wait += random.uniform(0, 1)
                log.warning("Gemini %s. Retrying generation in %.1fs", reason, wait)
                await asyncio.sleep(wait)
    return wrapped


async def generate(primary, request, contents, declarations):
    # Never mix model-specific tool-call signatures after a successful round.
    pinned = turn_model.get()
    choices = [pinned or primary]
    if not pinned and fallback and fallback != primary:
        choices.append(fallback)
    for model in choices:
        try:
            check_available(model)
            response = await request(contents, declarations, model=model)
        except Exception as exc:
            reason = reason_for(exc)
            if not reason:
                raise
            if model == choices[-1]:
                raise ModelUnavailable(reason) from exc
            log.warning("Gemini %s unavailable (%s), trying %s", model, reason, fallback)
        else:
            turn_model.set(model)
            return response


def failure_message(exc):
    if isinstance(exc, BaseExceptionGroup):
        for child in exc.exceptions:
            message = failure_message(child)
            if message:
                return message
        return None
    if isinstance(exc, ModelUnavailable):
        if exc.reason == "daily":
            return ("Genie has reached its daily AI limit. You can still view "
                    "your cart and orders. Please try again after the quota resets.")
        if exc.reason in ("minute", "limited"):
            return "Genie has reached a request limit. Please try again later."
        if exc.reason == "busy":
            return "Genie's AI service is busy. Please try again later."
        return "Genie's AI request timed out."
    if isinstance(exc, TimeoutError):
        return "The request timed out."
    return None
