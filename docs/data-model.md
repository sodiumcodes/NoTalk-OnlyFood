# Data Model

## 1. Excel menu specification

Each `.xlsx` in `data/` contains `Cafe`, `Menu`, and `Column Guide` (ignored):

**`Cafe` sheet:** `cafe_id`, `cafe_name`, `tagline`, `cuisine`, `location` (1 row per file).

Optional `Cafe` columns, stored together in `cafes.info`: `opening_hours`, `wifi` (`yes` / `no`), `parking`, `restroom`, `charging_points`, `seating`, `payment_methods`. A blank or absent column means "not listed". The Wi-Fi password is never stored. Re-ingesting replaces `cafes.info` with what the sheet says. `location` is stored but the bot does not state it.

**`Menu` sheet:**

| Column | Required | Notes |
|---|---|---|
| `cafe_id` | **Yes** | Must match `Cafe` sheet |
| `cafe_name` | **Yes** | Display name |
| `name` | **Yes** | Unique per `(cafe_id, name)` |
| `description` | **Yes** | Free text; carries diet, spice, and ingredient details |
| `price` | **Yes** | Number > 0 |
| `category` | No | e.g., Beverages, Tiffin & Breakfast |
| `allergens` | No | Comma-separated; blank stored as `NULL` (not specified) |
| `is_available` | **Yes** | Boolean (`TRUE` / `FALSE`) |
| `url` | No | Illustrative dish image URL |

Validation: reject a bad file as a whole with file and row errors; other valid files still load.

## 2. Provided versus inferred data

Diet classification (`diet_label`: `veg` / `non_veg` / `egg` / `unclear`, plus `diet_reason`) is inferred from the description by the LLM during ingestion, recorded in `inferred_fields`, and flagged with `needs_review = true`. Items whose description mentions a known allergen missing from `allergens` are also flagged for review.

When staff mark an item reviewed (`needs_review = false`), they have checked every field shown to them, so `inferred_fields` is cleared to `{}`. An edit that leaves the item under review only removes the edited fields from `inferred_fields`.

## 3. Postgres schema

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE cafes (
  cafe_id     TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  tagline     TEXT,
  cuisine     TEXT,
  location    TEXT,
  info        JSONB,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE staff_users (
  id             SERIAL PRIMARY KEY,
  cafe_id        TEXT NOT NULL REFERENCES cafes(cafe_id) ON DELETE CASCADE,
  username       TEXT NOT NULL UNIQUE,
  password_hash  TEXT NOT NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE menu_items (
  id               SERIAL PRIMARY KEY,
  cafe_id          TEXT NOT NULL REFERENCES cafes(cafe_id) ON DELETE CASCADE,
  name             TEXT NOT NULL,
  description      TEXT NOT NULL,
  price            NUMERIC(10,2) NOT NULL CHECK (price >= 0),
  category         TEXT,
  image_url        TEXT,
  diet_label       TEXT NOT NULL DEFAULT 'unclear' CHECK (diet_label IN ('veg','non_veg','egg','unclear')),
  diet_reason      TEXT,
  allergens        TEXT[],
  is_available     BOOLEAN NOT NULL DEFAULT TRUE,
  inferred_fields  TEXT[] NOT NULL DEFAULT '{}',   -- e.g. {'diet_label'}
  needs_review     BOOLEAN NOT NULL DEFAULT FALSE,
  content_hash     TEXT NOT NULL,                  -- detects text changes for re-embedding
  deleted_at       TIMESTAMPTZ,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_menu_items_cafe_active_name ON menu_items (cafe_id, name) WHERE deleted_at IS NULL;

CREATE TABLE menu_embeddings (
  item_id        INT PRIMARY KEY REFERENCES menu_items(id) ON DELETE CASCADE,
  embedded_text  TEXT NOT NULL,
  model          TEXT NOT NULL,
  embedding      vector(2048) NOT NULL         -- dimension must match EMBEDDING_DIM
);
-- HNSW supports at most 2000 dimensions for vector, so the index casts to halfvec.
CREATE INDEX ix_menu_embeddings_hnsw ON menu_embeddings
  USING hnsw ((embedding::halfvec(2048)) halfvec_cosine_ops);

CREATE TABLE sessions (
  id           UUID PRIMARY KEY,
  cafe_id      TEXT NOT NULL REFERENCES cafes(cafe_id),
  status       VARCHAR(20) NOT NULL DEFAULT 'active'
               CHECK (status IN ('active','completed','closed','expired')),
  preferences  JSONB,                          -- dietary_preference, allergens, dietary_asked, allergens_asked
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_active  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE chat_messages (
  id          BIGSERIAL PRIMARY KEY,
  session_id  UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  role        TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content     TEXT NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE carts (
  session_id  UUID PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
  state       JSONB NOT NULL DEFAULT '{}',  -- {"lines": [{item_id, quantity, special_request}]}
  version     INTEGER NOT NULL DEFAULT 1, -- incremented on every successful cart mutation
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE orders (
  id            SERIAL PRIMARY KEY,
  session_id    UUID REFERENCES sessions(id) ON DELETE SET NULL,
  cafe_id       TEXT REFERENCES cafes(cafe_id) ON DELETE SET NULL,
  cafe_name     TEXT,              -- snapshot
  access_token  TEXT NOT NULL DEFAULT '',  -- customer reads, cancels or edits allergies with it (X-Order-Token)
  order_type    TEXT NOT NULL CHECK (order_type IN ('dine_in','takeaway')),
  table_number  TEXT,              -- required for dine_in
  contact       TEXT,              -- phone number, required for takeaway (staff see only the last 4 digits)
  customer_name TEXT,              -- takeaway customer's name (staff see only the first name)
  device_id     UUID,              -- browser's random id; lets a returning customer reuse their own table
  status        TEXT NOT NULL DEFAULT 'placed'
                CHECK (status IN ('placed','preparing','ready','completed','cancelled')),
  total_amount  NUMERIC(10,2) NOT NULL CHECK (total_amount >= 0),
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  cancelled_at  TIMESTAMPTZ,
  declared_allergens TEXT[],       -- the customer's declared allergies, copied at placement for the kitchen
  CHECK ((order_type = 'dine_in' AND table_number IS NOT NULL AND contact IS NULL)
      OR (order_type = 'takeaway' AND contact IS NOT NULL AND table_number IS NULL))
);

-- One successful order per idempotency key within a customer session.
CREATE TABLE order_idempotency (
  id               BIGSERIAL PRIMARY KEY,
  session_id       UUID NOT NULL REFERENCES sessions(id),
  idempotency_key  TEXT NOT NULL,
  request_hash     TEXT NOT NULL, -- detects key reuse with a different request
  order_id         INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (session_id, idempotency_key),
  UNIQUE (order_id)
);

CREATE TABLE order_items (
  id               SERIAL PRIMARY KEY,
  order_id         INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  menu_item_id     INT REFERENCES menu_items(id) ON DELETE SET NULL,
  item_name        TEXT NOT NULL,          -- snapshot
  unit_price       NUMERIC(10,2) NOT NULL CHECK (unit_price >= 0), -- snapshot
  quantity         INT NOT NULL CHECK (quantity > 0),
  special_request  TEXT,                   -- flagged for staff, not guaranteed
  line_total       NUMERIC(10,2) NOT NULL CHECK (line_total >= 0),
  CHECK (line_total = unit_price * quantity)
);

CREATE TABLE llm_fallback_log (
  id          BIGSERIAL PRIMARY KEY,
  from_model  TEXT NOT NULL,
  to_model    TEXT,
  reason      TEXT NOT NULL,     -- error class name, e.g. RateLimitError
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Other indexes: `sessions (cafe_id)`, `chat_messages (session_id, created_at)`, and on `orders`: `(status, created_at)`, `(session_id, created_at)`, `(cafe_id, created_at)` and a partial index on `(cafe_id, table_number)` for open dine-in orders, used by the table lock.

## 4. Notes

- **Re-embedding:** compare `content_hash` of (name, category, description, allergens). Changing `is_available`, `price`, `image_url`, or `diet_label` never triggers re-embedding. After a staff update (`updated_at` differs from `created_at`) a background task re-embeds the item if its embedding is missing or out of date; the old embedding stays until the new one is saved. Once the check succeeds, `created_at` is set equal to `updated_at`, so on `menu_items` it marks the last checked update rather than when the item was first added; a failed check leaves them different. Ingestion keeps old embeddings and reports how many items need `generate_embeddings`.
- **Snapshots:** `order_items` stores name and price at order time, so later menu edits don't alter past orders.
- **Totals:** `line_total = unit_price * quantity` and `total_amount = sum(line_total)`, computed in Python from DB prices.
- **Cart concurrency:** every successful cart mutation increments `carts.version`. The API requires `expected_version`; in a transaction the cart row is locked (`FOR UPDATE`) and the version compared. A mismatch means the client is stale and receives `409` with the latest cart. The cart row is created on first use with `INSERT ... ON CONFLICT DO NOTHING`.
- **Order idempotency:** the unique `(session_id, idempotency_key)` constraint prevents duplicate successful orders. A hash of the normalized request is stored; same key + same request rebuilds the response from the stored order, while same key + different request returns `409`. The order, order items, idempotency record, emptied cart and `completed` session status are written in one transaction.
- **Table lock:** no extra table. A dine-in order is refused while another customer's open order from the last `TABLE_HOLD_HOURS` (default 2) has the same cafe and table; `session_id` or `device_id` identifies the same customer.
- **Retention:** `RETENTION_DAYS` (default 30). `scripts/cleanup_retention.py` deletes older `chat_messages` and `llm_fallback_log` rows, deletes older carts and older sessions that never placed an order, clears `orders.contact`, `orders.customer_name` and `orders.declared_allergens`, and clears `sessions.preferences` (allergy and diet answers) once a session has been idle for the period. Order and order-item records are kept. Run it on a schedule; document any exception before launch.
- **Known issue, retention of takeaway orders:** clearing `orders.contact` breaks the check that a takeaway order has a contact, so the cleanup fails and rolls back completely once a takeaway order is older than the period. The check has to allow a cleared contact before the job can be relied on.
- **Embedding dimension:** `EMBEDDING_DIM` is 2048. Changing embedding models requires altering the vector column and index and re-embedding everything.
- **Embedded text:** `Name: … / Category: … / Description: … / Allergens: …`, built by `menu_service.build_embedding_text`; blank optional values are written as "Not specified".
- **HNSW:** the index is an implementation choice, not a requirement. Queries set `hnsw.iterative_scan = strict_order` so the cafe, availability, diet and allergen filters never shrink the result below `RETRIEVAL_TOP_K`. This needs pgvector 0.8 or newer. Benchmark against exact vector search on a representative menu before launch; for a few hundred items, exact search may be adequate.
- **No embeddings available:** if a query can't be embedded, search falls back to matching words over the same filtered rows (`architecture.md` §4), so `menu_embeddings` is not needed to answer.
