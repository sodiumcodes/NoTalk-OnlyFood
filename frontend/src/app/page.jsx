"use client";

import { useState, useEffect, useRef, useCallback, useMemo } from "react";
import { usePathname } from "next/navigation";
import { useSession } from "../hooks/useSession";
import { useCart } from "../hooks/useCart";
import {
  getCafes,
  getSessionMessages,
  getSpecials,
  sendChatMessage,
  closeSession,
  getCustomerOrder,
  cancelCustomerOrder,
  updateOrderAllergies,
} from "../lib/api";
import ChatOpening from "../components/ChatOpening";
import ChatMessage, { TypingIndicator } from "../components/ChatMessage";
import CartPanel from "../components/CartPanel";
import AllergyCheck from "../components/AllergyCheck";
import OrderModal from "../components/OrderModal";
import OrderConfirmation from "../components/OrderConfirmation";
import OrderHistoryModal from "../components/OrderHistoryModal";
import Icon from "../components/Icon";
import OrderStatusToasts from "../components/OrderStatusToasts";
import AllergyIndicator from "../components/AllergyIndicator";
import { useOrderStatusWatcher, orderStatusMessage } from "../hooks/useOrderStatusWatcher";
import { useOrderDeadline } from "../hooks/useOrderCountdown";
import { capitalize } from "../lib/format";
import { findConflicts } from "../lib/allergens";

const RECENT_ORDERS_KEY = "cafe_customer_orders";
const ACTIVE_ORDER_KEY = "cafe_active_order";
const CANCELLED_NOTICE = "Your order has been cancelled. You're welcome to start a new order whenever you're ready!";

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

const nowIso = () => new Date().toISOString();

function getFriendlyCancelError(err) {
  if (err?.status === 409) {
    return "Sorry, this order can no longer be cancelled. The cancel window has closed or the kitchen has already started on it.";
  }
  if (err?.status === 404) return "We couldn't find that order anymore. Please check with our staff.";
  if (err?.status === 429) return "Too many requests right now. Please wait a moment and try again.";
  return "We're having trouble reaching the cafe server right now. Please try again in a moment.";
}

const WAKE_UP_WINDOW_MS = 90000;
const WAKE_UP_RETRY_MS = 3000;
const WAKE_UP_FAILED =
  "Sorry for any inconvenience. Our services will be back in just a minute, and then you can try again. Click Retry connection below.";

// URL slug for a cafe name, e.g. "Wok & Whisk" -> "wok-and-whisk"
export function toCafeSlug(name) {
  return (name || "")
    .toLowerCase()
    .replace(/&/g, "and")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

// Primary ordering page: cafe choice, chat history, cart synchronization, checkout and cancel
export default function OrderingPage() {
  const pathname = usePathname();
  const [cafes, setCafes] = useState([]);
  const [cafesLoading, setCafesLoading] = useState(true);
  const [cafesError, setCafesError] = useState(null);

  // The free server sleeps when idle and takes about a minute to wake, so keep trying quietly
  // for a while before asking the customer to retry
  const loadAttempt = useRef(0);
  const loadCafes = useCallback(async () => {
    const attempt = ++loadAttempt.current;
    setCafesLoading(true);
    setCafesError(null);
    const deadline = Date.now() + WAKE_UP_WINDOW_MS;
    while (attempt === loadAttempt.current) {
      try {
        const items = (await getCafes()) || [];
        if (attempt !== loadAttempt.current) return;
        setCafes(items);
        // Old links name the cafe as /?cafe=<id>
        const requestedId = (new URLSearchParams(window.location.search).get("cafe") || "").trim().toUpperCase();
        const match = requestedId && items.find((c) => c.id.toUpperCase() === requestedId);
        if (match) window.history.replaceState(null, "", `/${toCafeSlug(match.name)}`);
        setCafesLoading(false);
        return;
      } catch (err) {
        if (attempt !== loadAttempt.current) return;
        // A real answer from the server (not a timeout or gateway error) will not fix itself
        const wakingUp = !err.status || [502, 503, 504].includes(err.status);
        if (!wakingUp || Date.now() >= deadline) {
          setCafesError(wakingUp ? WAKE_UP_FAILED : err.message || "Could not load cafes.");
          setCafesLoading(false);
          return;
        }
        await new Promise((r) => setTimeout(r, WAKE_UP_RETRY_MS));
      }
    }
  }, []);

  useEffect(() => {
    loadCafes();
    return () => {
      loadAttempt.current++;
    };
  }, [loadCafes]);

  // The address bar decides the cafe, so links and the back button work too
  const activeCafe = useMemo(() => {
    const slug = decodeURIComponent(pathname || "").replace(/^\/|\/$/g, "").toLowerCase();
    return (slug && cafes.find((c) => toCafeSlug(c.name) === slug)) || null;
  }, [cafes, pathname]);

  // The chosen cafe picks the theme colours (see globals.css, desktop only)
  useEffect(() => {
    const root = document.documentElement;
    if (activeCafe?.id) root.dataset.cafe = activeCafe.id.toUpperCase();
    else delete root.dataset.cafe;
  }, [activeCafe?.id]);

  const { sessionId, isClosed, setIsClosed, error: sessionError, savedPreferences, refreshSession } = useSession(
    activeCafe?.id
  );
  // Tells a reply that arrives after a cafe switch that it belongs to the other cafe
  const sessionRef = useRef(sessionId);
  sessionRef.current = sessionId;
  const { cart, staleNotice, cartError, refreshCart, syncCart, addItem, updateItem, removeItem, resetCart } =
    useCart(sessionId);

  const [messages, setMessages] = useState([]);
  const [specials, setSpecials] = useState(null); // null while loading
  const [inputValue, setInputValue] = useState("");
  const [sending, setSending] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [allergyOpen, setAllergyOpen] = useState(false);
  const [allergyMode, setAllergyMode] = useState("checkout"); // "checkout" before ordering, "edit" from Your allergies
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

  const scrollRef = useRef(null);
  const inputRef = useRef(null);

  // In-app notifications when staff move one of this device's orders along
  const [statusToasts, setStatusToasts] = useState([]);
  const dismissStatusToast = useCallback((id) => setStatusToasts((prev) => prev.filter((t) => t.id !== id)), []);
  const handleOrderStatusChange = useCallback((summary, fresh) => {
    const status = fresh.status;
    // Save the new status first: it is also the "last known" one, so a reload won't announce it again
    setRecentOrders((prev) => {
      const next = prev.map((o) => (o.order_id === summary.order_id ? { ...o, status } : o));
      try {
        window.localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(next));
      } catch (e) {}
      return next;
    });
    // The open confirmation screen follows along; once the kitchen starts, the cancel option goes
    setCompletedOrder((prev) => (prev?.order_id === summary.order_id ? { ...prev, status } : prev));
    if (status !== "placed") {
      try {
        const active = JSON.parse(window.localStorage.getItem(ACTIVE_ORDER_KEY) || "null");
        if (active?.order_id === summary.order_id) window.localStorage.removeItem(ACTIVE_ORDER_KEY);
      } catch (e) {}
    }

    const text = orderStatusMessage({ ...summary, ...fresh });
    if (!text) return;
    setStatusToasts((prev) => [
      ...prev.filter((t) => t.orderId !== summary.order_id),
      { id: `${summary.order_id}-${status}-${Date.now()}`, orderId: summary.order_id, status, text },
    ]);
    // Also kept in the chat (on this device only) so it's there when scrolling back
    setMessages((prev) => [...prev, { role: "assistant", content: text, created_at: nowIso() }]);
    if (document.visibilityState === "hidden" && !document.title.startsWith("● ")) {
      document.title = `● ${document.title}`;
    }
  }, []);
  useOrderStatusWatcher(recentOrders, handleOrderStatusChange);

  // Drop the unread dot from the tab title once the customer comes back
  useEffect(() => {
    const clearDot = () => {
      if (document.visibilityState === "visible" && document.title.startsWith("● ")) {
        document.title = document.title.slice(2);
      }
    };
    document.addEventListener("visibilitychange", clearDot);
    window.addEventListener("focus", clearDot);
    return () => {
      document.removeEventListener("visibilitychange", clearDot);
      window.removeEventListener("focus", clearDot);
    };
  }, []);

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

  // Follow new messages. The opening is read from the top, so it does not scroll.
  useEffect(() => {
    const box = scrollRef.current;
    if (box && messages.length > 0) box.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  // Each cafe has its own visit: leaving one clears what belonged to it, with the page kept in place
  const previousCafeId = useRef(null);
  useEffect(() => {
    const previous = previousCafeId.current;
    previousCafeId.current = activeCafe?.id ?? null;
    if (!previous || previous === activeCafe?.id) return;
    setMessages([]);
    setSending(false);
    setAppliedPreferences({ dietary: null, allergens: [] });
    setCompletedOrder(null);
    setOrderNotice(null);
    setCartOpen(false);
    setAllergyOpen(false);
    setCheckoutOpen(false);
    resetCart();
    scrollRef.current?.scrollTo({ top: 0 });
  }, [activeCafe?.id, resetCart]);

  // Load the specials, conversation history and cart of the session
  useEffect(() => {
    setSpecials(null);
    if (!sessionId) return undefined;
    let stale = false;
    refreshCart();
    getSpecials(sessionId)
      .then((items) => !stale && setSpecials(items || []))
      .catch((err) => {
        console.error("Could not load the specials", err);
        if (!stale) setSpecials([]);
      });
    getSessionMessages(sessionId)
      .then((data) => {
        if (!stale && data?.messages?.length) setMessages(data.messages);
      })
      .catch((err) => console.error("Could not load message history", err));
    return () => {
      stale = true;
    };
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
    if (!text || sending || isClosed || !sessionId) return;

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
      if (sessionRef.current !== sessionId) return;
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
      if (sessionRef.current !== sessionId) return;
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
      if (sessionRef.current === sessionId) setSending(false);
    }
  };

  // Only the address changes. A route change would rebuild the whole page, which showed as a flash.
  // A switch from the header skips the "which cafe" step and opens straight on the new cafe's welcome.
  const [switchedFromHeader, setSwitchedFromHeader] = useState(false);
  const handleSelectCafe = (cafe, fromHeader = false) => {
    if (!cafe || cafe.id === activeCafe?.id) return;
    setSwitchedFromHeader(fromHeader);
    window.history.pushState(null, "", `/${toCafeSlug(cafe.name)}`);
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

  // Allergies changed from the order slip go onto the placed order, so staff see them
  const handleSaveOrderAllergies = async (allergens) => {
    const { order_id, access_token } = completedOrder;
    try {
      const updated = await updateOrderAllergies(order_id, access_token, allergens);
      setCompletedOrder((prev) => (prev?.order_id === order_id ? { ...prev, ...updated, access_token } : prev));
      setOrderNotice(null);
      setRecentOrders((prev) => {
        const next = prev.map((o) =>
          o.order_id === order_id ? { ...o, declared_allergens: updated.declared_allergens } : o
        );
        try {
          window.localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(next));
        } catch (e) {}
        return next;
      });
    } catch (err) {
      if (err.status !== 409) throw err; // the picker shows it and the customer can retry
      // Too late: close the picker, lock the button and say who to tell
      setCompletedOrder((prev) => (prev?.order_id === order_id ? { ...prev, allergy_edit_deadline: null } : prev));
      setOrderNotice(err.message);
    }
  };

  const handleSelectOption = (label, optionData) => {
    handleSendMessage(label, optionData);
  };

  const handleClearDietary = () => {
    handleSendMessage("I have no dietary preference", { dietary: "no_preference" });
    setAppliedPreferences((p) => ({ ...p, dietary: null }));
  };

  // Add a suggested item. Allergies are asked at checkout, so only a clash with a saved one is mentioned here.
  const handleAddItem = async (itemId) => {
    let matchedItem = specials?.find((s) => s.item_id === itemId) || null;
    for (const msg of matchedItem ? [] : messages) {
      const found = msg.suggestions?.find((s) => s.item_id === itemId);
      if (found) {
        matchedItem = found;
        break;
      }
    }
    const name = matchedItem?.name || "Item";
    const itemAllergens = matchedItem?.allergens || [];

    const result = await addItem(itemId, 1);
    if (sessionRef.current !== sessionId) return;
    if (!result?.ok) {
      // Throw so the card shows its error state instead of "Added"
      throw new Error(result?.reason || `Could not add ${name} to your cart.`);
    }

    const conflicts = findConflicts(itemAllergens, appliedPreferences.allergens);
    const notes = conflicts.length
      ? [{ tone: "danger", text: `Heads up: ${name} lists ${conflicts.join(", ")}, which you said you avoid. Please check with our staff.` }]
      : [];

    setMessages((prev) => [
      ...prev,
      { role: "assistant", content: `Added ${name} to your cart.`, notes, created_at: nowIso() },
    ]);
  };

  const closeCart = useCallback(() => setCartOpen(false), []);
  const closeAllergyCheck = useCallback(() => setAllergyOpen(false), []);
  const closeCheckout = useCallback(() => setCheckoutOpen(false), []);
  const closeHistory = useCallback(() => setHistoryOpen(false), []);

  const cartCount = cart.lines?.reduce((sum, item) => sum + item.quantity, 0) || 0;
  const hasFilters = Boolean(appliedPreferences.dietary);
  // Before ordering allergies can be edited any time; on a placed order only for a short window
  const orderAllergySecondsLeft = useOrderDeadline(completedOrder, "allergy_edit_deadline");
  const openAllergyEdit = () => {
    setAllergyMode("edit");
    setAllergyOpen(true);
  };
  // Quick replies stay answerable until the customer sends their next message
  const lastUserIndex = messages.reduce((acc, m, i) => (m.role === "user" ? i : acc), -1);
  // Only the newest question can be answered, so an older one never overwrites a newer answer
  const lastQuestionIndex = messages.reduce((acc, m, i) => (m.options ? i : acc), -1);
  const showCartButton = activeCafe && !isClosed && !completedOrder;
  const chatDisabled = sending || isClosed || !sessionId;

  return (
    <div className="h-[100dvh] flex flex-col lg:max-w-[1024px] lg:mx-auto lg:px-xl lg:py-xl lg:gap-lg">
      {/* Frosted header */}
      <header className="sticky top-0 z-30 bg-surface/90 backdrop-blur-md border-b border-border-subtle px-lg py-md flex items-center justify-between gap-sm lg:rounded-xl lg:border lg:px-xl lg:shadow-sm">
        <div className="flex items-center gap-md min-w-0">
          <div className="hidden lg:flex w-10 h-10 rounded-xl bg-terracotta-tint items-center justify-center shrink-0">
            <Icon name="coffee" className="w-5 h-5 text-terracotta" />
          </div>
          <div className="min-w-0">
            {activeCafe ? (
            <div className="relative inline-flex items-center max-w-full">
              <select
                aria-label="Switch cafe"
                value={activeCafe.id}
                onChange={(e) => handleSelectCafe(cafes.find((c) => c.id === e.target.value), true)}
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
            ) : (
              <h1 className="font-headline text-title-md lg:text-title-lg text-espresso">No Talk Only Food</h1>
            )}
            <p className="font-body text-body-sm text-taupe-accessible truncate">
              {isClosed || completedOrder ? (
                "Ordering completed"
              ) : !activeCafe ? (
                "Select your cafe to start"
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
              onEditAllergies={orderAllergySecondsLeft > 0 ? openAllergyEdit : null}
              allergySecondsLeft={orderAllergySecondsLeft}
            />
          </main>
        ) : (
          <main className="flex-1 min-h-0 flex flex-col lg:bg-surface lg:rounded-xl lg:border lg:border-border-subtle lg:shadow-sm overflow-hidden">
            <div ref={scrollRef} className="flex-1 overflow-y-auto">
              <div className="max-w-2xl mx-auto lg:max-w-none px-lg py-lg lg:p-xl flex flex-col gap-lg">
                {cafesError ? (
                  <ErrorCard
                    title={cafesError === WAKE_UP_FAILED ? "Still waking up" : "Unable to Connect"}
                    message={cafesError}
                    onRetry={loadCafes}
                  />
                ) : (
                  <ChatOpening
                    cafes={cafes}
                    cafesLoading={cafesLoading}
                    cafe={activeCafe}
                    switched={switchedFromHeader}
                    onSelectCafe={(cafe) => handleSelectCafe(cafe, false)}
                    sessionId={sessionId}
                    specials={sessionError ? [] : specials}
                    onAdd={handleAddItem}
                    onAsk={handleSendMessage}
                    disabled={chatDisabled}
                  />
                )}
                {sessionError && <ErrorCard title="Unable to Connect" message={sessionError} onRetry={refreshSession} />}

                {messages.map((m, idx) => (
                  <ChatMessage
                    key={m.id ?? idx}
                    message={m}
                    onAddSuggestion={handleAddItem}
                    onSelectOption={handleSelectOption}
                    disabled={sending || isClosed}
                    isLatest={idx > lastUserIndex && idx === lastQuestionIndex}
                    savedAllergens={appliedPreferences.allergens}
                  />
                ))}
                {sending && <TypingIndicator />}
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
                  </div>
                )}

                {activeCafe && sessionId && !isClosed && (
                  <AllergyIndicator
                    allergens={appliedPreferences.allergens}
                    onEdit={openAllergyEdit}
                    disabled={sending}
                    compact
                    className="lg:hidden"
                  />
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
                      placeholder={activeCafe ? "Message cafe bot…" : "Select your cafe first…"}
                      aria-label="Message cafe bot"
                      disabled={sending || !sessionId}
                      maxLength={500}
                      className="flex-1 min-w-0 min-h-[44px] rounded-full border border-border-subtle bg-cream lg:bg-surface px-lg py-sm font-body text-body-md text-espresso placeholder:text-taupe focus:border-terracotta focus:ring-2 focus:ring-terracotta/25 focus:outline-none disabled:opacity-60"
                    />
                    <button
                      type="submit"
                      aria-label="Send message"
                      disabled={chatDisabled || !inputValue.trim()}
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
              setAllergyMode("checkout");
              setAllergyOpen(true);
            }}
            allergens={appliedPreferences.allergens}
            onEditAllergies={!isClosed && sessionId ? openAllergyEdit : null}
            disabled={sending || isClosed}
          />
      </div>

      <AllergyCheck
        sessionId={sessionId}
        lines={completedOrder ? [] : cart.lines || []}
        savedAllergens={completedOrder ? completedOrder.declared_allergens || [] : appliedPreferences.allergens}
        isOpen={allergyOpen}
        mode={allergyMode}
        onSave={completedOrder ? handleSaveOrderAllergies : null}
        secondsLeft={orderAllergySecondsLeft}
        onClose={closeAllergyCheck}
        onContinue={(saved) => {
          if (completedOrder) {
            setAllergyOpen(false);
            return;
          }
          setAppliedPreferences(toAppliedPreferences(saved));
          setAllergyOpen(false);
          if (allergyMode === "checkout") setCheckoutOpen(true);
        }}
      />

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
              customer_name: order.customer_name,
              contact: order.contact,
              total: order.total,
              created_at: order.created_at || nowIso(),
              declared_allergens: order.declared_allergens || [],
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

      <OrderStatusToasts toasts={statusToasts} onDismiss={dismissStatusToast} />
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
        <span className="font-label text-label-lg">Retry connection</span>
      </button>
    </section>
  );
}
