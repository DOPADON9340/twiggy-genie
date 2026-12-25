import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

from app.agent import engine
from app.agent.policy import extract_constraints, is_explicit_approval, is_rejection
from app.agent.gemini_retry import retry_gemini


class UpgradeTests(unittest.IsolatedAsyncioTestCase):
    def test_words(self):
        self.assertEqual(extract_constraints("under ₹300 in 30 minutes")[0],
                         {"budget":299,"max_eta_minutes":30})
        self.assertEqual(extract_constraints("budget ₹300")[0]["budget"],300)
        prefs, issue = extract_constraints("moongphali nahi, 300 se kam, 25 min mein")
        self.assertIsNone(issue)
        self.assertEqual(prefs["exclude_allergens"],["peanut"])
        self.assertEqual(prefs["budget"],299)
        self.assertEqual(prefs["max_eta_minutes"],25)
        self.assertTrue(is_explicit_approval("हाँ"))
        self.assertTrue(is_rejection("नहीं"))
        self.assertFalse(is_explicit_approval("yes but change the quantity"))

    async def test_rate_limit(self):
        limit = RuntimeError("per minute retry in 18.8s")
        limit.code = 429
        busy = RuntimeError("busy")
        busy.code = 503
        with patch("app.agent.gemini_retry.asyncio.sleep",new_callable=AsyncMock) as delay:
            model = AsyncMock(side_effect=[limit,busy,42])
            self.assertEqual(await retry_gemini(model)(),42)
            self.assertGreaterEqual(delay.await_args_list[0].args[0],19.8)
            daily = RuntimeError("daily quota")
            daily.code = 429
            model = AsyncMock(side_effect=daily)
            with self.assertRaises(RuntimeError):
                await retry_gemini(model)()
            self.assertEqual(model.await_count,1)

    async def test_empty_search(self):
        @asynccontextmanager
        async def session(token):
            yield object()

        async def tool(session,name,args):
            if name == "view_cart":
                return {"success":True,"data":{"item_count":0}}
            self.assertEqual(name,"search_restaurants")
            return {"success":True,"data":{"results":[]}}

        call = Obj(name="search_restaurants",args={"cuisine":"Desserts"},id="abc")
        response = Obj(usage_metadata=None,candidates=[Obj(content=Obj(parts=[Obj(function_call=call)]))])
        state = engine.AgentState()
        with patch.object(engine,"open_mcp_session",session), patch.object(engine,"execute_tool",side_effect=tool), \
             patch.object(engine,"discover_tools",return_value=[]), patch.object(engine,"ask_model",return_value=response):
            await engine.process_turn("test",Obj(message="Find dessert"),
                                      {"history":[],"pending_confirmation_id":None},state,AsyncMock())
        self.assertEqual(state.stats["tool_calls"],2)
        self.assertEqual(state.stats["model_calls"],2)
        self.assertIn("match",state.answer)
        self.assertFalse(state.mutated)
