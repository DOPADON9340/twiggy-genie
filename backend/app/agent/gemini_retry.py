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
attempt_seconds = ContextVar("attempt_seconds", default=30)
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
            # Leave time for a backup. A pinned or last available model gets
            # a longer window. The outer 150s turn deadline still applies.
            alternate = bool(fallback and fallback != model and not turn_model.get())
            seconds = 30 if alternate else 45
            marker = attempt_seconds.set(seconds)
            started = time.monotonic()
            try:
                async with asyncio.timeout(seconds):
                    return await func(*args, **kwargs)
            except Exception as exc:
                reason = reason_for(exc)
                if not reason:
                    raise
                log.warning("Gemini generation model=%s attempt=%d reason=%s elapsed=%.1fs",
                            model, attempt + 1, reason, time.monotonic() - started)
                if reason == "timeout" and not alternate and attempt == 0:
                    # One retry of pure model inference, never an MCP operation.
                    await asyncio.sleep(1)
                    continue
                wait = max((6 if reason == "minute" else 2) * 2**attempt,
                           retry_seconds(exc) + 1)
                if attempt == 2 or reason not in ("minute", "busy") or wait > 25:
                    if model:
                        remember(model, exc)
                    raise
                wait += random.uniform(0, 1)
                log.warning("Gemini %s. Retrying generation in %.1fs", reason, wait)
                await asyncio.sleep(wait)
            finally:
                attempt_seconds.reset(marker)
    return wrapped


async def generate(primary, request, contents, declarations):
    # Never mix model-specific tool-call signatures after a successful round.
    pinned = turn_model.get()
    choices = [pinned or primary]
    if not pinned and fallback and fallback != primary:
        choices.append(fallback)
    for model in choices:
        try:
            if model != primary and not pinned:
                log.warning("Gemini using backup model=%s", model)
            check_available(model)
            response = await request(contents, declarations, model=model)
        except Exception as exc:
            reason = reason_for(exc)
            if not reason:
                raise
            if model == choices[-1]:
                log.warning("Gemini generation stopped model=%s reason=%s", model, reason)
                raise ModelUnavailable(reason) from exc
            log.warning("Gemini %s unavailable (%s), trying %s", model, reason, fallback)
        else:
            if not pinned:
                log.info("Gemini selected model=%s", model)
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
