# No Talk Only Food

A chat-first ordering assistant for multiple cafes. A customer picks the cafe they are sitting in, chats to find something to eat, reviews the cart, confirms any allergies and places the order. The bot's job ends the moment the order is placed: staff share the final bill and payment QR in person.

**Live stack:** Next.js frontend on Vercel, FastAPI backend on Render (free tier), PostgreSQL + pgvector on Neon.

## Features

**Customer**
- **Five cafes, one app.** A cafe picker opens the chat, and each cafe has its own address (`/wok-and-whisk`). Switching cafe from the header dropdown opens straight on "Welcome to &lt;cafe&gt;!" without asking again.
- **Per-cafe look.** On desktop each cafe has its own theme colour (buttons, chat bubbles, bot avatar, page tint). Phones keep the house theme.
- **Today's specials** as dish cards when a cafe opens, then starter buttons that fit that cafe's menu (for example "Suggest a dosa" at Filter & Flame, "Show me your best desserts" at Cocoa & Crumb).
- **Natural-language search.** "Something spicy and vegetarian under 250" runs semantic search over the menu, filtered by structured data (cafe, availability, diet, declared allergens, and a price ceiling when the customer asks for something cheaper). If the embedding provider is down, a plain word search over the same filtered dishes takes over.
- **Cart** with quantity steppers and per-dish special requests, edited directly without an LLM round trip and protected by optimistic version checks.
- **Allergy check at checkout.** "Review & Order" shows each dish's listed allergens next to a list of allergens to avoid; dishes that clash are highlighted.
- **Your allergies, always visible.** The allergies a customer declares (at checkout or in chat) show as "Your allergies: …" above the chat box on phones and in the cart panel on desktop, with an Edit button. They are copied onto the order, shown on the confirmation screen and in My Orders, and passed to the kitchen. For 30 seconds after ordering they can still be changed from the confirmation screen, with a countdown next to the button.
- **Order updates.** When staff move an order to preparing, ready or completed, the customer gets an in-app notification ("Order #12 is ready! Kindly collect it from the counter.", or that staff will bring it to their table for dine-in), the order screen and My Orders update, and the cancel option disappears once the kitchen has started.
- **Dine-in or takeaway** order form (table 1 to 50, or name and phone). A table is held by the customer who has an open order there, so nobody else can order to it by mistake.
- **Safe ordering:** idempotent order placement, a short window to cancel an order, and "My Orders" to look back at orders from this device.
- **Cold-start friendly.** The free Render backend sleeps when idle. The page retries quietly for up to 90 seconds, shows a progress bar and a "waking up" note after 5 seconds, and offers a "Retry connection" button only if the server is still down.

**Staff** (`/staff`)
- **One cafe per login.** Each staff account belongs to exactly one cafe and only ever sees that cafe's orders and menu; the account is re-checked against the database on every request.
- **Orders.** Live order cards (refreshed every 15 seconds, new orders highlighted, waiting count in the browser tab) with filters by status, and one-tap moves from placed to preparing, ready and completed. Each card shows the customer's declared allergies and every dish's allergens, and flags dishes that contain a declared allergen. For takeaway, staff see only the first name and the last 4 digits of the phone number.
- **Menu.** Search, filter and switch dishes available or unavailable, grouped by category, with their allergens.
- **Needs Review.** Dishes whose diet label was inferred by the AI, allergens first. "Looks right" confirms the dish as it is; "Edit" corrects allergens, diet, diet reason or category.

**Try the staff portal:** open `/staff` and sign in as `filterflame.staff` with password `Tamarind-Velvet5609%` (Filter & Flame).

## How the chat works

1. The customer asks for something in chat.
2. The bot searches the menu (pgvector semantic search plus exact database filters) and suggests available dishes as cards.
3. The customer adds dishes from the cards or by chat, with optional special requests.
4. "Review & Order" opens the allergy check, then the order form with the summary. Totals always come from backend code, never from the LLM.
5. The customer presses **Confirm order**, a real button that calls the backend. LLM text can never place an order.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | Next.js 14 (App Router, JavaScript) + Tailwind CSS, hosted on Vercel |
| Backend | FastAPI, hosted on Render |
| Orchestration | LangGraph (state machine) |
| LLM | Two Groq models, then one on OpenRouter, behind `llm_router` with API key rotation and model fallback (`backend/app/config/llm_models.yaml`) |
| Embeddings | OpenRouter, 2048 dimensions, one vector per dish, indexed as pgvector `halfvec` (HNSW) |
| Database | PostgreSQL + pgvector (Neon in production, Docker locally) |
| Menu source | One Excel workbook per cafe in `data/` |

## Repository layout

```
cafe-chatbot/
├── README.md
├── docs/                 # PRD, architecture, data model, API spec, conversation design, evaluation
├── backend/
│   ├── app/              # FastAPI app: api/, llm/ (LangGraph graph, nodes, router), services/, database/
│   ├── alembic/          # database migrations
│   ├── scripts/          # ingest_menu, generate_embeddings, seed_staff, fix_menu_diet_data, cleanup_retention
│   ├── tests/            # pytest unit tests and e2e tests
│   ├── docker-compose.yml  # local Postgres with pgvector (port 53257)
│   └── .env.example
├── frontend/
│   ├── src/app/          # ordering page (also served at /<cafe-slug>) and /staff
│   ├── src/components/   # chat, cards, cart, allergy check, order modal, history, order updates, staff portal
│   └── .env.example
├── design/               # design system and screen mock-ups
└── data/                 # one sample menu workbook per cafe (never real customer data)
```

## Prerequisites

- Python 3.11+ and Node.js 20+
- Docker (for local Postgres + pgvector 0.8 or newer, needed for `halfvec` and iterative index scans), or a hosted Postgres with pgvector such as Neon
- A Groq API key and an OpenRouter API key

## Environment variables

Backend: copy `backend/.env.example` to `backend/.env`. The important ones:

```
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:53257/cafe_chatbot
TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:53257/cafe_chatbot_test  # name must end in _test

GROQ_API_KEY=                        # one key, or several separated by commas
LLM_MODELS_CONFIG=app/config/llm_models.yaml

EMBEDDING_PROVIDER=openrouter
OPENROUTER_API_KEY=                  # one key, or several separated by commas
EMBEDDING_MODEL=
EMBEDDING_DIM=2048                   # must match the model and the pgvector column

JWT_SECRET_KEY=                      # >= 32 characters; staff login stays off until set
CORS_ORIGINS=["http://localhost:3000"]
ORDER_CANCEL_WINDOW_SECONDS=120
ORDER_ALLERGY_EDIT_WINDOW_SECONDS=30
SPECIALS_COUNT=4
CAFE_TIMEZONE=Asia/Kolkata
```

`backend/.env.example` also lists the LLM timeout, table hold time, rate limits, retention and retrieval settings.

Frontend: copy `frontend/.env.example` to `frontend/.env.local`:

```
NEXT_PUBLIC_API_URL=http://localhost:8000
```

## Setup and run locally

```bash
# 1. Database
cd backend
docker compose up -d                 # Postgres + pgvector on localhost:53257

# 2. Backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head                 # create tables and enable pgvector
uvicorn app.main:app --reload        # http://localhost:8000 (API docs at /docs)

# 3. Frontend
cd ../frontend
npm install
npm run dev                          # http://localhost:3000
```

## Loading or updating the menu

Each cafe workbook in `data/*.xlsx` has `Cafe`, `Menu` and `Column Guide` (ignored) sheets. Diet labels (`veg`, `non_veg`, `egg`, `unclear`) are inferred from descriptions during ingestion.

```bash
cd backend
python -m scripts.ingest_menu --dry-run   # validate all data/*.xlsx files first
python -m scripts.ingest_menu             # ingest all cafes and infer diet labels
python -m scripts.generate_embeddings     # embed new or changed dishes
python -m scripts.seed_staff              # one /staff login per cafe; prints each new password once
```

The AI's diet answer is only accepted when it names the dish it belongs to, so a reason can't land on the wrong dish. `python -m scripts.fix_menu_diet_data` (with `--dry-run` first) corrects labels found wrong in the December 2026 menu audit on databases loaded before that fix.

Ingestion is idempotent per `(cafe_id, name)` and runs each file in its own transaction. Dishes missing from a re-ingested sheet are marked unavailable rather than deleted. Dishes flagged `needs_review` appear in the `/staff` review queue. Toggling availability does not need re-embedding.

## Deployment

- **Frontend (Vercel):** set `NEXT_PUBLIC_API_URL` to the Render backend URL.
- **Backend (Render):** set the backend environment variables, including `DATABASE_URL` for Neon and `CORS_ORIGINS` with the Vercel domain. Render does not deploy on its own after a merge: use **Manual Deploy** to deploy the latest commit of `main`, or new routes will answer `404 Not Found`. Vercel deploys the frontend automatically.
- **Database (Neon):** run `alembic upgrade head` and the menu scripts against the Neon database. `alembic upgrade head` is needed after every deploy that adds a migration (for example the one that stores declared allergies on orders).
- The free Render instance sleeps after inactivity; the first request can take about a minute, which the frontend handles as described above.

## Tests

```bash
cd backend
python -m pytest              # unit tests (e2e tests are skipped by default)
python -m pytest -m e2e       # end-to-end tests; need TEST_DATABASE_URL and a migrated _test database
```

See [docs/evaluation.md](docs/evaluation.md) for the evaluation plan and [frontend/README.md](frontend/README.md) for the manual UI checklist.

## Key design rules

- Availability, price and dietary data come from Postgres, never from the LLM or from embeddings.
- The LLM never calculates prices or totals.
- Only a button and its endpoint place an order; LLM text never does.
- If a field is empty, the bot says it is not specified and to check with staff. No allergy guarantees.
- Every dish and price in a bot reply is validated against the database before it is shown.

## Documentation

- [PRD](docs/prd.md)
- [Architecture](docs/architecture.md)
- [Data model](docs/data-model.md)
- [API spec](docs/api-spec.md)
- [Conversation design](docs/conversation-design.md)
- [Evaluation plan](docs/evaluation.md)

## Data retention

Run the retention cleanup daily (cron or Windows Task Scheduler) from `backend/`:

```bash
python -m scripts.cleanup_retention
```

It deletes chat messages, fallback logs, old carts and sessions that never ordered, and clears order contact details and names, allergies saved on orders and saved preferences after `RETENTION_DAYS` (30). Use `--dry-run` to see the counts first.

**Known issue:** the cleanup currently fails once a takeaway order is older than the retention period, because the database requires a phone number on every takeaway order. See [docs/data-model.md](docs/data-model.md#4-notes).
