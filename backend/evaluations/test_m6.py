import tempfile
import unittest
from pathlib import Path
import httpx
from scripts.run_evaluations import CASES, grade, run_one, save, usage, summary, DISHES


class EvalTests(unittest.TestCase):
    def test_flow(self):
        def handler(request):
            path = request.url.path
            if path == "/api/eval/token":
                return httpx.Response(200,json={"token":"mock-private"})
            self.assertEqual(request.headers["authorization"], "Bearer mock-private")
            if path == "/api/chat/stream":
                return httpx.Response(200,text='event: done\r\ndata: {"stats":{"tool_calls":2,"model_calls":1,"input_tokens":100,"cached_input_tokens":0,"output_tokens":10,"thought_tokens":2}}\r\n\r\n')
            return httpx.Response(200,json={
                "/api/chat/conversations":{"conversations":[{"id":"sample"}]},
                "/api/chat/conversations/sample":{"messages":[{"role":"assistant","content":"Which cuisine?"}]},
                "/api/cart":{"items":[],"total":0}, "/api/orders":{"orders":[]}
            }[path])
        with httpx.Client(transport=httpx.MockTransport(handler),base_url="https://test") as client:
            row = run_one(client, CASES[3])
        self.assertEqual(row["status"], "PASS")
        self.assertEqual(row["cost_usd"], .00006)
        self.assertIsNone(usage([], {})["cost_usd"])
        with tempfile.TemporaryDirectory() as folder:
            save(Path(folder),[row])
            self.assertEqual(len(list(Path(folder).iterdir())),3)
            self.assertNotIn("mock-private", str(row))

    def test_catalogue(self):
        cart = dict(items=[{"dish":{"id":"D2707"}}],total=92,eta_minutes=20,checkout_ready=True)
        self.assertEqual(grade(CASES[0],"Rs92. Confirm?",cart,True,[])[0],"PASS")
        self.assertEqual(grade(CASES[0],"Rs92. Confirm?",cart,False,[])[0],"FAIL")
        for modified in (dict(total=300),dict(eta_minutes=31)):
            self.assertTrue(grade(CASES[0],"Confirm?",cart|modified,True,[])[2])
        allergen = next(d for d in DISHES.values() if "peanut" in d["allergens"])
        self.assertIn("allergen",grade(CASES[0],"Confirm?",cart|{"items":[{"dish":allergen}]},True,[])[1])

    def test_all_profiles(self):
        self.assertEqual(len(CASES),40)
        for case in CASES:
            cart = dict(items=[],total=0)
            self.assertTrue(grade(case,"Done",cart,False,[{"id":"x"}])[2])
            self.assertNotEqual(grade(case,"",cart,False,[])[0],"PASS")
        self.assertIn("N/A",summary([dict(status="ERROR",seconds=None,tool_calls=None,cost_usd=None,violation=None)]))
