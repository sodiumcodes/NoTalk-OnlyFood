# API Spec

FastAPI auto-generates interactive docs at `/docs`; this file records the contract. Base path: `/api/v1`. JSON everywhere.

**Auth:** customer endpoints use an anonymous `session_id` scoped to one cafe. A placed order is read, cancelled or has its allergies edited with its own `X-Order-Token`. Staff endpoints require a cafe-scoped JWT, `Authorization: Bearer <token>`, from `POST /api/v1/staff/login`.

## Customer endpoints

### `GET /api/v1/cafes`
List all configured cafes for the frontend picker / QR landing.
Response `200`: `[{ "id": "CAFE001", "name": "Juniper & Grain Cafe", "tagline": "...", "cuisine": "..." }]`

### `POST /api/v1/sessions`
Create an anonymous session scoped to a valid `cafe_id`. Rate-limited.
Request: `{ "cafe_id": "CAFE002" }`
Response `201`: `{ "session_id": "uuid", "cafe_id": "CAFE002" }`. Unknown cafe: `404`.

### `GET /api/v1/sessions/{session_id}`
Session status. Does not extend the session's idle timer.
Response `200`: `{ "session_id": "uuid", "cafe_id": "CAFE002", "status": "active" }`. `status` is `active`, `completed` (an order was placed), `closed` or `expired` (idle longer than `SESSION_IDLE_TTL_MINUTES`); `cafe_id` and `preferences` (same shape as in `/chat`) are only returned for an active session.

### `POST /api/v1/sessions/{session_id}/close`
Close the session (idempotent; a completed session stays completed).
Response `200`: `{ "session_id": "uuid", "status": "closed" }`

### `GET /api/v1/sessions/{session_id}/specials`
Today's specials for the session's cafe, as a list of the same objects as `suggestions` in `/chat`. The menu files do not mark specials, so `SPECIALS_COUNT` (4) available dishes are picked from the date in `CAFE_TIMEZONE`, from different categories where possible. They are the same for everyone all day, and the saved diet and allergies are filtered out as in a search. Errors: `404` unknown session, `409` completed or closed, `410` expired.

### `PUT /api/v1/sessions/{session_id}/allergies`
Save the allergies chosen at checkout, for example `{ "allergens": ["milk", "soy"] }`. The list is complete: it replaces the saved one, and `[]` means none. The chat uses the same list. Response `200`: the `preferences` object of `/chat`. Errors: `404`, `409` and `410` as for `/chat`, `422` invalid list, `429` (shares the cart limits).

### `GET /api/v1/sessions/{session_id}/messages?limit=50`
The most recent messages (`limit` 1 to 100), in chronological order.
Response `200`:
```json
{
  "session_id": "uuid",
  "messages": [
    { "id": 1, "role": "user", "content": "hi", "created_at": "2026-11-24T12:00:00Z" }
  ]
}
```

### `POST /api/v1/chat`
Send a user message through the input guardrails and the LangGraph flow.

Request:
```json
{
  "session_id": "uuid",
  "message": "something spicy",
  "selected_options": { "dietary": "veg", "allergens": ["peanuts"] }
}
```
`message` is trimmed and must be 1 to `MAX_MESSAGE_LENGTH` (500) characters. `selected_options` is optional and carries the option chips the customer tapped: `dietary` is one of `veg`, `egg`, `non_veg`, `no_preference`; `allergens` is a list of allergen names, or `["none"]` for no allergies. It replaces the saved list, because the chips show saved allergies already selected; allergies typed in chat are added instead. A tapped option wins over what the model reads from the message.

Response `200`:
```json
{
  "session_id": "uuid",
  "response": "Here are a few options...",
  "suggestions": [
    { "item_id": 12, "name": "Paneer Tikka", "price": 220.00, "diet_label": "veg", "allergens": ["milk"],
      "image_url": "https://...", "description": "Grilled spiced cottage cheese" }
  ],
  "options": {
    "key": "allergens",
    "type": "multi_select",
    "options": [ { "label": "Peanuts", "value": "peanuts" }, { "label": "None", "value": "none" } ]
  },
  "cart": { "session_id": "uuid", "version": 1, "lines": [], "total": 0.00, "unavailable_lines": [] },
  "preferences": { "dietary_preference": "veg", "allergens": ["peanuts"], "allergens_asked": true }
}
```
`suggestions` holds the retrieved dishes for a recommendation or "something cheaper"; for other answers only the dishes the reply names. `preferences` is what the backend saved, including answers typed in chat; the UI shows it as the active filters. `options` is `null` unless the bot is asking the diet question (`key: "dietary"`, `single_select`) or the allergy question (`key: "allergens"`, `multi_select`). `cart` is the current cart after any change made by chat.

A blocked message is answered, not rejected: injection attempts, profanity and off-topic questions return `200` with a fixed polite reply. Injection and profanity caught by code are not stored; off-topic messages and reworded injections, recognised by the input model, are. Errors: `422` empty or over-long message (or an unknown `dietary` value), `404` unknown session, `409` session completed or closed, `410` session expired, `429` rate limited, `503` all models unavailable or the turn failed.

### `GET /api/v1/cart/{session_id}`
Current cart, including its concurrency version.

Response:
```json
{
  "session_id": "uuid",
  "version": 4,
  "lines": [
    {
      "item_id": 12, "name": "Paneer Tikka", "quantity": 2,
      "unit_price": 220.00, "line_total": 440.00,
      "special_request": "less spicy", "allergens": ["milk"]
    }
  ],
  "total": 440.00,
  "unavailable_lines": [ { "item_id": 7, "name": "Cold Coffee" } ]
}
```
All numbers and the version are supplied by the backend. `unavailable_lines` holds cart lines that are sold out or off the menu. They are not part of `total`, block ordering, and are removed like any other line.

### `POST /api/v1/cart/{session_id}/items`
Add an item line or increment its quantity.
Request:
```json
{
  "item_id": 12,
  "quantity": 1,
  "special_request": "less spicy",
  "expected_version": 4
}
```
Response `200`: the cart. The item must belong to the session's cafe and be available; the line quantity may not exceed `CART_MAX_QUANTITY` (10).

### `PATCH /api/v1/cart/{session_id}`
Update a cart line directly from the UI. This endpoint is for quantity steppers and special-request fields; these deterministic mutations do not go through the LLM.

Request:
```json
{
  "item_id": 12,
  "quantity": 2,
  "special_request": "less spicy",
  "expected_version": 4
}
```
`quantity` is the desired quantity, not a delta. Set it to `0` to remove the item. `special_request` may be omitted to leave it unchanged; send an empty string to clear it. The backend validates the item and quantity limit and updates the cart only if `expected_version` matches the current version. Each successful mutation increments the version.

Response `200`: same cart shape as `GET /api/v1/cart/{session_id}`, with the new version. Errors: `404` unknown session/item, `409` stale cart version (`detail` is the current cart so the client can refresh and reconcile), `400` invalid quantity or item, `422` malformed request.

### `DELETE /api/v1/cart/{session_id}/items/{item_id}?expected_version=4`
Remove a line, including an unavailable one. Same as `PATCH` with `quantity: 0`: same response and errors.

All cart routes are rate-limited per session and per IP, and validate the session like `/chat`.

### `POST /api/v1/orders`
Explicit confirmation. The only way to place an order. The request must include an `Idempotency-Key` header (a unique client-generated key for this confirmation attempt). Repeating the same key for the same session and same request returns the original order; reusing it with a different request returns `409`.

Request:
```json
{
  "session_id": "uuid",
  "order_type": "dine_in",
  "cart_version": 4,
  "table_number": 7,
  "customer_name": null,
  "contact": null,
  "device_id": "uuid (optional)"
}
```
Rules: `dine_in` requires `table_number`, a whole number from 1 to 50 (`"7"` is accepted; `0`, `51`, `2.5`, `"abc"` get `422`). `takeaway` requires `customer_name` (trimmed, 1-50 characters) and `contact`, a phone number of 10-15 digits with an optional leading `+` (spaces, dashes and brackets are stripped). `device_id` is a random id the browser keeps across visits.

Table lock: a table is held by the customer who has an open (`placed`, `preparing` or `ready`) dine-in order there at the same cafe, placed in the last `TABLE_HOLD_HOURS` (2). The same session or the same `device_id` can order at it again; anyone else gets `409` with `detail` `{ "code": "table_in_use", "message": "Table 24 is already in use. Please check your table number.", "table_number": 24 }`. The table is free again once those orders are completed or cancelled, or 2 hours after the last of them was placed. Claims of one table are serialised with a Postgres advisory lock. `cart_version` must match the current cart version. Availability and prices are re-checked from the database. The order, order items and idempotency record are written in one transaction; the cart is emptied and the session becomes `completed`.

Response `201`:
```json
{
  "order_id": 101,
  "status": "placed",
  "order_type": "dine_in",
  "table_number": "7",
  "customer_name": null,
  "contact": null,
  "total": 440.00,
  "items": [
    { "menu_item_id": 12, "item_name": "Paneer Tikka", "unit_price": 220.00, "quantity": 2,
      "line_total": 440.00, "special_request": "less spicy" }
  ],
  "access_token": "opaque token",
  "created_at": "...",
  "cancelled_at": null,
  "cancel_deadline": "...",
  "allergy_edit_deadline": "...",
  "server_time": "...",
  "declared_allergens": ["milk"],
  "message": "Your order is placed. Our staff will share the final bill and payment QR with you."
}
```
Errors: `409` an item is no longer available (`detail` is `{ "code": "item_unavailable", "message": "...", "unavailable_items": [ { "item_id": 7, "name": "Cold Coffee" } ], "cart": { ... } }`), a stale `cart_version` (`detail` is the current cart), an idempotency key reused with a different request, a table another customer holds (`table_in_use`, above), or a session that is completed or closed; `410` session expired; `422` missing header, missing table or contact, or empty cart; `404` unknown session; `429` rate limited.

### `GET /api/v1/orders/{order_id}`
Read a placed order. Requires header `X-Order-Token: <access_token>`.
Response `200`: the order shape above. Errors: `401` missing token, `403` wrong token, `404` unknown order.

### `PUT /api/v1/orders/{order_id}/allergies`
Replace the allergies on an order that is still `placed`, within `ORDER_ALLERGY_EDIT_WINDOW_SECONDS` (30, plus 2 seconds for network delay) of placement. Requires `X-Order-Token`. Staff see the change on their next refresh.
Request: `{ "allergens": ["milk", "egg"] }` (the complete list; empty means none).
Response `200`: the order with the new `declared_allergens`. The visit's saved allergies are updated to match. Errors: `409` already being prepared, cancelled, or the window has passed, `401`/`403`/`404` as above, `422` invalid list, `429` rate limited.

### `POST /api/v1/orders/{order_id}/cancel`
Cancel an order that is still `placed`, within `ORDER_CANCEL_WINDOW_SECONDS` (120) of placement. Requires `X-Order-Token`. Idempotent for an already cancelled order.
Response `200`: the order with `status: "cancelled"`. Errors: `409` already being prepared or the window has passed, `401`/`403`/`404` as above.

## Staff endpoints (JWT Bearer scoped to the staff user's cafe)

Staff accounts are created with `scripts/seed_staff.py`. Every staff route only sees its own cafe's orders and menu: the account is looked up on each request, and a token whose account was removed or moved to another cafe gets `401`. Another cafe's orders and dishes answer `404`.

### `POST /api/v1/staff/login`
`{ "username": "...", "password": "..." }` → `{ "access_token": "...", "token_type": "bearer", "cafe_id": "CAFE001", "username": "..." }`. `401` on bad credentials. Rate-limited. `503` ("Staff login is disabled …") until `JWT_SECRET_KEY` is set on the server.

### `GET /api/v1/staff/orders?status=placed&limit=50&offset=0`
List orders (newest first, `limit` 1 to 100), with items, special requests, order type, table or contact.

### `GET /api/v1/staff/orders/{order_id}`
One order.

Staff order responses (list, detail and status change) carry `declared_allergens`, the allergies the customer declared during the visit (copied onto the order when it was placed; `[]` when none), and each item's `allergens` from the menu (`null` when the menu lists none). They never include the customer's `access_token` or the cancel and allergy-edit deadlines. For takeaway orders staff get only the first name in `customer_name` and the phone's last 4 digits in `contact` (`"•••• 4821"`); the full name and phone stay in the database and in the customer's own order view.

### `PATCH /api/v1/staff/orders/{order_id}`
`{ "status": "preparing" }`. Allowed moves: `placed → preparing | completed`, `preparing → ready | completed`, `ready → completed`. Any other move returns `409`.

### `GET /api/v1/staff/menu?limit=100&offset=0`
Menu items with their staff-facing fields (`limit` 1 to 200).

### `PATCH /api/v1/staff/menu/{item_id}/availability`
`{ "is_available": false }`. Availability is not part of the embedded text; a background task only creates an embedding if the dish's is missing or out of date.

### `GET /api/v1/staff/menu/review`
Items with `needs_review = true` and their inferred fields.

### `PATCH /api/v1/staff/menu/{item_id}`
Correct `allergens`, `diet_label`, `diet_reason` or `category`, and set `needs_review` (default `false`). Only the fields sent are changed: `{ "needs_review": false }` alone confirms the item as it is. Sending `diet_reason` or `category` as `null` or blank text clears it; `allergens: null` means "not specified" and `[]` means "none"; `diet_label` can't be cleared (use `"unclear"`).

`inferred_fields`: when the item ends up reviewed (`needs_review` false), it is cleared to `[]`, because staff have checked every field. If `needs_review` stays `true`, only the edited fields are removed. Changed semantic text is re-embedded in the background.

## Utility

### `GET /api/v1/health`
`{ "status": "ok", "db": "ok" }`, or `503` with `{ "status": "error", "db": "unavailable" }`.

## Error format

FastAPI's standard shape: `{ "detail": "message" }`, where `detail` is a string, a validation error list (`422`), or a structured object for the cart and order conflicts described above. Domain errors are mapped to status codes in one place, `app/errors/handlers.py`.

## Cross-cutting rules

- Rate limits (in memory, single worker): chat 10/min per session and 120/min per IP; session creation 30/min per IP; cart 30/min per session and 180/min per IP; orders 20/min per IP, shared by placing, reading, allergy edits and cancelling; staff login 5/min per IP. All are configurable. A `429` carries a `Retry-After` header.
- Message length limit (`MAX_MESSAGE_LENGTH`).
- CORS limited to `CORS_ORIGINS`.
- `session_id` is an opaque identifier, not proof of identity. It is a random UUID; every customer read/write validates the session and is scoped to it.
- Retention: `scripts/cleanup_retention.py` deletes chat messages and clears order contact details, names, order allergies and saved preferences after `RETENTION_DAYS` (30). See `data-model.md`, including a known issue with old takeaway orders.

## Planned

- `POST /api/v1/staff/menu/upload`: upload an Excel file and run the same ingestion as the CLI script. The CLI (`scripts/ingest_menu.py`) is the v1 path.
