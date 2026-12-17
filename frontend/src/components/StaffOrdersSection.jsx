"use client";

import { useEffect, useState } from "react";
import Icon from "./Icon";
import StatusBadge from "./StatusBadge";
import { formatPrice, capitalize } from "../lib/format";
import { allergenKey } from "../lib/allergens";

// Matches VALID_TRANSITIONS in backend/app/services/staff_service.py
export const VALID_TRANSITIONS = {
  placed: ["preparing", "completed"],
  preparing: ["ready", "completed"],
  ready: ["completed"],
  completed: [],
  cancelled: [],
};

const ACTIVE_STATUSES = ["placed", "preparing", "ready"];

const FILTERS = [
  { key: "active", label: "Active", match: (s) => ACTIVE_STATUSES.includes(s), empty: "No active orders right now" },
  { key: "placed", label: "Placed", match: (s) => s === "placed", empty: "No new orders waiting" },
  { key: "preparing", label: "Preparing", match: (s) => s === "preparing", empty: "Nothing is being prepared" },
  { key: "ready", label: "Ready", match: (s) => s === "ready", empty: "No orders waiting for pickup" },
  { key: "completed", label: "Completed", match: (s) => s === "completed", empty: "No completed orders yet" },
  { key: "cancelled", label: "Cancelled", match: (s) => s === "cancelled", empty: "No cancelled orders" },
  { key: "all", label: "All", match: () => true, empty: "No orders yet" },
];

// The natural next step for each status, styled like design screen K.
const PRIMARY_ACTION = {
  placed: { to: "preparing", label: "Start preparing", className: "bg-primary text-on-primary hover:bg-terracotta-hover" },
  preparing: { to: "ready", label: "Mark ready", className: "bg-secondary text-on-secondary hover:bg-sage-hover" },
  ready: { to: "completed", label: "Mark completed", className: "bg-espresso text-on-primary hover:bg-espresso/90" },
};

function timeAgo(iso, now) {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "";
  const mins = Math.max(0, Math.floor((now - t) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} h ${mins % 60} min ago`;
  return new Date(iso).toLocaleDateString([], { day: "numeric", month: "short" });
}

function orderWhere(order) {
  if (order.order_type === "dine_in") return order.table_number ? `Dine-In • Table ${order.table_number}` : "Dine-In";
  // The API sends staff only the first name and a masked phone (•••• 1234).
  const who = [order.customer_name, order.contact].filter(Boolean).join(" • ");
  return who ? `Takeaway • ${who}` : "Takeaway";
}

function OrderCard({ order, now, isNew, updatingStatus, onUpdateStatus }) {
  const allowed = VALID_TRANSITIONS[order.status] || [];
  const primary = PRIMARY_ACTION[order.status];
  const showComplete = allowed.includes("completed") && primary?.to !== "completed";
  const busy = Boolean(updatingStatus);
  const items = Array.isArray(order.items) ? order.items : [];
  const declared = Array.isArray(order.declared_allergens) ? order.declared_allergens : [];
  const declaredKeys = new Set(declared.map(allergenKey));
  const clashes = (item) => (item.allergens || []).filter((a) => declaredKeys.has(allergenKey(a)));
  const clashingDishes = items.filter((i) => clashes(i).length > 0).map((i) => i.item_name);

  const actionButton = (to, label, className) => (
    <button
      type="button"
      disabled={busy}
      onClick={() => onUpdateStatus(order.order_id, to)}
      className={`min-h-[44px] px-md rounded-md font-label text-label-md inline-flex items-center justify-center gap-xs cursor-pointer transition-colors duration-state-change disabled:opacity-60 disabled:cursor-not-allowed ${className}`}
    >
      {updatingStatus === to && <Icon name="loader" className="w-4 h-4 animate-spin" />}
      {label}
    </button>
  );

  return (
    <article
      className={`bg-surface rounded-xl border p-lg shadow-sm flex flex-col gap-md transition-shadow duration-surface-enter ${
        isNew ? "border-terracotta ring-2 ring-terracotta/40 animate-rise-in" : "border-border-subtle"
      }`}
    >
      <div className="flex items-start justify-between gap-md">
        <div className="min-w-0">
          <div className="flex items-center gap-sm">
            <h3 className="font-title text-title-lg text-espresso">
              Order <span className="font-mono">#{order.order_id}</span>
            </h3>
            {isNew && (
              <span className="px-sm py-[2px] rounded-full bg-terracotta text-on-primary font-label text-label-sm">New</span>
            )}
          </div>
          <p className="font-body text-body-sm text-taupe-accessible break-words">{orderWhere(order)}</p>
          {order.created_at && (
            <p className="font-body text-body-sm text-taupe-accessible flex items-center gap-xs mt-[2px]">
              <Icon name="clock" className="w-3.5 h-3.5" />
              <time dateTime={order.created_at} title={new Date(order.created_at).toLocaleString()}>
                {timeAgo(order.created_at, now)}
              </time>
            </p>
          )}
        </div>
        <StatusBadge status={order.status} />
      </div>

      {declared.length > 0 && (
        <div role="note" className="rounded-md border border-brick-red/40 bg-brick-red-tint text-on-brick-red-tint px-md py-sm flex items-start gap-sm">
          <Icon name="alert-triangle" className="w-4 h-4 shrink-0 mt-[2px] text-brick-red" />
          <div className="min-w-0">
            <p className="font-label text-label-md">Allergy: {declared.map(capitalize).join(", ")}</p>
            {clashingDishes.length > 0 && (
              <p className="font-body text-body-sm">Contains a declared allergen: {clashingDishes.join(", ")}</p>
            )}
          </div>
        </div>
      )}

      {items.length > 0 && (
        <ul className="font-body text-body-sm text-espresso flex flex-col gap-sm border-y border-border-subtle py-md">
          {items.map((item, idx) => (
            <li key={`${item.menu_item_id ?? "x"}-${idx}`} className="flex flex-col gap-xs">
              <div className="flex items-baseline justify-between gap-md">
                <span>
                  <span className="font-mono font-semibold">{item.quantity}×</span> {item.item_name}
                </span>
                <span className="tabular-nums text-taupe-accessible shrink-0">{formatPrice(item.line_total)}</span>
              </div>
              {item.allergens?.length > 0 && (
                <div className="flex flex-wrap gap-xs" aria-label={`${item.item_name} allergens`}>
                  {item.allergens.map((a) => {
                    const hit = declaredKeys.has(allergenKey(a));
                    return (
                      <span
                        key={a}
                        className={`inline-flex items-center gap-[2px] px-sm py-[1px] rounded-full font-label text-label-sm ${
                          hit ? "bg-brick-red text-on-primary" : "bg-surface-warm text-taupe-accessible"
                        }`}
                      >
                        {hit && <Icon name="alert-triangle" className="w-3 h-3" />}
                        {capitalize(a)}
                      </span>
                    );
                  })}
                </div>
              )}
              {item.special_request && (
                <div className="rounded-md bg-amber-tint text-on-amber-tint px-md py-sm flex items-start gap-sm">
                  <Icon name="message-square" className="w-4 h-4 shrink-0 mt-[2px]" />
                  <div className="min-w-0">
                    <p className="font-label text-label-sm">Special request · not guaranteed</p>
                    <p className="font-body text-body-sm italic break-words">“{item.special_request}”</p>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      <div className="flex items-center justify-between">
        <span className="font-body text-body-sm text-taupe-accessible">Total</span>
        <span className="font-title text-title-md text-espresso tabular-nums">{formatPrice(order.total)}</span>
      </div>

      {primary && (
        <div className={`grid gap-sm ${showComplete ? "grid-cols-[2fr_1fr]" : "grid-cols-1"}`}>
          {actionButton(primary.to, primary.label, primary.className)}
          {showComplete &&
            actionButton("completed", "Complete", "bg-surface-warm text-espresso border border-border-subtle hover:bg-sage-tint")}
        </div>
      )}
    </article>
  );
}

// Orders view of the staff portal: status filter chips with counts and order cards.
export default function StaffOrdersSection({ orders, updating, newOrderIds, onUpdateStatus }) {
  const [filter, setFilter] = useState("active");
  const [now, setNow] = useState(() => Date.now());

  // Keep "x min ago" labels fresh between polls.
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => setNow(Date.now()), [orders]);

  const current = FILTERS.find((f) => f.key === filter) || FILTERS[0];
  const visible = orders.filter((o) => current.match(o.status));

  return (
    <section className="flex flex-col gap-lg" aria-label="Orders">
      <div className="flex flex-wrap items-center gap-sm" role="group" aria-label="Filter orders by status">
        <span className="font-label text-label-md text-taupe-accessible">Filter:</span>
        {FILTERS.map((f) => {
          const count = orders.filter((o) => f.match(o.status)).length;
          const active = f.key === filter;
          return (
            <button
              key={f.key}
              type="button"
              aria-pressed={active}
              onClick={() => setFilter(f.key)}
              className={`min-h-[36px] px-md py-xs rounded-full font-label text-label-sm inline-flex items-center gap-xs cursor-pointer transition-colors duration-state-change ${
                active ? "bg-primary text-on-primary" : "bg-surface border border-border-subtle text-espresso hover:bg-surface-warm"
              }`}
            >
              {f.label}
              <span
                className={`min-w-[20px] px-[6px] rounded-full tabular-nums text-center ${
                  active ? "bg-on-primary/20" : "bg-surface-warm text-taupe-accessible"
                }`}
              >
                {count}
              </span>
            </button>
          );
        })}
      </div>

      {visible.length === 0 ? (
        <div className="bg-surface rounded-xl border border-dashed border-border-subtle p-2xl flex flex-col items-center gap-sm text-center">
          <div className="w-12 h-12 rounded-full bg-surface-warm flex items-center justify-center">
            <Icon name="inbox" className="w-6 h-6 text-taupe-accessible" />
          </div>
          <p className="font-title text-title-md text-espresso">{current.empty}</p>
          <p className="font-body text-body-sm text-taupe-accessible">New orders appear here automatically.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg items-start">
          {visible.map((o) => (
            <OrderCard
              key={o.order_id}
              order={o}
              now={now}
              isNew={newOrderIds?.has(o.order_id)}
              updatingStatus={updating?.orderId === o.order_id ? updating.status : null}
              onUpdateStatus={onUpdateStatus}
            />
          ))}
        </div>
      )}
    </section>
  );
}
