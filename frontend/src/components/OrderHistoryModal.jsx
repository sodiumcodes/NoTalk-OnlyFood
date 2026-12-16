"use client";

import { useEffect, useState } from "react";
import Dialog from "./Dialog";
import Icon from "./Icon";
import StatusBadge from "./StatusBadge";
import CancelOrderButton from "./CancelOrderButton";
import AllergyIndicator from "./AllergyIndicator";
import { getCustomerOrder } from "../lib/api";
import { formatPrice, formatOrderWhen, orderTypeLabel, capitalize } from "../lib/format";

// Orders placed from this device: list, detail, loading, error and empty states (design screen I)
export default function OrderHistoryModal({ isOpen, onClose, orders = [], onCancelOrder, isCancelling = false }) {
  const [view, setView] = useState("list"); // list | loading | detail | error
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [lastRequested, setLastRequested] = useState(null);

  const loadOrder = async (summary) => {
    setLastRequested(summary);
    setView("loading");
    try {
      const fullOrder = await getCustomerOrder(summary.order_id, summary.access_token);
      // Keep the token and cafe name from the stored summary so the detail view can cancel
      setSelectedOrder({
        ...fullOrder,
        cafe_name: fullOrder.cafe_name || summary.cafe_name,
        access_token: summary.access_token,
      });
      setView("detail");
    } catch (err) {
      console.error("Failed to load order", err);
      setView("error");
    }
  };

  // When staff move the open order along, the detail view follows (and the cancel option goes away).
  const liveStatus = selectedOrder && orders.find((o) => o.order_id === selectedOrder.order_id)?.status;
  useEffect(() => {
    if (liveStatus && liveStatus !== "placed") {
      setSelectedOrder((prev) => (prev && prev.status !== liveStatus ? { ...prev, status: liveStatus } : prev));
    }
  }, [liveStatus]);

  const handleCancelFromModal = async (order) => {
    const updated = await onCancelOrder?.(order);
    if (updated) {
      setSelectedOrder((prev) => ({ ...prev, ...updated, access_token: order.access_token }));
    }
  };

  const backToList = () => {
    setSelectedOrder(null);
    setView("list");
  };

  const handleClose = () => {
    backToList();
    onClose();
  };

  const showBack = view !== "list";
  const title = view === "detail" && selectedOrder ? `Order #${selectedOrder.order_id}` : "My Orders";

  return (
    <Dialog isOpen={isOpen} onClose={handleClose} labelledBy="orders-title" className="bg-cream lg:max-w-[480px]">
      <header className="bg-surface px-lg py-md border-b border-border-subtle flex items-center justify-between gap-sm">
        <div className="flex items-center gap-sm min-w-0">
          {showBack && (
            <button
              type="button"
              onClick={backToList}
              className="min-h-[36px] px-sm -ml-sm rounded-md hover:bg-surface-warm text-espresso font-label text-label-md inline-flex items-center gap-xs cursor-pointer"
            >
              <Icon name="arrow-left" className="w-4 h-4" />
              <span>Back</span>
            </button>
          )}
          <h2 id="orders-title" className="font-headline text-headline-md text-espresso truncate">
            {title}
          </h2>
        </div>
        <button
          type="button"
          onClick={handleClose}
          aria-label="Close My Orders"
          className="w-[44px] h-[44px] -mr-sm rounded-full hover:bg-surface-warm inline-flex items-center justify-center cursor-pointer shrink-0"
        >
          <Icon name="x" className="w-5 h-5" />
        </button>
      </header>

      <div className="flex-1 overflow-y-auto min-h-0">
        {view === "list" && orders.length === 0 && (
          <div className="p-3xl flex flex-col items-center justify-center text-center gap-md">
            <div className="w-16 h-16 rounded-full bg-surface border border-border-subtle flex items-center justify-center">
              <Icon name="receipt" className="w-7 h-7 text-taupe-accessible" strokeWidth={1.75} />
            </div>
            <p className="font-body text-body-md text-taupe-accessible">No recent orders found on this device.</p>
          </div>
        )}

        {view === "list" && orders.length > 0 && (
          <div className="p-lg flex flex-col gap-md">
            {orders.map((ord) => (
              <button
                type="button"
                key={ord.order_id}
                onClick={() => loadOrder(ord)}
                className="text-left bg-surface rounded-xl border border-border-subtle p-lg shadow-sm hover:border-terracotta/40 hover:shadow-md cursor-pointer flex flex-col gap-sm transition-all duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta"
              >
                <div className="flex items-start justify-between gap-sm">
                  <div className="min-w-0 flex flex-col">
                    <h3 className="font-title text-title-md text-espresso">Order #{ord.order_id}</h3>
                    {ord.cafe_name && <span className="font-label text-label-sm text-primary truncate">{ord.cafe_name}</span>}
                  </div>
                  <span className="font-title text-title-md text-espresso tabular-nums">{formatPrice(ord.total)}</span>
                </div>
                <div className="flex items-center justify-between pt-sm border-t border-border-subtle gap-sm">
                  <span className="font-body text-body-sm text-taupe-accessible tabular-nums">
                    {ord.order_type === "dine_in" ? "Dine-In" : "Takeaway"} • {formatOrderWhen(ord.created_at)}
                  </span>
                  <span className="flex items-center gap-sm shrink-0">
                    {ord.status && <StatusBadge status={ord.status} />}
                    <span className="font-label text-label-sm text-primary">View details →</span>
                  </span>
                </div>
                {ord.declared_allergens?.length > 0 && (
                  <p className="font-body text-body-sm text-on-brick-red-tint inline-flex items-center gap-xs">
                    <Icon name="alert-triangle" className="w-3.5 h-3.5 text-brick-red shrink-0" />
                    Your allergies: {ord.declared_allergens.map(capitalize).join(", ")}
                  </p>
                )}
              </button>
            ))}
          </div>
        )}

        {view === "loading" && (
          <div className="p-3xl flex flex-col items-center justify-center text-center gap-md" role="status">
            <Icon name="loader" className="w-8 h-8 text-terracotta animate-spin" />
            <p className="font-body text-body-md text-taupe-accessible">Loading order details…</p>
          </div>
        )}

        {view === "error" && (
          <div className="p-lg flex flex-col gap-lg">
            <div role="alert" className="rounded-xl border border-brick-red/30 bg-brick-red-tint p-lg flex items-start gap-md text-on-brick-red-tint">
              <Icon name="alert-circle" className="w-5 h-5 text-brick-red shrink-0 mt-0.5" />
              <p className="font-body text-body-md">Unable to load order details right now. Please try again.</p>
            </div>
            <button
              type="button"
              onClick={() => lastRequested && loadOrder(lastRequested)}
              className="min-h-[44px] w-full rounded-md bg-terracotta text-on-primary hover:bg-terracotta-hover font-label text-label-lg cursor-pointer transition-colors duration-state-change"
            >
              Retry
            </button>
          </div>
        )}

        {view === "detail" && selectedOrder && (
          <div className="p-lg flex flex-col gap-lg">
            <div className="bg-surface rounded-xl border border-border-subtle p-lg shadow-sm flex items-start justify-between gap-sm">
              <div>
                <h3 className="font-headline text-title-lg text-espresso">Order #{selectedOrder.order_id}</h3>
                {selectedOrder.cafe_name && (
                  <p className="font-label text-label-sm text-primary">{selectedOrder.cafe_name}</p>
                )}
                <p className="font-body text-body-sm text-taupe-accessible">{orderTypeLabel(selectedOrder)}</p>
              </div>
              <StatusBadge status={selectedOrder.status} />
            </div>

            <AllergyIndicator allergens={selectedOrder.declared_allergens} />

            <div className="bg-surface rounded-xl border border-border-subtle p-lg shadow-sm flex flex-col gap-md">
              <h4 className="font-label text-label-md text-taupe-accessible">Items</h4>
              {(selectedOrder.items || []).map((item, idx) => (
                <div key={idx} className="flex justify-between items-start gap-sm pb-sm border-b border-border-subtle">
                  <div className="min-w-0">
                    <p className="font-title text-title-md text-espresso">
                      {item.quantity}x {item.item_name}
                    </p>
                    {item.special_request && (
                      <p className="font-body text-body-sm italic text-taupe-accessible">“{item.special_request}”</p>
                    )}
                  </div>
                  <span className="font-title text-title-md text-espresso tabular-nums whitespace-nowrap">{formatPrice(item.line_total)}</span>
                </div>
              ))}
              <div className="flex justify-between items-center pt-xs">
                <span className="font-title text-title-md text-espresso">Total</span>
                <span className="font-title text-title-lg text-espresso tabular-nums">{formatPrice(selectedOrder.total)}</span>
              </div>
            </div>

            {selectedOrder.status === "placed" && onCancelOrder && (
              <CancelOrderButton order={selectedOrder} onConfirmCancel={handleCancelFromModal} isCancelling={isCancelling} />
            )}
          </div>
        )}
      </div>
    </Dialog>
  );
}
