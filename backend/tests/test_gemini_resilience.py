"""No Gemini, database or MCP requests."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.agent import gemini, gemini_retry as r


def error(code, text):
    exc = RuntimeError(text)
    exc.code = code
    return exc


class Resilience(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        r.turn_model.set(None)
        for obj, key, value in [(r, "cooldowns", {}), (r, "fallback", "backup"),
                                (gemini, "settings", SimpleNamespace(gemini_model="primary"))]:
            mock = patch.object(obj, key, value)
            mock.start()
            self.addCleanup(mock.stop)

    async def test_daily_then_backup_and_next_turn(self):
        daily = error(429, "GenerateRequestsPerDayPerProjectPerModel retry in 19h2m15s")
        self.assertEqual(r.retry_seconds(daily), 68535)
        self.assertEqual(r.retry_seconds(error(429, "{'retryDelay': '68534s'}")), 68534)
        req = AsyncMock(side_effect=[daily, "ok", "next"])
        with patch.object(r.time, "monotonic", wraps=r.time.monotonic):
            self.assertEqual(await r.generate("primary", r.retry_gemini(req), [], []), "ok")
            r.turn_model.set(None)
            self.assertEqual(await r.generate("primary", r.retry_gemini(req), [], []), "next")
        self.assertEqual([c.kwargs["model"] for c in req.await_args_list],
                         ["primary", "backup", "backup"])

    async def test_cooldown_expiry(self):
        r.remember("primary", error(429, "daily quota"))
        with self.assertRaises(r.ModelUnavailable):
            r.check_available("primary")
        r.cooldowns["primary"] = (0, "daily")
        r.check_available("primary")

    async def test_pinned_model_after_first_response(self):
        req = AsyncMock(side_effect=["tool call", error(429, "daily quota")])
        await r.generate("primary", r.retry_gemini(req), [], [])
        with self.assertRaises(r.ModelUnavailable):
            await r.generate("primary", r.retry_gemini(req), [], [])
        self.assertEqual([c.kwargs["model"] for c in req.await_args_list], ["primary"]*2)

    async def test_no_retry_auth_or_bad_payload(self):
        for code in (400, 401, 403):
            req = AsyncMock(side_effect=error(code, "bad request"))
            with self.assertRaisesRegex(RuntimeError, "bad request"):
                await r.generate("primary", r.retry_gemini(req), [], [])
            self.assertEqual(req.await_count, 1)

    async def test_bounded_503(self):
        req = AsyncMock(side_effect=error(503, "busy"))
        with patch.object(asyncio, "sleep", new_callable=AsyncMock) as sleep:
            with self.assertRaises(RuntimeError):
                await r.retry_gemini(req)()
            self.assertEqual(req.await_count, 3)
            self.assertEqual(sleep.await_count, 2)

    async def test_timeout_and_nested_error(self):
        req = AsyncMock(side_effect=TimeoutError())
        with self.assertRaises(r.ModelUnavailable):
            await r.generate("primary", req, [], [])
        nested = ExceptionGroup("outer", [ExceptionGroup("inner", [r.ModelUnavailable("daily")])])
        self.assertIn("daily", r.failure_message(nested))

    async def test_cancel_propagates(self):
        req = AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await r.generate("primary", req, [], [])
        self.assertEqual(req.await_count, 1)

    async def test_stream_never_restarted(self):
        async def partial(draft, emit, stats, model):
            await emit("partial")
            raise error(429, "daily limit")
        emit = AsyncMock()
        with patch.object(gemini, "_present", side_effect=partial) as present:
            with self.assertRaises(RuntimeError):
                await gemini.stream_reply("draft", emit, {})
            present.assert_awaited_once()
            emit.assert_awaited_once_with("partial")
            self.assertIn("primary", r.cooldowns)

    async def test_disabled_fallback_and_sdk_options(self):
        self.assertEqual(gemini.http_options().timeout, 30000)
        req = AsyncMock(side_effect=error(429, "daily limit"))
        with patch.object(r, "fallback", ""):
            with self.assertRaises(r.ModelUnavailable):
                await r.generate("primary", r.retry_gemini(req), [], [])
        self.assertEqual(req.await_count, 1)
