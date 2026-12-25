import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock
from scripts import resume_evaluations as m
from app.agent.gemini_retry import retry_gemini


def mock_row(c):
    return dict(id=c["id"], prompt=c["text"], status="ERROR" if c["id"] in (10,17,18,19) else "PASS",
                reason="mock", seconds=1, cost_usd=None, violation=False, model_calls=1, tool_calls=1)


class Resume(TestCase):
    def test_resume(self):
        output = patch("builtins.print")
        output.start()
        self.addCleanup(output.stop)
        with TemporaryDirectory() as d, patch.object(m.httpx, "Client"), patch.object(m,"run_one",side_effect=lambda client,c:mock_row(c)) as run:
            file = Path(d)/"evaluation_results.json"
            file.write_text(json.dumps([mock_row(c) for c in m.CASES[:19]]))
            original = file.read_bytes()
            with patch("sys.argv", ["runner",d,"--delay","0"]):
                m.main()
                m.main()
            self.assertEqual([x.args[1]["id"] for x in run.call_args_list],list(range(20,41)))
            with patch("sys.argv", ["runner",d,"--delay","0","--retry-errors"]),patch.object(m.time,"sleep"):
                run.side_effect=lambda client,c:dict(mock_row(c),status="PASS")
                m.main()
                m.main()
            self.assertEqual([x.args[1]["id"] for x in run.call_args_list[21:]],[10,17,18,19])
            self.assertEqual(original,file.read_bytes())
            self.assertEqual(m.read(Path(d)/"continued/evaluation_results.json")[9]["status"],"ERROR")


class Retry(IsolatedAsyncioTestCase):
    async def test_errors(self):
        limit = RuntimeError("per minute retry in 18.8s")
        limit.code = 429
        busy = RuntimeError("busy")
        busy.code = 503
        with patch("asyncio.sleep",new_callable=AsyncMock) as sleep:
            op = AsyncMock(side_effect=[limit,busy,42])
            self.assertEqual(await retry_gemini(op)(),42)
            self.assertGreaterEqual(sleep.await_args_list[0].args[0],19.8)
            daily = RuntimeError("daily quota")
            daily.code = 429
            op = AsyncMock(side_effect=daily)
            with self.assertRaises(RuntimeError):
                await retry_gemini(op)()
            self.assertEqual(op.await_count,1)
