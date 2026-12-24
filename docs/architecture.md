# Architecture

## 1. Components

```
Next.js frontend  ──HTTP──▶  FastAPI backend ──▶ LangGraph (order flow)
                                  │                    │
                                  │                    ├─▶ llm_router ─▶ Groq (2 models) → OpenRouter
                                  │                    ├─▶ Embedding service (OpenRouter; word search if down)
                                  │                    └─▶ Reply validation (output)
                                  ▼
                       PostgreSQL + pgvector
        (menu, embeddings, sessions, carts, messages, orders)
```

| Component | Responsibility |
|---|---|
| Frontend | Cafe picker and header switcher, per-cafe theme colours and starter buttons, chat UI, suggestion cards, diet/allergy option chips, "Your allergies" strip, cart panel, allergy check at checkout, dine-in/takeaway form and Confirm button, order cancel and "My Orders", in-app order updates, cold-start retry, staff portal (orders, menu, review queue) |
| FastAPI | Endpoints, session handling, validation, cart mutations, idempotent order placement, staff endpoints |
| LangGraph | Conversation state machine: intent routing, retrieval, data answers, cart actions by chat, reply generation |
| `llm_router` | Ordered model list from config; tries every API key of a model, then the next model, on rate limits, timeouts, connection errors, 5xx and badly formed answers; logs model fallbacks |
| Embedding service | `EmbeddingService` (`embed_documents`, `embed_query`) backed by OpenRouter, with the same API key rotation |
| Guardrails | Input checks in the chat endpoint before the graph; reply checks in the response node and the endpoint |
| Postgres + pgvector | Source of truth for facts and vectors |
| Ingestion script | Excel to validated rows, LLM field extraction, embeddings |

## 2. Core principles

1. **Facts from the database, relevance from vectors.** Filter on structured fields first (cafe, `is_available`, not deleted, `diet_label`, allergens, price ceiling), then rank by similarity.
2. **The LLM never does arithmetic.** It chooses items and quantities; Python computes line totals and the final amount from DB prices.
3. **The LLM never places orders.** Confirmation is a button calling `POST /api/v1/orders`.
4. **Empty means unknown.** Missing fields lead to "not specified, please check with staff."
5. **Swappable providers.** Embeddings and LLMs sit behind small interfaces.

## 3. Chat request flow

Every `POST /api/v1/chat` goes through the endpoint and then one LangGraph run:

1. **Endpoint, before the graph:** per-session and per-IP rate limits; input guardrails (length, injection, profanity); the session must be active (this also slides its idle timer); the user message is saved. The endpoint then loads the session's cafe and cafe info, the cafe's menu summary, the current cart and the saved preferences from `sessions.preferences`, which win over the in-memory checkpoint.
2. **Graph:**

```mermaid
flowchart TD
    U[user_input] -->|cart_action| C[cart]
    U -->|named dish or cafe question| D[dish_info]
    U -->|off-topic / manipulation| X[refuse]
    U -->|allergies not named| A[ask_allergens]
    U -->|recommendation / menu_question / cheaper| R[retrieval]
    U -->|greeting / small_talk / general_question / preference_only / unclear| P[response]
    R --> P
    C --> F[follow_up]
    D --> F
    A --> F
    X --> F
    P --> F
    F --> E((end))
```

- `user_input` applies tapped option chips first, gives the model the dishes last shown and the cart (so "it" can mean the dish just added from a card), then asks the model (structured output) for the intent, diet, allergens, dish and cafe questions, cart actions and a search query, using the last `CHAT_HISTORY_LIMIT` messages. Diet and allergies are re-read from the latest message alone, so history cannot bring back an old preference.
- `cart` runs the model-named cart actions through `cart_service` (dish resolved within the session's cafe, one retry on a stale version) and reports the updated cart lines.
- `refuse` gives a fixed reply to an off-topic message or an attempt to change how the bot works, as judged by the input model.
- `dish_info` answers price, allergen, detail and cafe-info questions from stored data without the reply model.
- `retrieval` runs the filtered vector search (with a price ceiling for "something cheaper").
- `response` writes the reply with structured output (for an unclear message, one short question that fits the conversation) (`ChatReply`: text plus the dishes it names). A reply that names an unretrieved or invented dish, states a price or makes a safety claim is regenerated once and then replaced by a reply built from data. It also offers the diet question the first time it is relevant, and decides which dish cards are shown: all retrieved dishes for a recommendation or "something cheaper", otherwise only the dishes the reply names.
- `follow_up` runs last on every path: when the message is about the cart or allergies it warns about cart items that contain a declared allergen and notes cart items whose allergens are not specified; it always records the final reply in the conversation history.

3. **Endpoint, after the graph:** preferences are saved (also when the graph fails), the reply passes the output guardrail for unavailable dishes, the assistant message is saved, and the response carries the reply, suggestion cards, option chips, the current cart and the saved preferences (which the UI shows as its active filters).

**Graph state** (`app/llm/state.py`): messages; cafe context, cafe info and menu summary; the query, tapped options, cart lines and intent; the saved preferences `dietary_preference`, `allergens`, `dietary_asked`, `allergens_asked`; per-turn analysis fields; retrieved items, `last_suggested`, response and options. Order type, table number and contact are not part of the graph: they are sent with the order request.

The checkpointer is in memory, keyed by session ID. Diet preference, allergens and the two "already asked" flags are saved to `sessions.preferences` after every turn and loaded on the next one; chat history is restored from `chat_messages` after a restart. The list of last suggested dishes is lost on restart; until new dishes are shown, today's specials stand in for it.

The Confirm step never runs in the graph: the frontend calls the order endpoint, which re-validates the cart and writes the order. UI quantity and special-request changes use the cart endpoints directly, with no LLM round trip.

## 4. Retrieval

1. The input model turns the request into a search query; the diet preference, declared allergens and an optional price ceiling come from state.
2. SQL filters: the session's cafe, `is_available = true`, not deleted, an allowed `diet_label` once a diet is set (`veg` → veg; `egg` → veg, egg; `non_veg` → veg, egg, non_veg; `unclear` items are hidden), no declared allergen in the `allergens` column or as a whole word in the description (shared vocabulary in `app/core/dietary.py`), and `price < ceiling` when the customer asked for something cheaper.
3. A request for today's specials skips the search and returns the day's specials (`services/specials_service.py`) instead.
4. Otherwise rank by cosine distance on a `halfvec` HNSW index (`hnsw.iterative_scan = strict_order` so filters never cut the result short) and return the top `RETRIEVAL_TOP_K` (default 5) with price and diet fields.

If the query embedding fails (provider down, out of quota, every key limited), `MenuRetriever` falls back to a word search: the same SQL filters, then dishes ranked in Python by the words they share with the query (name counts most, then category, then description, with a few related words such as "drink" → coffee, tea). The customer still gets an answer; only the ranking is simpler.

Query embeddings are cached in memory (`lru_cache`, 512 entries), because many customers send the same text from the starter buttons.

One embedding per item, built from the text `Name / Category / Description / Allergens` (`menu_service.build_embedding_text`). There is no chunking: a dish is already a short, self-contained record, and one vector per dish means a search result is always a whole dish.

## 5. Cart mutation and concurrency

1. The frontend reads the cart and its integer `version`.
2. Quantity steppers and special-request fields call `PATCH /api/v1/cart/{session_id}` with the desired line values and `expected_version`.
3. In a database transaction, the backend locks the cart row (`SELECT ... FOR UPDATE`), checks that the stored version still equals `expected_version`, validates the item (same cafe, available, not deleted) and quantity (`CART_MAX_QUANTITY`), and increments the version on success. Totals are computed from database prices on every read.
4. If two updates race, only the first update against a given version succeeds. The other receives `409` with the latest cart/version and the frontend refreshes/reconciles rather than silently overwriting newer state.
5. Lines whose dish became unavailable or was removed from the menu stay in the cart as `unavailable_lines`: they are excluded from the total and block ordering until removed.

Cart changes made by chat use the same service and the same version check.

## 6. Order placement and idempotency

1. Frontend sends session id, order type, table number (dine-in) or name and phone (takeaway), the browser's random `device_id`, the cart version, and a unique `Idempotency-Key` for the confirmation attempt.
2. In one database transaction the backend locks the session row, then checks whether that key was already used by the session: the same request returns the original order, a different request returns `409`.
3. It checks the session is active, locks the cart, rejects an empty cart (`422`) or a stale `cart_version` (`409` with the current cart), re-checks availability (`409 item_unavailable` with the lines to remove), checks that a dine-in table is free (below), recomputes prices from the DB, and inserts `orders`, `order_items` (name and price snapshots) and the idempotency record. The cart is emptied and the session marked `completed` in the same transaction.
4. A failed placement records no idempotency result. A unique-constraint race on the key is answered by replaying the stored order.
5. The response includes a per-order `access_token`. The customer uses it (`X-Order-Token`) to read the order and, while it is still `placed`, to cancel it within `ORDER_CANCEL_WINDOW_SECONDS` (default 120) or change its allergies within `ORDER_ALLERGY_EDIT_WINDOW_SECONDS` (default 30, plus 2 seconds for network delay). Both windows are measured with the database clock; the response carries the deadlines and the server time, so the countdowns don't depend on the phone's clock.

**Table lock.** A dine-in table is held by the customer with an open (`placed`, `preparing` or `ready`) order there from the last `TABLE_HOLD_HOURS` (default 2). The same session or the same `device_id` may order at it again; anyone else gets `409 table_in_use`. A Postgres advisory lock per cafe and table makes two customers claiming it at the same moment take turns.

The unique idempotency constraint is the final protection against duplicate orders when the user retries after a timeout or double-clicks Confirm.

## 7. Session and staff security

A UUID session ID is an opaque, hard-to-guess identifier, not authentication by itself. Every customer request validates the session (active, not closed, completed or expired after `SESSION_IDLE_TTL_MINUTES` idle), and all cart/order reads and writes are scoped to it. Chat, session creation, cart, order and staff-login routes are rate-limited (in memory, single worker). Placed orders are read, cancelled or have their allergies edited only with their access token.

Staff log in with a username and password (`POST /api/v1/staff/login`, salted scrypt hashes in `staff_users`, created with `scripts/seed_staff.py`) and receive a JWT scoped to their cafe. Staff login is disabled (`503`) until `JWT_SECRET_KEY` is set to a strong secret (at least 32 characters).

Every staff request goes through `get_staff_cafe_id`: it verifies the token, loads the account from `staff_users` by its username, and rejects the request (`401`) if the account no longer exists or now belongs to a different cafe than the token says. The cafe from the database row is what every staff query filters on, so one cafe's staff get `404` for another cafe's orders and dishes. Staff responses never include a customer's order token, and for takeaway they carry only the first name and the last 4 digits of the phone number.

## 7a. Staff portal and order updates

The staff page (`/staff`) has three tabs: **Orders** (status filters, moves along `placed → preparing → ready → completed` as allowed by the backend, a `409` reloads the list), **Menu** (availability switches, updated optimistically and rolled back on error) and **Needs Review** (inferred diet data). It polls every 15 seconds.

When an order is placed, the allergies the customer declared in that visit (`sessions.preferences.allergens`) are copied to `orders.declared_allergens`. Staff order responses include them, plus each item's allergens from `menu_items`, so the kitchen sees clashes; the customer sees the same list on the confirmation screen, where it can be changed for 30 seconds, and in My Orders.

The customer page polls `GET /api/v1/orders/{id}` (with the order's token) every 15 seconds and on returning to the tab, for this device's active orders from the last 6 hours (at most 5), backing off when the server is unreachable. A status change shows an in-app notification, adds the message to the chat, and updates My Orders; the last seen status is kept with the order in local storage so a reload doesn't repeat it.

## 8. Data retention

`scripts/cleanup_retention.py` (supports `--dry-run`) applies `RETENTION_DAYS` (default 30): it deletes old chat messages and fallback logs, deletes old sessions that never ordered with their carts, clears `orders.contact`, `orders.customer_name` and `orders.declared_allergens`, and clears `sessions.preferences` of sessions idle for the period. Order records stay. The cleanup currently fails on takeaway orders older than the period (see `data-model.md` §4). It should run on a schedule; decide and document any operational or legal exception before launch.

## 9. Model routing

`backend/app/config/llm_models.yaml` holds an ordered list (provider, model, API key variable): `openai/gpt-oss-120b` and `openai/gpt-oss-20b` on Groq, then `nvidia/nemotron-3.5-super-vl:free` on OpenRouter. Models of `PRIMARY_LLM_PROVIDER` (default `groq`) are always tried first. One timeout, `LLM_TIMEOUT_SECONDS`, applies to every model. The router tries each in turn on a rate or token limit, timeout, connection error, 5xx or badly formed answer, reuses one client per model and key, and logs every fallback to `llm_fallback_log`. `GROQ_API_KEY` and `OPENROUTER_API_KEY` can each hold several keys separated by commas: when a key is limited or rejected, the same model is tried with the next key before the router moves to the next model, and later calls start from the key that last worked. Query and menu embeddings use the OpenRouter keys the same way. Both providers apply limits per account, not per key, so extra keys from one account add no capacity. If all fail, `/chat` answers `503` with "Unable to process your message right now. Please try again."

## 10. Guardrails

Lightweight code checks, with no extra model call: regex patterns for injection and profanity, two judgements the input model makes in its normal answer (manipulation and off-topic), and validation of the reply against the menu. Details in `conversation-design.md`.

## 11. Tech choices and rationale

| Choice | Why |
|---|---|
| pgvector over ChromaDB | Already using Postgres; one DB, one backup, joins between menu data and vectors |
| HNSW index (halfvec) | pgvector's HNSW index supports at most 2000 dimensions for `vector`, so the 2048-dimension embeddings are indexed as `halfvec`; benchmark against exact search on the actual menu |
| LangGraph | Each message is routed by intent through a small state machine, and the checkpointer keeps the state of each visit |
| FastAPI | Async, typed, auto-generated `/docs` |
| Groq, then OpenRouter | Fast inference and a free tier on Groq; a second provider keeps chat working when Groq is limited |
| OpenRouter embeddings | One API for embeddings; a word search covers outages |

## 12. Deployment

| Part | Where | Notes |
|---|---|---|
| Frontend | Vercel | Deploys automatically from `main`. `NEXT_PUBLIC_API_URL` points at the Render backend |
| Backend | Render (free tier) | Deployed by hand (**Manual Deploy**) from `main`. `CORS_ORIGINS` must include the Vercel domain. Secrets via environment variables |
| Database | Neon (Postgres + pgvector) | Migrated with `alembic upgrade head`; menu loaded with the ingestion scripts |
| Local development | Docker | `backend/docker-compose.yml` runs Postgres + pgvector on port 53257 |

The free Render instance sleeps after inactivity, so the first request can take about a minute. The frontend retries the first call (`GET /cafes`) every 3 seconds for up to 90 seconds, explains the wait with a progress bar after 5 seconds, and only then shows a "Retry connection" button.

A route that exists in the code but answers `404 Not Found` in production usually means Render has not deployed the latest commit.
