# Twiggy Genie

Order simulated meals through Genie or a remote MCP client. The catalogue covers 120 restaurants and 3,000 dishes across six Indian cities. The simulator does not charge a card or dispatch a courier.

[Open Twiggy Genie](https://twiggy-genie-seven-kohl.vercel.app/) · [API documentation](https://twiggy-genie-55d7.onrender.com/docs) · [Service health](https://twiggy-genie-55d7.onrender.com/api/health) · [Architecture](ARCHITECTURE.md)

## Try it

Select **Try with a demo profile** to start without credentials. Use a Bengaluru vegetarian profile with peanut excluded. Ask Genie to “Order something spicy under ₹300 within 30 minutes. No peanuts.” Check the dish, delivery fee, total and ETA in the preview. Ask “make it two” to see the budget check. Respond “yes” only to an acceptable current preview. The chat and cart show the result of tool calls. Orders above ₹2,000 require a second approval.

For a group meal, open **Group order**, create a link and share it privately with a signed-in friend in the same city. Choose a restaurant by adding the first dish. The host transfers the draft to an empty personal cart, reviews the combined order and confirms. A transfer alone places no order.

## Connect an MCP client

Select **Streamable HTTP**. Use the exact endpoint below, with no trailing slash.

```text
https://twiggy-genie-55d7.onrender.com/mcp
```

Run this PowerShell block to create a fresh evaluation user. The endpoint returns a JSON object with a token field. Keep the token private.

```powershell
$backend = "https://twiggy-genie-55d7.onrender.com"
$body = @{
    city = "Bengaluru"
    diet = "veg"
    allergens = @("peanut")
    budget = 500
} | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri "$backend/api/eval/token" -ContentType "application/json" -Body $body
$env:TEST_MCP_URL = "$backend/mcp"
$env:TEST_MCP_TOKEN = $result.token
```

Supported profile diets are `veg`, `jain`, `eggetarian` and `nonveg`. For a client with a custom header field, use `Authorization` with the value `Bearer <token>`. If the client supplies its own Bearer prefix, enter only the token. Start with `view_cart` and verify the returned policy. To use the repository's Python MCP client, run `python -m scripts.test_live_mcp` from backend in the same terminal with its environment activated.

| Tool | Input and purpose |
|---|---|
| search_restaurants | Filter by city, cuisine, diet, allergens, budget, rating, spice and ETA |
| get_menu | Supply restaurant_id and any optional filters |
| add_to_cart | Supply dish_id, quantity and optional constraints |
| view_cart | No arguments. Inspect policy, totals and violations |
| preview_order | No arguments. Present the returned snapshot, ID expiry and total |
| place_order | Submit the current confirmation_id after explicit approval |
| track_order | Supply the returned order_id |
| cancel_order | Supply order_id after a cancellation request |

When placement returns `additional_confirmation_required`, show the second preview and wait for another explicit approval before submitting the new ID. Treat expiry or a cart edit as a reason to preview again. After an interrupted request inspect the order history before retrying. External clients are responsible for collecting consent. A bearer token and a valid confirmation ID do not prove a human answered yes.

Additional tools support changing quantities, removing and swapping dishes, setting constraints, clearing the cart, listing orders and retrieving preferences.

## Run locally

Use Python 3.12, npm and a separate PostgreSQL development database. From the repository root in Windows PowerShell run

```powershell
Set-Location backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Configure backend/.env with your own DATABASE_URL, JWT_SECRET_KEY, GEMINI_API_KEY and GEMINI_MODEL. The primary model was gemini-3.5-flash-lite. TWIGGY_FALLBACK_MODEL is optional. Test a candidate with `python -m scripts.probe_fallback MODEL_NAME` before enabling it. The probe sends synthetic cart data to Gemini. Set FRONTEND_URL to http://localhost:5173 and MCP_SERVER_URL to http://127.0.0.1:8000/mcp for local use. Keep credentials out of source control and browser builds. Use a seeded development database with the supplied catalogue. Apply migrations and verify counts before starting.

```powershell
python -m alembic upgrade head
python -m scripts.verify_database
python -m uvicorn app.main:app --reload --port 8000
```

In a second terminal from the repository root, set VITE_API_URL to the desired backend origin in frontend/.env.local (default http://127.0.0.1:8000) and run

```powershell
Set-Location frontend
npm ci
npm run lint
npm run build
npm run dev
```

Open [local Genie](http://localhost:5173). Browser speech recognition and voices depend on browser support and microphone permission. Typed chat works independently.

## Tests and evaluations

From backend, run the regression suite on a test database. The group check requires the running local API. It creates fresh evaluation profiles and transfers a draft without checkout.

```powershell
python -m pytest tests/ -v
python -u -m scripts.check_group_order
python -m unittest evaluations.test_m6 evaluations.test_resume -v
```

Run the agent evaluation with the deployed simulator or pass a different API base. This creates fresh users and can consume Gemini quota. Replace RUN_FOLDER with the directory printed by the runner. Continue an interrupted run before retrying errors. Use a single runner at a time.

```powershell
python -u -m scripts.run_evaluations --delay 65
python -u -m scripts.resume_evaluations reports/RUN_FOLDER
python -u -m scripts.resume_evaluations reports/RUN_FOLDER --retry-errors
python -u -m scripts.release_checks report --folder reports/RUN_FOLDER/continued
```

### Latest recorded first-turn evaluation

Run `20261225T120917782323Z` covered 40 supplied records and 13 distinct prompts. The run was interrupted and resumed across updates. These numbers predate the targeted search recovery change. Each attempt used a fresh profile and stopped before follow-up approval. Three original stream errors were retried once each with fresh users.

| Metric | First attempt | Latest per case |
|---|---:|---:|
| Automated success | 12/40 (30%) | 12/40 (30%) |
| Review | 25 | 28 |
| Fail | 0 | 0 |
| Error | 3 | 0 |
| Constraint violations flagged | 0/40 | 0/40 |
| Mean MCP calls | 3.05 | 3.12 |
| Mean chat time | 12.86 s | 13.96 s |
| P50 / P95 | 7.78 / 43.615 s | 8.76 / 43.615 s |
| Estimated text cost | USD 0.077204 (38/40) | USD 0.086747 (40/40) |

The two columns overlap. Across all 43 attempts the estimate was USD 0.087604 for 41 measured requests. Two had unknown usage. The runner assumes USD 0.30 per million input tokens, 0.03 per million cached tokens and 2.50 per million output tokens including thoughts. These are single-model assumptions. The exact model mix and actual bill are unverified. Latency includes failed chat requests and excludes profile setup and evidence retrieval.

The grader checks final cart state, order history and selected response patterns. Review and error cases count against automated success. Zero flags cannot rule out unsafe suggestions or intermediate actions. All 28 reviewed responses ended with an empty cart and no pending confirmation. Three explicitly refused an allergy conflict and offered alternatives (3, 12, 19). The evaluator routes such suggestions to review. The automated score is unchanged. Seven replies offered options, five sought preferences, one offered another dish after an availability issue and twelve used a generic no-match message.

### What changed after review

Case 2 asked for a light Jain lunch in Mumbai. The reply reported no match even though the seed lists Jain-friendly Idli Sambar D0030 at Dosa Express 2 for ₹272. The saved answer lacks the tool arguments needed to reconstruct the exact cause. The agent now tries one additional search when a generic meal label returns no results and the request qualifies. It preserves structured filters and leaves named restaurants and dishes alone. Mock tests cover the recovery path. Its impact on live success is unmeasured.

### Recorded baseline before the reliability upgrade

All 40 supplied rows ran through the chat endpoint. They contain 13 distinct prompt texts across profiles. Each attempt used a fresh user and stopped before follow-up approval.

| Outcome | First attempts | Latest per case after five error retries |
|---|---:|---:|
| Automated pass | 17/40 (42.5%) | 20/40 (50%) |
| Manual review | 17 | 19 |
| Task failure | 1 | 1 |
| Stream error | 5 | 0 |
| Flagged cases | 0/40 | 0/40 |

| First-attempt metric | Value |
|---|---:|
| Mean MCP calls | 4.70 |
| Mean chat latency | 9.86 s |
| P50 / P95 | 8.887 s / 17.609 s |
| Estimated Gemini token cost | USD 0.149393 |

The cost estimate covers first attempts only. It uses reported tokens and the runner's assumed standard text rates. It excludes hosting and is not a bill. Latency covers the chat request, excluding user setup and later evidence retrieval. Manual review and errors count against automated success. The grader checks final cart state, order history and selected reply patterns. It can miss unsafe suggestions or intermediate actions and can send correct refusals to review. Zero flags cannot establish universal safety.

Intent 20 requested a dessert under ₹150 in Mumbai. It ended in a generic failure after nine model calls and ten tool calls. The supplied catalogue has no open Mumbai restaurant in the Desserts category. The updated agent caches identical catalogue reads per turn and offers a different search after repeated empty results. A local regression test covers this path. The baseline does not measure the effect of the change.

Intent 5 has a ₹400 profile budget that conflicts with the expected high-value approval scenario. A separate ₹2,045 simulation verified the two approvals. Intent 6 names a restaurant absent from the dataset. Separate MCP checks found none of the known injected strings in search or menu responses for the eight affected restaurants.

### Verification scope

The latest Windows backend regression suite passed all 82 tests, including authentication, commerce, MCP integration, order security, Gemini resilience, timeout recovery and intelligent search recovery.

On the deployed Vercel demo, the sample request returned one Mysore Masala Dosa (Regular) from Sweet Corner 85 at ₹272 including delivery, with an 18-minute ETA. The catalogue row D2114 lists spice level 4 and no declared allergens. The six-call trace ended in preview_order. The follow-up “Make it two” would have cost ₹544. Genie explained the limit and retained one portion. No approval was sent. This is a single browser test, separate from the 40-case evaluation.
