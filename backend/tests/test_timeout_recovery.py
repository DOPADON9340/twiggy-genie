import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app.agent import gemini, gemini_retry as r


class Recovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        r.turn_model.set(None)
        for key, value in [('fallback', 'backup'), ('cooldowns', {})]:
            p = patch.object(r, key, value)
            p.start()
            self.addCleanup(p.stop)

    async def run_sequence(self, sequence):
        self.calls = []
        @r.retry_gemini
        async def request(contents, declarations, *, model):
            self.calls.append((model, gemini.http_options().timeout))
            result = sequence.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        with patch.object(asyncio, "sleep", new_callable=AsyncMock):
            return await r.generate('main', request, [], [])

    async def test_daily_primary_slow_backup(self):
        daily = RuntimeError("requests per day")
        daily.code = 429
        self.assertEqual(await self.run_sequence([daily, TimeoutError(), 42]), 42)
        self.assertEqual(self.calls, [('main', 30000), ('backup', 45000), ('backup', 45000)])
        self.assertEqual(gemini.http_options().timeout, 30000)

    async def test_primary_timeout_prefers_backup(self):
        self.assertEqual(await self.run_sequence([TimeoutError(), 42]), 42)
        self.assertEqual(self.calls, [('main', 30000), ('backup', 45000)])

    async def test_pinned_timeout_cannot_switch(self):
        r.turn_model.set('main')
        self.assertEqual(await self.run_sequence([TimeoutError(), 42]), 42)
        self.assertEqual(self.calls, [('main', 45000)] * 2)

    async def test_no_backup_bounded_timeout(self):
        with patch.object(r, "fallback", ""):
            with self.assertRaises(r.ModelUnavailable):
                await self.run_sequence([TimeoutError(), TimeoutError()])
        self.assertEqual(self.calls, [('main', 45000)] * 2)
        self.assertEqual(r.attempt_seconds.get(), 30)
