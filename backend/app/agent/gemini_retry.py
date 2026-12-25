"""For the non-streaming ask_model call only. Never wrap tool execution."""
import asyncio
import logging
import random
import re
from functools import wraps

log = logging.getLogger(__name__)


def retry_gemini(func):
    @wraps(func)
    async def wrapped(*args, **kwargs):
        for attempt in range(3):
            try:
                return await func(*args, **kwargs)
            except Exception as exc:
                code = getattr(exc, "code", None)
                message = str(exc).lower()
                minute_limit = code == 429 and ("per minute" in message or "perminute" in message)
                if attempt == 2 or not (minute_limit or code == 503):
                    raise
                match = re.search(r"retry in ([0-9.]+)s", message)
                wait = (6 if minute_limit else 2) * 2**attempt
                if match:
                    wait = max(wait, float(match[1]) + 1)
                if wait > 65:
                    raise
                wait += random.uniform(0, 1)
                log.warning("Gemini %s. Retrying model call in %.1fs", code, wait)
                await asyncio.sleep(wait)
    return wrapped
