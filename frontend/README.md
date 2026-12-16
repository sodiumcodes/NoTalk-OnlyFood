# No Talk Only Food - Frontend

Customer ordering app and staff page, built with Next.js 14 (App Router, JavaScript) and Tailwind CSS. Deployed on Vercel.

## Getting started

### 1. Environment
Copy `.env.example` to `.env.local` and set the FastAPI backend address (routes are under `/api/v1`):

```bash
cp .env.example .env.local
```

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 2. Run
```bash
npm install
npm run dev      # http://localhost:3000
npm run build    # production build check
```

## How the app is put together

| Path | What it is |
|---|---|
| `src/app/page.jsx` | The ordering page: cafe choice, chat, cart, checkout and cancel. Also served at `/<cafe-slug>` through `src/app/[cafeSlug]/page.jsx`. |
| `src/app/staff/page.jsx` | Staff portal: login, Orders / Menu / Needs Review tabs, 15 s polling |
| `src/components/StaffLogin.jsx`, `StaffHeader.jsx`, `StaffOrdersSection.jsx`, `StaffMenuAvailability.jsx`, `StaffReviewQueue.jsx` | Staff portal screens |
| `src/components/AllergyIndicator.jsx` | "Your allergies: …" strip with Edit (chat footer on phones, cart panel on desktop, orders) |
| `src/hooks/useOrderStatusWatcher.js`, `src/components/OrderStatusToasts.jsx` | Order status polling and in-app notifications |
| `src/components/ChatOpening.jsx` | Opening of every visit: welcome, cafe picker, today's specials, per-cafe starter buttons, and the "waking up" notice |
| `src/components/AllergyCheck.jsx` | Allergy pop-up shown by "Review & Order" |
| `src/components/OrderModal.jsx` | Dine-in / takeaway form and order confirmation |
| `src/hooks/useSession.js`, `useCart.js` | Session per cafe (kept in `localStorage`) and server-backed cart |
| `src/lib/api.js` | All backend calls, with timeouts and friendly errors |
| `src/app/globals.css` + `tailwind.config.js` | Design tokens. Brand colours are CSS variables, so each cafe can override them |

### Cafe themes
The current cafe's id is set on `<html data-cafe="CAFE00X">`. `globals.css` overrides the colour variables for each cafe at desktop width (1024px and up); phones keep the house theme.

| Cafe | Theme colour |
|---|---|
| Juniper & Grain Cafe (CAFE001) | House theme (`#9B441B`) |
| Filter & Flame (CAFE002) | Coffee-bean brown `#5A3825` |
| The Tandoor Table (CAFE003) | `#9A3B3B` |
| Wok & Whisk (CAFE004) | `#E27802` |
| Cocoa & Crumb (CAFE005) | `#A14F34` |

### Starter buttons
`STARTERS_BY_CAFE` in `ChatOpening.jsx` holds four quick questions per cafe that fit its menu. "What's popular?" is shared by all of them.

### Sleeping backend
The Render free tier sleeps when idle. Loading the cafes retries every 3 seconds for up to 90 seconds (20 seconds per try). After 5 seconds the chat shows "Our services are waking up…" with a progress bar and a seconds counter. If the server is still down after 90 seconds, a "Still waking up" card offers **Retry connection**.

---

## Manual test checklist

Check on desktop and on a phone-sized viewport (360px).

1. **Cold start**
   - Stop the backend and open the app. After about 5 seconds the waking-up note and progress bar appear.
   - Start the backend within 90 seconds: the cafe list appears by itself. Leave it stopped: the "Still waking up" card and **Retry connection** appear.

2. **Pick and switch cafes**
   - First visit: the welcome, "Select which cafe you are in" and the cafe buttons show. Picking one shows the cafe name, "Welcome to &lt;cafe&gt;!", today's specials and the starter buttons.
   - Switch cafe from the header dropdown: the chat opens straight on "Welcome to &lt;new cafe&gt;!" with that cafe's specials and starters.
   - On desktop the theme colour changes with the cafe (Add to cart buttons, bot avatar, your messages, send button, page tint). On a phone it stays the house theme.

3. **Browse via chat**
   - Type "What vegetarian dishes do you have?" or tap a starter. The typing indicator shows and the input is disabled while waiting; the reply comes with dish cards.

4. **Add via card or chat**
   - **Add to cart** on a card updates the cart at once, without an LLM round trip. Asking "add the second one" in chat works too.

5. **Edit the cart**
   - **+** / **-** change quantities, and totals come from the backend. A special request ("extra spicy, no onions") is saved on Enter or blur.

6. **Stale cart (two tabs)**
   - Open the same cafe in two tabs. Change the cart in tab A, then in tab B. Tab B gets HTTP 409 and shows "Cart was updated in another tab. We refreshed your cart."

7. **Allergy check**
   - Click **Review & Order**. The pop-up lists each dish's allergens next to the allergens to avoid; extra ones such as Sesame appear when a dish lists them.
   - Select one that a dish contains: the dish is highlighted. **Continue** saves the list and opens the order form.

8. **Dine-in and takeaway validation**
   - Dine-in with no table number shows "Table number is required for dine-in." Takeaway with no contact shows "Name or phone number is required for takeaway."

9. **Double-tap confirm**
   - **Confirm Order** turns into "Placing..." and is disabled; the request carries an `Idempotency-Key` header, so repeat clicks cannot create two orders.

10. **Cancel and history**
    - Right after ordering, cancel within the cancel window (120 seconds by default). **My Orders** lists the orders placed from this device.

11. **Refresh**
    - Refresh mid-order: the session, chat history and cart come back. Refresh after ordering: the Order Confirmed view comes back with the chat and cart locked.
