# Product Requirements Document (PRD)

**Product:** Cafe Ordering Chatbot (v1)
**Status:** v1 built; this document describes it

## 1. Overview

**No Talk Only Food** is a chat-only ordering assistant supporting multiple cafes. Customers pick a cafe (via a table QR link such as `/filter-and-flame`, or the cafe picker; older `?cafe=CAFE002` links still work) and order by chatting with the bot instead of using an app or waiting for staff. The bot's responsibility ends when the order is placed; billing and payment happen outside the system, handled by staff.

## 2. Goals

- Let a customer go from "I'm hungry" to a placed order using natural language only.
- Suggest relevant, currently available dishes accurately.
- Present a clear, correct order summary before the order is placed.
- Give staff a reliable list of incoming orders.
- Be safe about allergens and dietary claims: only state what the data says.

## 3. Non-goals (out of scope for v1)

Payments and QR generation, user accounts/login, loyalty, multi-branch support, voice, delivery tracking, recommendations based on history, multilingual support, multi-order sessions or consolidated billing.

## 4. Users

- **Customer:** anyone visiting the cafe (dine-in or takeaway). Anonymous, no login.
- **Staff:** cafe employees who view/update orders, manage availability, and review menu data. (Secondary user, minimal UI.)

**Scope:** multiple independent cafes (each with its own menu, sessions, orders, and staff login).

## 5. User flow

1. **Request:** customer states a need in chat.
2. **Suggest:** bot checks availability and suggests matching items.
3. **Select:** customer chooses one or more dishes, quantities, optional special requests.
4. **Summary:** bot shows a receipt-style summary: item, special requests, quantity, unit price, line total, final amount.
5. **Decision:**
   - **Confirm:** customer presses the Confirm button, the order is placed, and a confirmation screen says staff will share the final bill and payment QR.
   - **Change:** customer asks for changes or special requests, and the flow returns to step 2.

Order identification: dine-in requires a table number (1 to 50); takeaway requires a name and a phone number. This exists only so staff can find the customer.

## 6. Functional requirements

### Chat and menu
- FR-1: Accept free-text requests in English.
- FR-2: Retrieve candidates via semantic search, filtered first by structured fields (cafe, available, diet, declared allergens, price ceiling).
- FR-3: Only suggest items that are currently available. If an item in the cart becomes unavailable, it is shown as unavailable, excluded from the total and blocks ordering until the customer removes it; the bot can suggest alternatives.
- FR-4: Handle vague requests ("something light") by suggesting options or asking at most one clarifying question.
- FR-4a: Open each visit with today's specials, a daily pick of available dishes from the cafe's own menu.
- FR-5: Politely decline requests for items not on the menu and off-topic questions.

### Cart and summary
- FR-6: Maintain a cart per anonymous session (items, quantities, per-item special requests), persisted server-side.
- FR-7: Compute all prices and totals in backend code from database prices.
- FR-8: Special requests are stored as free text per item, flagged for staff, and never promised as guaranteed.
- FR-9: Show the summary with all required details before confirmation.
- FR-9a: UI quantity and special-request edits update the persisted cart through a dedicated backend cart mutation endpoint, without an LLM round trip.
- FR-9b: Cart mutations use optimistic concurrency control; stale updates are rejected and the client refreshes the current cart.

### Order placement
- FR-10: Order placement happens only via an explicit Confirm action calling a backend endpoint.
- FR-11: Re-validate availability and prices at confirmation time and use database prices.
- FR-12: Require order type (dine-in/takeaway) and the matching details (table number, or name and phone) before placing.
- FR-12a: A dine-in table is held by the customer with an open order there (up to 2 hours); another customer can't order to it.
- FR-13: Confirmation screen states staff will share the final bill and payment QR.
- FR-13a: Order confirmation is idempotent; retries of the same confirmation request must return the original order rather than create duplicates.

### Staff
- FR-14: Staff can list incoming orders and move them forward: placed, preparing, ready, completed. For takeaway they see only the first name and the last 4 digits of the phone number.
- FR-14a: Customers can cancel their own order while it is still `placed`, within a short window (default 120 seconds).
- FR-15: Staff can toggle item availability without re-embedding.
- FR-16: Staff can see menu items flagged for review (inferred fields, especially allergens). Confirming an item ("Looks right") marks every field on it as checked; editing changes only the fields staff touched, and a diet reason or category can be cleared.
- FR-16a: Each staff account belongs to one cafe and can only see and change that cafe's orders and menu.
- FR-16b: Staff see the customer's declared allergies on each order and each dish's allergens, with dishes that contain a declared allergen flagged.
- FR-16c: Customers get an in-app notification when staff move their order to preparing, ready (collect from the counter, or staff will bring it to the table) or completed.
- FR-16d: Customers can always see the allergies they declared, edit them any time before ordering, and see them on their placed orders. On a placed order they can be changed for 30 seconds, while it is still `placed`.

### Menu ingestion
- FR-17: Menus loaded from per-cafe Excel workbooks in `data/*.xlsx` (`Cafe` and `Menu` sheets; `Column Guide` ignored).
- FR-18: Menu columns: `cafe_id`, `cafe_name`, `name`, `description`, `price`, `category`, `allergens`, `is_available`, `url`.
- FR-19: Diet classification (`veg`, `non_veg`, `egg`, `unclear`) and reason are inferred from the description by the LLM during ingestion, stored internally, and marked **inferred** for staff review.
- FR-20: The ingestion script is validating, idempotent, and re-runnable (`--dry-run` supported); embeddings regenerate only when semantic text (`name`, `category`, `description`, `allergens`) changes.

### Safety and guardrails
- FR-21: Input guardrails without an extra model call: prompt-injection patterns, profanity filter and length limit in code; reworded manipulation and off-topic messages recognised by the input model.
- FR-22: Output guardrails: every dish and price in a response is validated against the database; no invented items; no medical or allergy guarantees; stay on topic.
- FR-23: If a data field is empty, the bot says "not specified, please check with staff."

### Reliability
- FR-24: `llm_router` falls back across an ordered list of models/providers on rate limits, timeouts, connection errors or 5xx, and logs every fallback. Each provider can have several API keys; a limited or rejected key is skipped before the model is changed.
- FR-25: If query embeddings are unavailable, menu search falls back to a word search with the same hard filters.

## 7. Non-functional requirements

- **Correctness:** zero tolerance for wrong totals; totals are deterministic code.
- **Latency:** typical bot reply under ~4 seconds on the free tier (target, not guarantee).
- **Availability under free-tier limits:** graceful degradation through model fallback, with a friendly error if all are exhausted.
- **Security:** API keys only in environment variables; staff log in with individual accounts and get a JWT scoped to their cafe; customer session IDs are identifiers, not authentication, so every request must validate and be scoped to its session; placed orders are read, cancelled or edited only with a per-order token; rate-limit chat, session creation, cart/order mutations and staff login. Role-based staff permissions are future hardening.
- **Concurrency:** concurrent cart changes must not silently overwrite newer state; use a cart version and reject stale writes.
- **Idempotency:** duplicate Confirm submissions/retries with the same idempotency key must not create multiple orders.
- **Privacy/retention:** retain chat messages and customer contact details for 30 days by default, then delete/anonymize them through a scheduled cleanup process. Make the period configurable and resolve any exceptions before launch.
- **Maintainability:** embedding provider and LLM provider each behind a small interface (`EmbeddingService`, `llm_router`).
- **Privacy:** contact details are used only for staff identification. Declared allergies are health data: they are copied onto the order only so the kitchen can see them, and cleared with contact details after the retention period.

## 8. Success metrics

- Order completion rate (sessions reaching Confirm / sessions with at least one item added).
- Retrieval quality on the evaluation set (see `evaluation.md`).
- Bill accuracy: 100% of orders match database prices.
- Hallucination rate: 0 invented dishes/prices reaching users.
- Fallback rate of LLM models (monitoring signal).
- Staff-reported mismatches (e.g., wrong orders).

## 9. Assumptions and risks

| Item | Notes |
|---|---|
| Groq free-tier limits | Several simultaneous users may hit limits; mitigated by `llm_router` (several keys, then other models). Limits are per account, so extra keys from one account add no capacity. |
| OpenRouter embeddings | Availability and cost vary; a word search takes over when they fail, with simpler ranking. |
| Messy menu data | LLM-inferred fields can be wrong; marked inferred, staff review required for allergens. |
| Allergen safety | Bot never guarantees; defers to staff when uncertain. |
| Cart update races | Optimistic version checks reject stale cart mutations; frontend refreshes current state. |
| Duplicate confirmation | Idempotency key plus a database uniqueness constraint prevents duplicate orders on retries. |
| Session misuse | UUIDs are not treated as authentication; enforce session scoping and rate limits. |
| Retention job failure | Known issue: the job fails once a takeaway order is older than the period (see `data-model.md` §4). Fix it, monitor the scheduled cleanup job and document the 30-day retention policy before launch. |

## 10. Roadmap

- **v1 (this PRD):** chat ordering, order placement, staff portal, order status updates and My Orders on the customer's device, menu ingestion.