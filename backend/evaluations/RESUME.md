From backend, run python -m unittest evaluations.test_resume -v.
This add-on needs the original M6 runner and dataset. It uses the Render simulator by default.

    python -u -m scripts.resume_evaluations reports/20261225T101554539642Z --plan
    python -u -m scripts.resume_evaluations reports/20261225T101554539642Z
    python -u -m scripts.resume_evaluations reports/20261225T101554539642Z --retry-errors

Use the original folder for all commands. Run one process at a time. Saved attempts are skipped. An interruption during an in-flight request before checkpointing can cause a new attempt with a fresh user. No approvals are sent. Each new case can use Gemini quota. Default delay is 65 seconds after each case. A single case or concurrent users can still exhaust the project limit. A three-error stop only counts new errors in this invocation. Diagnose before restarting. The optional retry pass attempts every ERROR once on a fresh account, even errors unrelated to quota. Check the reasons first.

The continued directory holds first attempts including the original rows. retry_only and after_retry contain separate summaries. Report first-attempt scores alongside any later scores. The input report is unchanged. Original M6 metrics cannot count internal HTTP retries or identify every upstream error. Costs reflect captured tokens only.

Optional backend change for future runs
Add "from app.agent.gemini_retry import retry_gemini" to the imports of app/agent/gemini.py without quotes. Add @retry_gemini directly above async def ask_model. Never decorate the tool loop, checkout or a streaming response. This wrapper retries only non-streaming model requests that raise minute-limit 429 or 503, at most twice. Check the existing agent timeout and any SDK retries. Run python -m pytest tests/test_agent.py -q and redeploy for the change to take effect. Document the deployed revision if you change it during an evaluation.
