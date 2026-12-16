"use client";

import { useEffect, useRef } from "react";
import { getCustomerOrder } from "../lib/api";

const POLL_MS = 15000;
const MAX_BACKOFF_MS = 120000;
const WATCH_WINDOW_MS = 6 * 60 * 60 * 1000;
const MAX_WATCHED = 5;
export const ACTIVE_ORDER_STATUSES = ["placed", "preparing", "ready"];

// Orders on this device that staff may still move: active, placed in the last 6 hours, newest 5.
function ordersToWatch(orders, skip) {
  const cutoff = Date.now() - WATCH_WINDOW_MS;
  return orders
    .filter((o) => o?.order_id && o.access_token && ACTIVE_ORDER_STATUSES.includes(o.status) && !skip.has(o.order_id))
    .filter((o) => {
      const t = new Date(o.created_at).getTime();
      return Number.isNaN(t) || t >= cutoff;
    })
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at))
    .slice(0, MAX_WATCHED);
}

/**
 * Polls this device's active orders and calls onStatusChange(summary, freshOrder) when staff move one.
 * `orders` are the stored My Orders summaries; their saved status is the last known one, so a reload
 * doesn't announce the same change twice. Completed or cancelled orders drop out of the watch list.
 */
export function useOrderStatusWatcher(orders, onStatusChange) {
  const ordersRef = useRef(orders);
  ordersRef.current = orders;
  const onChangeRef = useRef(onStatusChange);
  onChangeRef.current = onStatusChange;

  useEffect(() => {
    let timer = null;
    let stopped = false;
    let inFlight = false;
    let delay = POLL_MS;
    // Orders the server no longer lets us read (unknown, or the token was rejected): stop asking.
    const unreadable = new Set();

    const schedule = (ms) => {
      clearTimeout(timer);
      if (!stopped) timer = setTimeout(check, ms);
    };

    async function check() {
      if (stopped || inFlight) return;
      const watch = ordersToWatch(ordersRef.current || [], unreadable);
      if (watch.length === 0) {
        schedule(POLL_MS);
        return;
      }
      inFlight = true;
      let failed = false;
      await Promise.all(
        watch.map(async (summary) => {
          try {
            const fresh = await getCustomerOrder(summary.order_id, summary.access_token);
            if (!stopped && fresh?.status && fresh.status !== summary.status) {
              onChangeRef.current?.(summary, fresh);
            }
          } catch (err) {
            if ([401, 403, 404].includes(err?.status)) unreadable.add(summary.order_id);
            else failed = true;
          }
        })
      );
      inFlight = false;
      // Back off quietly while the server is unreachable; return to normal once it answers.
      delay = failed ? Math.min(delay * 2, MAX_BACKOFF_MS) : POLL_MS;
      schedule(delay);
    }

    const checkNow = () => {
      if (document.visibilityState === "visible") {
        delay = POLL_MS;
        schedule(0);
      }
    };

    schedule(1000);
    window.addEventListener("focus", checkNow);
    document.addEventListener("visibilitychange", checkNow);
    return () => {
      stopped = true;
      clearTimeout(timer);
      window.removeEventListener("focus", checkNow);
      document.removeEventListener("visibilitychange", checkNow);
    };
  }, []);
}

// The customer-facing line for a status change, or null when there's nothing to announce.
export function orderStatusMessage(order) {
  const n = order.order_id;
  const dineIn = order.order_type === "dine_in";
  switch (order.status) {
    case "preparing":
      return `Order #${n} is being prepared. The kitchen has started on it.`;
    case "ready":
      return dineIn
        ? `Order #${n} is ready! Our staff will bring it to your table${order.table_number ? ` (Table ${order.table_number})` : ""} shortly.`
        : `Order #${n} is ready! Kindly collect it from the counter.`;
    case "completed":
      return dineIn ? `Order #${n} has been served. Enjoy your meal!` : `Order #${n} has been collected. Thank you, enjoy!`;
    default:
      return null;
  }
}
