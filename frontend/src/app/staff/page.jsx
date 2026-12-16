"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  getCafes, staffLogin, staffGetOrders, staffUpdateOrderStatus,
  staffGetMenu, staffToggleAvailability, staffGetReviewItems, staffReviewItem,
} from "../../lib/api";
import StaffOrdersSection from "../../components/StaffOrdersSection";
import StaffReviewQueue from "../../components/StaffReviewQueue";
import StaffMenuAvailability from "../../components/StaffMenuAvailability";
import StaffLogin from "../../components/StaffLogin";
import StaffHeader from "../../components/StaffHeader";
import Icon from "../../components/Icon";

const STAFF_TOKEN_KEY = "cafe_staff_jwt";
const STAFF_CAFE_KEY = "cafe_staff_cafe_id";
const STAFF_USERNAME_KEY = "cafe_staff_username";
const POLL_INTERVAL_MS = 15000;
const NEW_ORDER_HIGHLIGHT_MS = 10000;
const BASE_TITLE = "Staff · No Talk Only Food";
const ACTIVE_STATUSES = ["placed", "preparing", "ready"];

function clearStoredSession() {
  window.localStorage.removeItem(STAFF_TOKEN_KEY);
  window.localStorage.removeItem(STAFF_CAFE_KEY);
  window.localStorage.removeItem(STAFF_USERNAME_KEY);
}

function isConnectionError(e) {
  return (e?.status === 503 || e?.status === 504) && !e?.detail;
}

function Banner({ tone = "error", children, onDismiss }) {
  const styles =
    tone === "warning"
      ? "border-amber/40 bg-amber-tint text-on-amber-tint"
      : "border-brick-red/30 bg-brick-red-tint text-on-brick-red-tint";
  return (
    <div role="alert" className={`rounded-xl border p-lg flex items-center justify-between gap-md ${styles}`}>
      <div className="flex items-center gap-sm">
        <Icon name="alert-circle" className={`w-5 h-5 shrink-0 ${tone === "warning" ? "text-amber" : "text-brick-red"}`} />
        <span className="font-body text-body-md">{children}</span>
      </div>
      {onDismiss && (
        <button type="button" onClick={onDismiss} className="font-label text-label-md underline cursor-pointer shrink-0">
          Dismiss
        </button>
      )}
    </div>
  );
}

function TabButton({ active, onClick, label, count, countClass, controls }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      aria-controls={controls}
      onClick={onClick}
      className={`min-h-[44px] px-lg py-sm rounded-full font-label text-label-lg inline-flex items-center gap-sm cursor-pointer transition-colors duration-state-change ${
        active ? "bg-espresso text-on-primary" : "bg-surface border border-border-subtle text-espresso hover:bg-surface-warm"
      }`}
    >
      <span>{label}</span>
      {count > 0 && (
        <span className={`px-2 py-0.5 rounded-full font-label text-label-sm tabular-nums ${countClass}`}>{count}</span>
      )}
    </button>
  );
}

export default function StaffPage() {
  // False until localStorage has been read, so a logged-in user never sees the login card flash.
  const [authChecked, setAuthChecked] = useState(false);
  const [token, setToken] = useState(null);
  const [cafeId, setCafeId] = useState("");
  const [cafeName, setCafeName] = useState("");
  const [staffUsername, setStaffUsername] = useState("");
  const [tab, setTab] = useState("orders");
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [toast, setToast] = useState("");
  const [loading, setLoading] = useState(false);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [updating, setUpdating] = useState(null); // { orderId, status } while a status change runs
  const [busyItemId, setBusyItemId] = useState(null);
  const [orders, setOrders] = useState([]);
  const [menu, setMenu] = useState([]);
  const [reviewItems, setReviewItems] = useState([]);
  const [newOrderIds, setNewOrderIds] = useState(() => new Set());
  const [pendingToggleIds, setPendingToggleIds] = useState(() => new Set());

  // Availability values flipped optimistically and still in flight, so a poll can't undo them mid-request.
  const pendingAvailabilityRef = useRef(new Map());
  // Items just reviewed here; a poll that started before the save must not bring them back.
  const recentlyReviewedRef = useRef(new Map());

  // Order ids seen in the last load (null before the first one, so the initial list isn't flagged as new).
  const knownOrderIdsRef = useRef(null);
  const highlightTimersRef = useRef([]);

  const resetSessionState = useCallback(() => {
    knownOrderIdsRef.current = null;
    highlightTimersRef.current.forEach(clearTimeout);
    highlightTimersRef.current = [];
    setNewOrderIds(new Set());
    pendingAvailabilityRef.current.clear();
    recentlyReviewedRef.current.clear();
    setToast("");
    setPendingToggleIds(new Set());
    setOrders([]);
    setMenu([]);
    setReviewItems([]);
    setLastUpdated(null);
    setLoadError("");
    setActionError("");
    setTab("orders");
  }, []);

  const flagNewOrders = useCallback((list) => {
    const ids = list.map((o) => o.order_id);
    const known = knownOrderIdsRef.current;
    if (known) {
      const fresh = ids.filter((id) => !known.has(id));
      if (fresh.length > 0) {
        setNewOrderIds((prev) => new Set([...prev, ...fresh]));
        const timer = setTimeout(() => {
          setNewOrderIds((prev) => {
            const next = new Set(prev);
            fresh.forEach((id) => next.delete(id));
            return next;
          });
        }, NEW_ORDER_HIGHLIGHT_MS);
        highlightTimersRef.current.push(timer);
      }
    }
    knownOrderIdsRef.current = new Set(ids);
  }, []);

  const loadData = useCallback(async (jwt) => {
    setLoading(true);
    try {
      const [o, m, r] = await Promise.all([staffGetOrders(jwt), staffGetMenu(jwt), staffGetReviewItems(jwt)]);
      const list = o || [];
      flagNewOrders(list);
      setOrders(list);
      const pending = pendingAvailabilityRef.current;
      setMenu((m || []).map((it) => (pending.has(it.id) ? { ...it, is_available: pending.get(it.id) } : it)));
      const reviewed = recentlyReviewedRef.current;
      const cutoff = Date.now() - 2 * POLL_INTERVAL_MS;
      reviewed.forEach((at, id) => { if (at < cutoff) reviewed.delete(id); });
      setReviewItems((r || []).filter((it) => !reviewed.has(it.id)));
      setLastUpdated(new Date());
      setLoadError("");
    } catch (e) {
      if (e.status === 401) {
        clearStoredSession();
        setToken(null);
        setStaffUsername("");
        resetSessionState();
      } else if (isConnectionError(e)) {
        setLoadError("Lost connection to the server. Retrying automatically…");
      } else {
        setLoadError(e.message || "Failed to load staff data.");
      }
    } finally {
      setLoading(false);
    }
  }, [flagNewOrders, resetSessionState]);

  useEffect(() => {
    const saved = window.localStorage.getItem(STAFF_TOKEN_KEY);
    const savedCafe = window.localStorage.getItem(STAFF_CAFE_KEY) || "";
    if (saved) {
      setToken(saved);
      setCafeId(savedCafe);
      setStaffUsername(window.localStorage.getItem(STAFF_USERNAME_KEY) || "");
      loadData(saved);
    }
    setAuthChecked(true);
  }, [loadData]);

  useEffect(() => () => highlightTimersRef.current.forEach(clearTimeout), []);

  // Poll orders and menu every 15s while logged in so kitchen staff see new orders automatically.
  useEffect(() => {
    if (!token) return;
    const timer = setInterval(() => loadData(token), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [token, loadData]);

  // Show the cafe's name rather than its id; the id stays as the fallback.
  useEffect(() => {
    if (!cafeId) return;
    let cancelled = false;
    setCafeName("");
    getCafes()
      .then((cafes) => {
        const match = (cafes || []).find((c) => c.id === cafeId);
        if (!cancelled && match?.name) setCafeName(match.name);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [cafeId]);

  // "(N) Staff · …" in the browser tab while N orders are waiting to be started.
  const placedCount = orders.filter((o) => o.status === "placed").length;
  useEffect(() => {
    document.title = token && placedCount > 0 ? `(${placedCount}) ${BASE_TITLE}` : BASE_TITLE;
  }, [token, placedCount]);
  useEffect(() => () => { document.title = BASE_TITLE; }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 3000);
    return () => clearTimeout(timer);
  }, [toast]);

  // Action errors clear themselves after a while; load errors clear on the next good poll.
  useEffect(() => {
    if (!actionError) return;
    const timer = setTimeout(() => setActionError(""), 8000);
    return () => clearTimeout(timer);
  }, [actionError]);

  // Errors propagate to StaffLogin, which shows them in friendly words.
  const handleLogin = async (username, password) => {
    const res = await staffLogin(username, password);
    const name = res.username || username;
    window.localStorage.setItem(STAFF_TOKEN_KEY, res.access_token);
    window.localStorage.setItem(STAFF_CAFE_KEY, res.cafe_id);
    window.localStorage.setItem(STAFF_USERNAME_KEY, name);
    resetSessionState();
    setToken(res.access_token);
    setCafeId(res.cafe_id);
    setStaffUsername(name);
    loadData(res.access_token);
  };

  const handleLogout = () => {
    clearStoredSession();
    setToken(null);
    setStaffUsername("");
    resetSessionState();
  };

  const handleUpdateStatus = async (orderId, nextStatus) => {
    setActionError("");
    setUpdating({ orderId, status: nextStatus });
    try {
      await staffUpdateOrderStatus(token, orderId, nextStatus);
      await loadData(token);
    } catch (err) {
      if (err.status === 401) {
        await loadData(token); // surfaces the expired session and returns to login
      } else if (err.status === 409) {
        setActionError(`Order #${orderId} has already moved on (maybe from another screen or the customer cancelled). The list has been refreshed.`);
        await loadData(token);
      } else if (isConnectionError(err)) {
        setActionError(`Couldn't reach the server to update order #${orderId}. Please try again.`);
      } else {
        setActionError(err.message || `Could not update order #${orderId}.`);
      }
    } finally {
      setUpdating(null);
    }
  };

  // payload is { needs_review: false } for "Looks right", plus only the fields staff changed when editing.
  // Resolves true on success so the card can close; on failure the card stays with its edits.
  const handleReviewItem = async (item, payload) => {
    setActionError("");
    setBusyItemId(item.id);
    try {
      const updated = await staffReviewItem(token, item.id, payload);
      recentlyReviewedRef.current.set(item.id, Date.now());
      setReviewItems((prev) => prev.filter((it) => it.id !== item.id));
      setMenu((prev) => prev.map((it) => (it.id === item.id ? { ...it, ...(updated || payload) } : it)));
      setToast(`${item.name} marked reviewed`);
      return true;
    } catch (err) {
      if (err.status === 401) {
        await loadData(token);
      } else if (err.status === 404) {
        setActionError(`"${item.name}" is no longer on the menu. The list has been refreshed.`);
        await loadData(token);
      } else if (err.status === 422) {
        setActionError(`Some of the values for "${item.name}" weren't accepted. Please check them and try again.`);
      } else if (isConnectionError(err)) {
        setActionError(`Couldn't reach the server to save "${item.name}". Please try again.`);
      } else {
        setActionError(`Could not save "${item.name}": ${err.message || "please try again."}`);
      }
      return false;
    } finally {
      setBusyItemId(null);
    }
  };

  // Optimistic: flip the switch at once, confirm with the server's copy, roll back if it fails.
  const handleToggleAvailability = async (item) => {
    if (pendingAvailabilityRef.current.has(item.id)) return;
    const next = !item.is_available;
    const setAvailability = (id, value) =>
      setMenu((prev) => prev.map((it) => (it.id === id ? { ...it, is_available: value } : it)));

    setActionError("");
    pendingAvailabilityRef.current.set(item.id, next);
    setPendingToggleIds((prev) => new Set(prev).add(item.id));
    setAvailability(item.id, next);
    try {
      const updated = await staffToggleAvailability(token, item.id, next);
      pendingAvailabilityRef.current.delete(item.id);
      if (updated?.id === item.id) {
        setMenu((prev) => prev.map((it) => (it.id === item.id ? { ...it, ...updated } : it)));
      }
    } catch (err) {
      pendingAvailabilityRef.current.delete(item.id);
      setAvailability(item.id, item.is_available);
      if (err.status === 401) {
        await loadData(token);
      } else if (isConnectionError(err)) {
        setActionError(`Couldn't reach the server, so "${item.name}" is still ${item.is_available ? "available" : "unavailable"}. Please try again.`);
      } else {
        setActionError(`Could not update "${item.name}": ${err.message || "please try again."}`);
      }
    } finally {
      setPendingToggleIds((prev) => {
        const s = new Set(prev);
        s.delete(item.id);
        return s;
      });
    }
  };

  if (!authChecked) return null;

  if (!token) {
    return <StaffLogin onLogin={handleLogin} />;
  }

  const activeCount = orders.filter((o) => ACTIVE_STATUSES.includes(o.status)).length;
  const availableCount = menu.filter((it) => it.is_available).length;

  return (
    <div className="min-h-screen bg-cream">
      <div className="sticky top-0 z-20 bg-cream/95 backdrop-blur-sm">
        <div className="max-w-[1200px] mx-auto px-lg sm:px-xl pt-lg sm:pt-xl pb-md">
          <StaffHeader
            cafeName={cafeName || cafeId}
            username={staffUsername}
            lastUpdated={lastUpdated}
            loading={loading}
            onRefresh={() => loadData(token)}
            onLogout={handleLogout}
          />
        </div>
      </div>

      <main className="max-w-[1200px] mx-auto px-lg sm:px-xl pb-2xl flex flex-col gap-xl">
        {loadError && <Banner>{loadError}</Banner>}
        {actionError && <Banner tone="warning" onDismiss={() => setActionError("")}>{actionError}</Banner>}

        <nav className="flex flex-wrap items-center gap-sm border-b border-border-subtle pb-md" role="tablist" aria-label="Staff sections">
          <TabButton
            active={tab === "orders"}
            onClick={() => setTab("orders")}
            label="Orders"
            count={activeCount}
            countClass={tab === "orders" ? "bg-primary text-on-primary" : "bg-terracotta-tint text-on-terracotta-tint"}
            controls="staff-panel-orders"
          />
          <TabButton
            active={tab === "menu"}
            onClick={() => setTab("menu")}
            label="Menu"
            count={availableCount}
            countClass="bg-sage-tint text-on-sage-tint"
            controls="staff-panel-menu"
          />
          <TabButton
            active={tab === "review"}
            onClick={() => setTab("review")}
            label="Needs Review"
            count={reviewItems.length}
            countClass="bg-amber-tint text-on-amber-tint"
            controls="staff-panel-review"
          />
        </nav>

        {tab === "orders" && (
          <div id="staff-panel-orders" role="tabpanel">
            <StaffOrdersSection
              orders={orders}
              updating={updating}
              newOrderIds={newOrderIds}
              onUpdateStatus={handleUpdateStatus}
            />
          </div>
        )}
        {tab === "menu" && (
          <div id="staff-panel-menu" role="tabpanel">
            <StaffMenuAvailability menu={menu} pendingIds={pendingToggleIds} onToggle={handleToggleAvailability} />
          </div>
        )}
        {tab === "review" && (
          <div id="staff-panel-review" role="tabpanel">
            <StaffReviewQueue items={reviewItems} busyItemId={busyItemId} onReview={handleReviewItem} />
          </div>
        )}
      </main>

      <div aria-live="polite" className="fixed bottom-xl inset-x-0 flex justify-center pointer-events-none z-30 px-lg">
        {toast && (
          <div role="status" className="animate-rise-in rounded-full bg-espresso text-on-primary shadow-lg px-lg py-sm font-label text-label-lg inline-flex items-center gap-sm">
            <Icon name="check" className="w-4 h-4 text-sage-tint" />
            {toast}
          </div>
        )}
      </div>
    </div>
  );
}
