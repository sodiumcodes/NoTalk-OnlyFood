"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "../hooks/useSession";
import { useCart } from "../hooks/useCart";
import {
  getCafes,
  getSessionMessages,
  sendChatMessage,
  closeSession,
  getCustomerOrder,
  cancelCustomerOrder,
} from "../lib/api";
import ChatMessage, { TypingIndicator } from "../components/ChatMessage";
import CartPanel from "../components/CartPanel";
import OrderModal from "../components/OrderModal";
import OrderConfirmation from "../components/OrderConfirmation";
import OrderHistoryModal from "../components/OrderHistoryModal";
import Icon from "../components/Icon";

const RECENT_ORDERS_KEY = "cafe_customer_orders";
const ACTIVE_ORDER_KEY = "cafe_active_order";
const CANCELLED_NOTICE = "Your order has been cancelled. You're welcome to start a new order whenever you're ready!";

const QUICK_PROMPTS = ["Show vegetarian dishes", "Something spicy", "Recommend a drink", "What's popular?"];

// Same names the backend uses: "dairy" is milk, "nuts" are tree nuts, plurals match singulars
const ALLERGEN_ALIASES = { dairy: "milk", lactose: "milk", nut: "tree nuts", nuts: "tree nuts", peanut: "peanuts", eggs: "egg", soya: "soy", soybean: "soy" };
const allergenKey = (a) => {
  const key = String(a).trim().toLowerCase();
  return ALLERGEN_ALIASES[key] || key;
};

const toAppliedPreferences = (prefs) => ({
  dietary: !prefs?.dietary_preference || prefs.dietary_preference === "no_preference" ? null : prefs.dietary_preference,
  allergens: prefs?.allergens || [],
});

const DIET_LABELS = {
  veg: "Vegetarian",
  vegetarian: "Vegetarian",
  vegan: "Vegan",
  "non-veg": "Non-Vegetarian",
  non_veg: "Non-Vegetarian",
  egg: "Eggetarian",
};

const capitalize = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
const nowIso = () => new Date().toISOString();

const CUISINE_TINTS = [
  "bg-terracotta-tint text-on-terracotta-tint",
  "bg-sage-tint text-on-sage-tint",
  "bg-amber-tint text-on-amber-tint",
  "bg-surface-warm text-espresso",
];

function getFriendlyCancelError(err) {
  if (err?.status === 409) {
    return "Sorry, this order can no longer be cancelled. The cancel window has closed or the kitchen has already started on it.";
  }
  if (err?.status === 404) return "We couldn't find that order anymore. Please check with our staff.";
  if (err?.status === 429) return "Too many requests right now. Please wait a moment and try again.";
  return "We're having trouble reaching the cafe server right now. Please try again in a moment.";
}

// URL slug for a cafe name, e.g. "Wok & Whisk" -> "wok-and-whisk"
export function toCafeSlug(name) {
  return (name || "")
    .toLowerCase()
    .replace(/&/g, "and")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

// Primary ordering page: cafe choice, chat history, cart synchronization, checkout and cancel
export default function OrderingPage({ initialSlug = null }) {
  const router = useRouter();
  const [cafes, setCafes] = useState([]);
  const [cafesLoading, setCafesLoading] = useState(true);
  const [cafesError, setCafesError] = useState(null);
  const [activeCafe, setActiveCafe] = useState(null);

  // Resolve the cafe from the /<slug> route or a legacy ?cafe=<id> query
  const loadCafes = useCallback(() => {
    setCafesLoading(true);
    setCafesError(null);
    const params = new URLSearchParams(window.location.search);
    const requestedId = (params.get("cafe") || "").trim().toUpperCase();
    const slug = (initialSlug || "").trim().toLowerCase();
    getCafes()
      .then((list) => {
        const items = list || [];
        setCafes(items);
        const match = slug
          ? items.find((c) => toCafeSlug(c.name) === slug)
          : items.find((c) => c.id.toUpperCase() === requestedId);
        if (match && !slug && requestedId) router.replace(`/${toCafeSlug(match.name)}`);
        setActiveCafe(match || null);
      })
      .catch((err) => setCafesError(err.message || "Could not load cafes."))
      .finally(() => setCafesLoading(false));
  }, [initialSlug, router]);

  useEffect(() => {
    loadCafes();
  }, [loadCafes]);

  const { sessionId, isClosed, setIsClosed, loading: sessionLoading, error: sessionError, savedPreferences, refreshSession } = useSession(
    activeCafe?.id
  );
  const { cart, staleNotice, cartError, refreshCart, syncCart, addItem, updateItem, removeItem, resetCart } =
    useCart(sessionId);

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState("");
  const [sending, setSending] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [completedOrder, setCompletedOrder] = useState(null);
  const [orderNotice, setOrderNotice] = useState(null);
  const [isCancelling, setIsCancelling] = useState(false);
  const [appliedPreferences, setAppliedPreferences] = useState({ dietary: null, allergens: [] });
  // A restored session shows the filters the backend saved for it
  useEffect(() => {
    if (savedPreferences) setAppliedPreferences(toAppliedPreferences(savedPreferences));
  }, [savedPreferences]);
  const [recentOrders, setRecentOrders] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);

  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);

  // Restore recent orders and any order still inside its cancel window
  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(RECENT_ORDERS_KEY);
      if (stored) {
        const parsed = JSON.parse(stored);
        if (Array.isArray(parsed)) setRecentOrders(parsed);
      }

      const storedActive = window.localStorage.getItem(ACTIVE_ORDER_KEY);
      if (storedActive) {
        const { order_id, access_token } = JSON.parse(storedActive);
        if (order_id && access_token) {
          getCustomerOrder(order_id, access_token)
            .then((fresh) => {
              const deadlineMs = fresh.cancel_deadline ? new Date(fresh.cancel_deadline).getTime() : 0;
              const serverMs = fresh.server_time ? new Date(fresh.server_time).getTime() : Date.now();
              if (fresh.status === "placed" && deadlineMs > serverMs) {
                setCompletedOrder({ ...fresh, access_token });
              } else {
                try {
                  window.localStorage.removeItem(ACTIVE_ORDER_KEY);
                } catch (e) {}
              }
            })
            .catch(() => {
              try {
                window.localStorage.removeItem(ACTIVE_ORDER_KEY);
              } catch (e) {}
            });
        }
      }
    } catch (e) {
      console.warn("Could not restore order state", e);
    }
  }, []);

  // Auto-scroll chat view to bottom when new messages or typing indicators appear
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  // Load existing conversation history and cart on session initialization/refresh
  useEffect(() => {
    if (!sessionId) return;
    refreshCart();
    getSessionMessages(sessionId)
      .then((data) => {
        if (data?.messages) setMessages(data.messages);
      })
      .catch((err) => console.error("Could not load message history", err));
  }, [sessionId, refreshCart]);

  const handleStartNewOrder = async () => {
    if (sessionId) {
      try {
        await closeSession(sessionId);
      } catch (e) {
        console.warn("Failed to close session on server", e);
      }
    }
    try {
      window.localStorage.removeItem(ACTIVE_ORDER_KEY);
    } catch (e) {}
    setCompletedOrder(null);
    setOrderNotice(null);
    setIsClosed(false);
    setMessages([]);
    setAppliedPreferences({ dietary: null, allergens: [] });
    setCartOpen(false);
    setCheckoutOpen(false);
    setHistoryOpen(false);
    resetCart();
    refreshSession();
  };

  // Send a user message and append the assistant reply, suggestions, options and cart
  const handleSendMessage = async (textOrEvent, selectedOptions = null) => {
    if (textOrEvent?.preventDefault) textOrEvent.preventDefault();
    const text = (typeof textOrEvent === "string" ? textOrEvent : inputValue).trim();
    if (!text || sending || isClosed) return;

    if (typeof textOrEvent !== "string") setInputValue("");
    setMessages((prev) => [...prev, { role: "user", content: text, created_at: nowIso() }]);
    setSending(true);

    if (selectedOptions?.dietary) {
      setAppliedPreferences((prev) => ({
        ...prev,
        dietary: ["no_preference", "no-preference"].includes(selectedOptions.dietary) ? null : selectedOptions.dietary,
      }));
    }
    if (selectedOptions?.allergens) {
      const list = Array.isArray(selectedOptions.allergens) ? selectedOptions.allergens : [selectedOptions.allergens];
      setAppliedPreferences((prev) => ({
        ...prev,
        allergens: list.includes("none") ? [] : list,
      }));
    }

    try {
      const res = await sendChatMessage(sessionId, text, selectedOptions);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.response,
          suggestions: res.suggestions || [],
          options: res.options || null,
          created_at: nowIso(),
        },
      ]);
      if (res.cart) syncCart(res.cart);
      // The backend's saved answers are the source of truth, including ones typed in chat
      if (res.preferences) setAppliedPreferences(toAppliedPreferences(res.preferences));
    } catch (err) {
      if (err.status === 409 || err.status === 410) {
        setIsClosed(true);
        if (err.status === 410) {
          setMessages((prev) => [
            ...prev,
            { role: "system", content: "Your visit timed out after a period of inactivity. Please start a new order to continue!" },
          ]);
          return;
        }
      }
      setMessages((prev) => [...prev, { role: "system", content: err.message || "Unable to process message right now." }]);
    } finally {
      setSending(false);
    }
  };

  // Switching cafe starts a fresh visit; each cafe keeps its own session
  const handleSelectCafe = (cafe) => {
    if (!cafe || cafe.id === activeCafe?.id) return;
    setMessages([]);
    setAppliedPreferences({ dietary: null, allergens: [] });
    setCompletedOrder(null);
    setOrderNotice(null);
    setIsClosed(false);
    resetCart();
    setActiveCafe(cafe);
    router.push(`/${toCafeSlug(cafe.name)}`);
  };

  const handleCancelOrder = async (targetOrder) => {
    if (!targetOrder?.order_id || !targetOrder?.access_token || isCancelling) return null;
    setIsCancelling(true);
    setOrderNotice(null);
    try {
      const updated = await cancelCustomerOrder(targetOrder.order_id, targetOrder.access_token);
      const updatedWithToken = { ...updated, access_token: targetOrder.access_token };

      if (completedOrder?.order_id === updated.order_id) {
        setCompletedOrder(updatedWithToken);
        setOrderNotice(CANCELLED_NOTICE);
      }

      try {
        window.localStorage.removeItem(ACTIVE_ORDER_KEY);
      } catch (e) {}
      setRecentOrders((prev) => {
        const next = prev.map((o) => (o.order_id === updated.order_id ? { ...o, status: updated.status } : o));
        try {
          window.localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(next));
        } catch (e) {}
        return next;
      });

      setMessages((prev) => [...prev, { role: "assistant", content: CANCELLED_NOTICE, created_at: nowIso() }]);
      return updatedWithToken;
    } catch (err) {
      const friendly = getFriendlyCancelError(err);
      setOrderNotice(friendly);
      setMessages((prev) => [...prev, { role: "system", content: friendly }]);
      return null;
    } finally {
      setIsCancelling(false);
    }
  };

  const handleSelectOption = (label, optionData) => {
    handleSendMessage(label, optionData);
  };

  const handleClearDietary = () => {
    handleSendMessage("I have no dietary preference", { dietary: "no_preference" });
    setAppliedPreferences((p) => ({ ...p, dietary: null }));
  };

  const handleClearAllergen = (allergen) => {
    const updated = appliedPreferences.allergens.filter((a) => a !== allergen);
    setAppliedPreferences((p) => ({ ...p, allergens: updated }));
    handleSendMessage(`Remove allergy for ${allergen}`, {
      allergens: updated.length === 0 ? ["none"] : updated,
    });
  };

  // Add a suggested item and echo what the menu data says about its allergens
  const handleAddItem = async (itemId) => {
    let matchedItem = null;
    for (const msg of messages) {
      const found = msg.suggestions?.find((s) => s.item_id === itemId);
      if (found) {
        matchedItem = found;
        break;
      }
    }
    const name = matchedItem?.name || "Item";
    const itemAllergens = matchedItem?.allergens || [];

    const result = await addItem(itemId, 1);
    if (!result?.ok) {
      // Throw so the card shows its error state instead of "Added"
      throw new Error(result?.reason || `Could not add ${name} to your cart.`);
    }

    // Facts only. The allergy question itself comes from the bot, once, with the full list of allergens.
    const notes = [];
    const declared = appliedPreferences.allergens.map(allergenKey);
    const conflicts = itemAllergens.filter((a) => declared.includes(allergenKey(a)));
    if (conflicts.length > 0) {
      notes.push({ tone: "danger", text: `Heads up: ${name} lists ${conflicts.join(", ")}, which you said you avoid. Please check with our staff.` });
    }
    notes.push(
      itemAllergens.length > 0
        ? { tone: "amber", text: `Allergens listed in the menu: ${itemAllergens.join(", ")}.` }
        : { tone: "amber", text: "No allergens are listed in the menu for this dish. Please check with our staff." }
    );

    setMessages((prev) => [...prev, { role: "assistant", content: `Added ${name} to your cart.`, notes, created_at: nowIso() }]);
  };

  const closeCart = useCallback(() => setCartOpen(false), []);
  const closeCheckout = useCallback(() => setCheckoutOpen(false), []);
  const closeHistory = useCallback(() => setHistoryOpen(false), []);

  const cartCount = cart.lines?.reduce((sum, item) => sum + item.quantity, 0) || 0;
  const hasFilters = appliedPreferences.dietary || appliedPreferences.allergens.length > 0;
  // Quick replies stay answerable until the customer sends their next message
  const lastUserIndex = messages.reduce((acc, m, i) => (m.role === "user" ? i : acc), -1);
  const showCartButton = !isClosed && !completedOrder;

  if (cafesLoading) {
    return (
      <StatusScreen>
        <section className="bg-surface rounded-xl border border-border-subtle p-xl shadow-sm flex flex-col items-center text-center gap-md" role="status">
          <Icon name="loader" className="w-8 h-8 text-terracotta animate-spin" />
          <h1 className="font-headline text-title-lg text-espresso">Loading cafes…</h1>
        </section>
      </StatusScreen>
    );
  }

  if (cafesError) {
    return (
      <StatusScreen>
        <ErrorCard title="Unable to Connect" message={cafesError} onRetry={loadCafes} />
      </StatusScreen>
    );
  }

  // Cafe picker when the URL names no known cafe (design screen A)
  if (!activeCafe) {
    return (
      <StatusScreen>
        <div className="flex flex-col gap-xl">
          <div className="flex flex-col items-center text-center gap-md">
            <div className="w-16 h-16 rounded-2xl bg-terracotta-tint border border-terracotta/20 flex items-center justify-center shadow-sm">
              <Icon name="coffee" className="w-8 h-8 text-terracotta" />
            </div>
            <div className="flex flex-col gap-xs">
              <h1 className="font-display text-display-lg-mobile text-espresso text-balance">Choose your cafe</h1>
              <p className="font-body text-body-md text-taupe-accessible text-pretty">Pick a cafe to start chatting and ordering.</p>
            </div>
          </div>
          {cafes.length === 0 ? (
            <p className="font-body text-body-md text-taupe-accessible text-center">No cafes are available right now.</p>
          ) : (
            <div className="flex flex-col gap-md">
              {cafes.map((cafe, i) => (
                <button
                  key={cafe.id}
                  type="button"
                  onClick={() => handleSelectCafe(cafe)}
                  className="text-left bg-surface rounded-xl border border-border-subtle p-lg shadow-sm hover:border-terracotta/50 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta transition-colors duration-state-change flex items-center justify-between gap-md cursor-pointer"
                >
                  <div className="flex flex-col gap-xs min-w-0">
                    <div className="flex items-center gap-sm flex-wrap">
                      <span className="font-title text-title-md text-espresso">{cafe.name}</span>
                      {cafe.cuisine && (
                        <span className={`font-label text-label-sm px-sm py-xs rounded-full ${CUISINE_TINTS[i % CUISINE_TINTS.length]}`}>
                          {cafe.cuisine}
                        </span>
                      )}
                    </div>
                    {cafe.tagline && <p className="font-body text-body-sm text-taupe-accessible">{cafe.tagline}</p>}
                  </div>
                  <Icon name="chevron-up" className="w-5 h-5 text-taupe-accessible shrink-0 rotate-90" />
                </button>
              ))}
            </div>
          )}
        </div>
      </StatusScreen>
    );
  }

  // Connection error state (design screen B, state 3)
  if (sessionError) {
    return (
      <StatusScreen>
        <ErrorCard title="Unable to Connect" message={sessionError} onRetry={refreshSession} />
      </StatusScreen>
    );
  }

  // Session start-up state (design screen B, state 2)
  if (sessionLoading) {
    return (
      <StatusScreen>
        <section className="bg-surface rounded-xl border border-border-subtle p-xl shadow-sm flex flex-col items-center text-center gap-md" role="status">
          <div className="relative w-16 h-16 rounded-2xl bg-terracotta-tint flex flex-col items-center justify-center">
            <div className="flex gap-1 mb-0.5" aria-hidden="true">
              <span className="w-0.5 h-2.5 rounded-full bg-terracotta steam-line" />
              <span className="w-0.5 h-3 rounded-full bg-terracotta steam-line" />
              <span className="w-0.5 h-2.5 rounded-full bg-terracotta steam-line" />
            </div>
            <Icon name="coffee" className="w-7 h-7 text-terracotta" />
          </div>
          <div className="flex flex-col gap-xs">
            <h1 className="font-headline text-title-lg text-espresso">Starting ordering session…</h1>
            <p className="font-body text-body-sm text-taupe-accessible">Connecting to cafe server</p>
          </div>
        </section>
      </StatusScreen>
    );
  }

  return (
    <div className="h-[100dvh] flex flex-col lg:max-w-[1024px] lg:mx-auto lg:px-xl lg:py-xl lg:gap-lg">
      {/* Frosted header */}
      <header className="sticky top-0 z-30 bg-surface/90 backdrop-blur-md border-b border-border-subtle px-lg py-md flex items-center justify-between gap-sm lg:rounded-xl lg:border lg:px-xl lg:shadow-sm">
        <div className="flex items-center gap-md min-w-0">
          <div className="hidden lg:flex w-10 h-10 rounded-xl bg-terracotta-tint items-center justify-center shrink-0">
            <Icon name="coffee" className="w-5 h-5 text-terracotta" />
          </div>
          <div className="min-w-0">
            <div className="relative inline-flex items-center max-w-full">
              <select
                aria-label="Switch cafe"
                value={activeCafe.id}
                onChange={(e) => handleSelectCafe(cafes.find((c) => c.id === e.target.value))}
                className="appearance-none bg-transparent pr-lg font-headline text-title-md lg:text-title-lg text-espresso truncate max-w-full cursor-pointer rounded-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-terracotta"
              >
                {cafes.map((cafe) => (
                  <option key={cafe.id} value={cafe.id}>
                    {cafe.name}
                  </option>
                ))}
              </select>
              <Icon name="chevron-up" className="w-4 h-4 text-taupe-accessible rotate-180 absolute right-0 pointer-events-none" />
            </div>
            <p className="font-body text-body-sm text-taupe-accessible truncate">
              {isClosed || completedOrder ? (
                "Ordering completed"
              ) : (
                <>
                  <span className="lg:hidden">Chat to browse &amp; order</span>
                  <span className="hidden lg:inline">Ask for recommendations or dishes</span>
                </>
              )}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-sm lg:gap-md shrink-0">
          <button
            type="button"
            onClick={() => setHistoryOpen(true)}
            className="min-h-[44px] px-md lg:px-lg py-xs lg:py-sm rounded-full bg-surface-warm border border-border-subtle hover:bg-border-subtle/50 text-espresso inline-flex items-center gap-xs lg:gap-sm cursor-pointer transition-colors duration-state-change"
          >
            <Icon name="receipt" className="hidden lg:block w-4 h-4 text-terracotta" />
            <span className="font-label text-label-sm lg:text-label-md">My Orders</span>
            {recentOrders.length > 0 && (
              <span className="px-1.5 lg:px-2 py-0.5 rounded-full bg-primary text-on-primary font-label text-label-sm tabular-nums">
                {recentOrders.length}
              </span>
            )}
          </button>

          {showCartButton && (
            <button
              type="button"
              onClick={() => setCartOpen(true)}
              aria-label={completedOrder ? "Open placed order" : `Open cart with ${cartCount} items`}
              className="lg:hidden relative w-[44px] h-[44px] rounded-full bg-espresso text-on-primary inline-flex items-center justify-center shadow-sm cursor-pointer hover:opacity-90 transition-opacity duration-state-change"
            >
              <Icon name="shopping-bag" className="w-5 h-5" />
              {!completedOrder && cartCount > 0 && (
                <span className="absolute -top-1 -right-1 min-w-[20px] h-[20px] px-1 rounded-full bg-primary text-on-primary font-label text-label-sm flex items-center justify-center tabular-nums border-2 border-cream">
                  {cartCount}
                </span>
              )}
            </button>
          )}
        </div>
      </header>

      <div className="flex-1 min-h-0 flex flex-col lg:grid lg:grid-cols-[minmax(0,1fr)_320px] lg:grid-rows-[minmax(0,1fr)] lg:gap-xl">
        {completedOrder ? (
          <main className="flex-1 min-h-0 flex flex-col lg:bg-surface lg:rounded-xl lg:border lg:border-border-subtle lg:shadow-sm overflow-hidden">
            <OrderConfirmation
              order={completedOrder}
              notice={orderNotice}
              onReset={handleStartNewOrder}
              onCancelOrder={handleCancelOrder}
              isCancelling={isCancelling}
            />
          </main>
        ) : (
          <main className="flex-1 min-h-0 flex flex-col lg:bg-surface lg:rounded-xl lg:border lg:border-border-subtle lg:shadow-sm overflow-hidden">
            <div className="flex-1 overflow-y-auto">
              <div className="max-w-2xl mx-auto lg:max-w-none px-lg py-lg lg:p-xl flex flex-col gap-lg">
                {/* Welcome card with quick prompts */}
                <section className="bg-surface lg:bg-cream rounded-xl border border-border-subtle p-lg shadow-sm lg:shadow-none flex flex-col gap-md">
                  <div className="flex items-center gap-sm">
                    <div className="w-10 h-10 rounded-full bg-terracotta-tint flex items-center justify-center shrink-0 lg:hidden">
                      <Icon name="sparkles" className="w-5 h-5 text-terracotta" />
                    </div>
                    <div>
                      <h2 className="font-headline text-title-md lg:text-headline-md text-espresso">Welcome to {activeCafe.name}</h2>
                      <p className="font-body text-body-sm lg:text-body-md text-taupe-accessible">
                        {activeCafe.tagline ? `${activeCafe.tagline} ` : ""}Ask what you would like to eat or drink today.
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-sm">
                    {QUICK_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => handleSendMessage(prompt)}
                        disabled={sending || isClosed}
                        className="min-h-10 lg:min-h-[36px] px-md py-xs rounded-full bg-surface-warm lg:bg-surface border border-border-subtle text-espresso hover:bg-terracotta-tint hover:border-terracotta/40 disabled:opacity-50 disabled:cursor-not-allowed font-label text-label-md cursor-pointer transition-colors duration-state-change"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </section>

                {messages.map((m, idx) => (
                  <ChatMessage
                    key={m.id ?? idx}
                    message={m}
                    onAddSuggestion={handleAddItem}
                    onSelectOption={handleSelectOption}
                    disabled={sending || isClosed}
                    isLatest={idx > lastUserIndex}
                  />
                ))}
                {sending && <TypingIndicator />}
                <div ref={messagesEndRef} />
              </div>
            </div>

            {/* Active filters + composer */}
            <footer className="sticky bottom-0 z-20 bg-surface/95 backdrop-blur-md lg:backdrop-blur-none lg:bg-surface-warm/50 border-t border-border-subtle px-lg lg:px-xl py-md">
              <div className="max-w-2xl mx-auto lg:max-w-none flex flex-col gap-sm">
                {hasFilters && (
                  <div className="flex items-center gap-sm overflow-x-auto lg:flex-wrap pb-xs lg:pb-0">
                    <span className="font-label text-label-sm text-taupe-accessible shrink-0">Active Filters:</span>
                    {appliedPreferences.dietary && (
                      <span className="inline-flex items-center gap-xs px-md py-xs rounded-full bg-terracotta-tint text-on-terracotta-tint border border-terracotta/25 shrink-0">
                        <span className="font-label text-label-sm">
                          {DIET_LABELS[String(appliedPreferences.dietary).toLowerCase()] || capitalize(appliedPreferences.dietary)}
                        </span>
                        <button
                          type="button"
                          onClick={handleClearDietary}
                          disabled={sending || isClosed}
                          aria-label="Remove dietary filter"
                          className="w-4 h-4 rounded-full inline-flex items-center justify-center hover:bg-terracotta/15 cursor-pointer"
                        >
                          <Icon name="x" className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                    {appliedPreferences.allergens.map((alg) => (
                      <span
                        key={alg}
                        className="inline-flex items-center gap-xs px-md py-xs rounded-full bg-amber-tint text-on-amber-tint border border-amber/40 shrink-0"
                      >
                        <span className="font-label text-label-sm">No {capitalize(alg)}</span>
                        <button
                          type="button"
                          onClick={() => handleClearAllergen(alg)}
                          disabled={sending || isClosed}
                          aria-label={`Remove No ${alg} filter`}
                          className="w-4 h-4 rounded-full inline-flex items-center justify-center hover:bg-amber/20 cursor-pointer"
                        >
                          <Icon name="x" className="w-3 h-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                {isClosed ? (
                  <button
                    type="button"
                    onClick={handleStartNewOrder}
                    className="min-h-[44px] w-full rounded-md bg-espresso text-on-primary hover:opacity-90 font-label text-label-lg shadow-sm cursor-pointer transition-opacity duration-state-change"
                  >
                    Start New Order
                  </button>
                ) : (
                  <form onSubmit={handleSendMessage} className="flex items-center gap-sm">
                    <input
                      ref={inputRef}
                      type="text"
                      value={inputValue}
                      onChange={(e) => setInputValue(e.target.value)}
                      placeholder="Message cafe bot…"
                      aria-label="Message cafe bot"
                      disabled={sending}
                      maxLength={500}
                      className="flex-1 min-w-0 min-h-[44px] rounded-full border border-border-subtle bg-cream lg:bg-surface px-lg py-sm font-body text-body-md text-espresso placeholder:text-taupe focus:border-terracotta focus:ring-2 focus:ring-terracotta/25 focus:outline-none disabled:opacity-60"
                    />
                    <button
                      type="submit"
                      aria-label="Send message"
                      disabled={sending || !inputValue.trim()}
                      className="w-[44px] h-[44px] rounded-full bg-terracotta lg:bg-primary text-on-primary hover:bg-terracotta-hover disabled:opacity-50 disabled:cursor-not-allowed inline-flex items-center justify-center shrink-0 shadow-sm cursor-pointer transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta focus-visible:ring-offset-2"
                    >
                      <Icon name="arrow-up" className="w-5 h-5" />
                    </button>
                  </form>
                )}
              </div>
            </footer>
          </main>
        )}

          <CartPanel
            cart={cart}
            itemCount={completedOrder ? (completedOrder.items || []).reduce((n, i) => n + i.quantity, 0) : cartCount}
            staleNotice={staleNotice}
            cartError={cartError}
            completedOrder={completedOrder}
            isOpen={cartOpen}
            onClose={closeCart}
            onUpdateItem={updateItem}
            onRemoveItem={removeItem}
            onCheckout={() => {
              setCartOpen(false);
              setCheckoutOpen(true);
            }}
            disabled={sending || isClosed}
          />
      </div>

      <OrderModal
        sessionId={sessionId}
        cart={cart}
        itemCount={cartCount}
        isOpen={checkoutOpen}
        onClose={closeCheckout}
        onSuccess={(order) => {
          setCheckoutOpen(false);
          setCompletedOrder(order);
          setOrderNotice(null);
          setIsClosed(true);

          // Remember the order for My Orders, and for restoring the cancel window after a refresh
          try {
            if (order.access_token) {
              window.localStorage.setItem(
                ACTIVE_ORDER_KEY,
                JSON.stringify({ order_id: order.order_id, access_token: order.access_token })
              );
            }
          } catch (e) {
            console.warn("Could not save active order", e);
          }
          try {
            const summary = {
              order_id: order.order_id,
              cafe_name: order.cafe_name || activeCafe?.name || "",
              status: order.status,
              access_token: order.access_token,
              order_type: order.order_type,
              table_number: order.table_number,
              contact: order.contact,
              total: order.total,
              created_at: order.created_at || nowIso(),
            };
            setRecentOrders((prev) => {
              const updated = [summary, ...prev.filter((o) => o.order_id !== order.order_id)].slice(0, 10);
              try {
                window.localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(updated));
              } catch (e) {
                console.warn("Could not save order to local storage", e);
              }
              return updated;
            });
          } catch (e) {
            console.warn("Could not save order summary", e);
          }
        }}
        onStaleCart={(freshCart) => syncCart(freshCart)}
      />

      <OrderHistoryModal
        isOpen={historyOpen}
        onClose={closeHistory}
        orders={recentOrders}
        onCancelOrder={handleCancelOrder}
        isCancelling={isCancelling}
      />
    </div>
  );
}

// Centered brand shell for loading and connection-error states
function StatusScreen({ children }) {
  return (
    <div className="min-h-[100dvh] max-w-[420px] mx-auto px-lg py-xl flex flex-col gap-xl">
      <header className="flex items-center gap-sm">
        <div className="w-9 h-9 rounded-lg bg-terracotta-tint flex items-center justify-center">
          <Icon name="coffee" className="w-5 h-5 text-terracotta" />
        </div>
        <span className="font-headline text-title-md text-espresso">Cafe Assistant</span>
      </header>
      <main className="flex-1 flex flex-col justify-center pb-3xl">{children}</main>
    </div>
  );
}

function ErrorCard({ title, message, onRetry }) {
  return (
    <section className="bg-surface rounded-xl border border-brick-red/30 p-xl shadow-sm flex flex-col items-center text-center gap-lg">
      <div className="w-14 h-14 rounded-full bg-brick-red-tint flex items-center justify-center">
        <Icon name="wifi-off" className="w-7 h-7 text-brick-red" />
      </div>
      <div className="flex flex-col gap-xs">
        <h1 className="font-headline text-title-lg text-espresso">{title}</h1>
        <p className="font-body text-body-sm text-taupe-accessible text-pretty">{message}</p>
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="min-h-[44px] w-full px-xl py-md rounded-md bg-primary text-on-primary hover:bg-terracotta-hover active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta focus-visible:ring-offset-2 transition-colors duration-state-change inline-flex items-center justify-center gap-sm shadow-sm cursor-pointer"
      >
        <Icon name="refresh-cw" className="w-4 h-4" />
        <span className="font-label text-label-lg">Retry Connection</span>
      </button>
    </section>
  );
}
