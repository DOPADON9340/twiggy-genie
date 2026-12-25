from contextlib import asynccontextmanager
from types import SimpleNamespace as Obj
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from app.agent import engine
from app.agent.search_recovery import retry_filters, no_match


class SearchRecovery(IsolatedAsyncioTestCase):
    def test_preserve_structured_filters(self):
        args = dict(query="light lunch", diet="jain", city="Mumbai", budget=299,
                    max_eta_minutes=30, exclude_allergens=["gluten"], quantity=2,
                    cuisine="Healthy", min_spice_level=3)
        other = retry_filters(args, "get me a light Jain lunch", {"policy":{"diet":"jain"}})
        self.assertEqual(other, {k:v for k,v in args.items() if k != "query"})
        self.assertIn("query", args)

    def test_named_requests_remain_exact(self):
        for msg in ["chicken biryani for two", "order from Spice House 7",
                    "no dairy", "under 300", "Chinese food", "gluten free"]:
            self.assertIsNone(retry_filters({"query":"food"}, msg, {}))
        self.assertIsNone(retry_filters({"query":"egg fried rice"}, "lunch", {}))
        self.assertIsNone(retry_filters({"query":"jain food"}, "jain food", {}))

    def test_no_match_explains_constraints(self):
        answer = no_match({"policy":{"allergens":["soy"], "diet":"veg","budget":299}})
        for word in ("soy", "vegetarian", "299"):
            self.assertIn(word, answer)
        self.assertEqual(answer.count("?"), 1)

    async def simulate(self, wider_results):
        @asynccontextmanager
        async def session(_):
            yield object()

        calls = []
        async def tool(session, name, args):
            if name in ("view_cart", "set_cart_constraints"):
                return {"success":True, "data":{"item_count":0, "policy":{"diet":"jain"}}}
            self.assertEqual(name, "search_restaurants")
            calls.append(args.copy())
            return {"success":True, "data":{"results":[] if "query" in args else wider_results}}

        call = Obj(name="search_restaurants", args={"query":"light lunch","budget":500},id="a")
        def response(part):
            return Obj(usage_metadata=None,candidates=[Obj(content=Obj(parts=[part]))])
        model = AsyncMock(side_effect=[response(Obj(function_call=call)),
                                       response(Obj(function_call=None,text="Idli Sambar"))])
        async def present(draft, emit, stats):
            await emit(draft)
        state = engine.AgentState()
        with patch.object(engine,"open_mcp_session",session), patch.object(engine,"execute_tool",tool), \
             patch.object(engine,"discover_tools",return_value=[]), patch.object(engine,"ask_model",model), \
             patch.object(engine,"stream_reply",present):
            await engine.process_turn("mock",Obj(message="get me a light jain lunch"),
                                      {"history":[],"pending_confirmation_id":None},state,AsyncMock())
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[1],{"budget":500,"limit":5})
        self.assertFalse(state.mutated)
        return state, model

    async def test_mumbai_recovery_reaches_model(self):
        state, model = await self.simulate([{"name":"Idli Sambar","id":"D0030"}])
        self.assertEqual(model.await_count,2)
        self.assertIn("D0030",str(model.await_args.args[0][-1].parts[0].function_response.response))
        self.assertIn("Idli",state.answer)

    async def test_empty_recovery_is_bounded(self):
        state, model = await self.simulate([])
        self.assertEqual(model.await_count,1)
        self.assertIn("no match", state.answer)
