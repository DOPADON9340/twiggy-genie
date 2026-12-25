# Twiggy Genie architecture

## Request path

```mermaid
flowchart TD
  UI[React chat and cart] -->|Bearer and SSE| API[FastAPI chat and tracking]
  API --> Agent[Genie turn controller]
  Agent -->|Tool selection| Model[Gemini]
  Agent -->|Authenticated SDK client| MCP[Streamable HTTP MCP]
  External[External assistant] -->|Bearer| MCP
  MCP --> Commerce[Commerce and order services]
  UI -->|Cart and shared draft REST| Commerce
  Commerce --> DB[(PostgreSQL)]
  Simulator[Order simulator] --> DB
  API -->|Read user-scoped state| DB
```

FastAPI starts the MCP session manager and simulator in its lifespan. REST routes are registered before the catch-all MCP gateway. The public endpoint is /mcp. An internal server URL can keep the hosted Genie client on loopback. Host validation remains enabled.

## Identity and state

A test profile comes from POST /api/eval/token. Normal accounts use signup and login. The server derives identity from the verified bearer token. A user ID in natural-language text cannot change the caller. MCP tools invoke the same service layer as the commerce routes. Profile constraints and temporary cart restrictions are combined before validating dishes and totals. ETA uses preparation time plus estimated travel from Haversine distance. Estimates are simulated and depend on catalogue metadata.

The frontend posts to /api/chat/stream. Server-sent events carry message fragments, tool activity, cart updates and previews. The conversation stores previous turns and pending checkout state. Tool arguments and model context exclude selected sensitive fields. The client still receives the preview ID through the authenticated preview event.

## Ask, act and approve

Genie asks a question for vague requests with an empty cart. For actionable requests it reads current state, extracts spoken constraints and discovers permitted tools. Search and menu results are untrusted. The restaurant response omits the raw description. A per-turn cache avoids identical catalogue reads and resets after writes. For broad meal requests the agent may remove a generic text label and perform one extra catalogue read within the tool budget. The agent keeps structured filters, checks the active diet before removing diet words and skips this recovery for unknown terms or after a cart mutation. Distinct empty searches are tracked separately from cache-only loops. Both can lead to a clarification. The model cannot call place_order through its tool declarations.

```mermaid
sequenceDiagram
  actor User
  participant Genie
  participant MCP
  User->>Genie: Request or edit a meal
  Genie->>MCP: Validate cart and preview
  MCP-->>Genie: Snapshot and expiring confirmation ID
  Genie-->>User: Show items, total and ETA
  User->>Genie: Explicit approval
  Genie->>MCP: Submit current ID
  opt Above ₹2,000
    MCP-->>Genie: FINAL preview and fresh ID
    Genie-->>User: Request second approval
    User->>Genie: Explicit second approval
    Genie->>MCP: Submit FINAL ID
  end
  MCP-->>Genie: Placed order or rejection
  Genie-->>User: Report actual result
```

Confirmation records bind user, cart, version, fingerprint, total, expiry and consumption state. A stale, reused, foreign or expired confirmation cannot authorize placement. The configured expiry during testing was five minutes. The external assistant must also enforce its own human approval step. A failed provider call must never cause a blind repeat of checkout.

## Group orders

The signed-in host creates a two-hour draft. An opaque invitation travels in the browser URL fragment and the client sends it in the authenticated request body. Only its digest is stored. The link is private and grants same-city access to the draft. Contributors can change their own portions at one restaurant. The API locks the draft and checks the version to reject stale edits. Participant restrictions are checked when adding and transferring. The host covers the full budget. A guest budget applies to that guest's selection.

Only the host can transfer a draft into an empty personal cart. The draft locks at transfer. Personal checkout uses the normal approval flow. Later personal edits do not retain guest restrictions automatically. The group draft refreshes every eight seconds. Group ordering does not split payments.

## Delivery and failures

The simulator records PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. Cancellation is a separate terminal path. GET /api/orders/{order_id}/stream checks ownership and emits status changes. The current implementation checks every three seconds and ends at a terminal status or after 180 seconds. Reopen tracking to check the latest state if the stream has ended.

The non-streaming model request can retry a per-minute 429 or a 503 twice within the turn deadline. Daily quota errors should not be retried automatically. A presentation failure before any text has streamed can use the already prepared answer. The retry wrapper does not cover MCP writes. Evaluation retries create new users and preserve the first-attempt report.

## Model availability and background chat

A quota failure starts a per-process cooldown for that model. Until the first successful generation in a turn, a configured backup can take over. The first success pins the model for the remaining tool history. If an alternative is configured, a primary generation gets 30 seconds. A pinned or last model gets 45 seconds and one retry on an initial timeout. Presentation gets 20 seconds. The entire agent turn has a 150-second deadline. Attempts can consume quota even when usage metadata is missing.

The browser holds separate in-memory drafts and message streams by local conversation key. Navigation stays available during generation. Since all chats share a user cart, this tab serializes sends, cart edits, preference saves and group transfers. Reloading the page can interrupt the stream. Check the cart and order history before repeating an action.
