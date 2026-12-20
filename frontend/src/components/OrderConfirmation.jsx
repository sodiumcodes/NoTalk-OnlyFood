"use client";

import Icon from "./Icon";
import CancelOrderButton from "./CancelOrderButton";
import StatusBadge from "./StatusBadge";
import AllergyIndicator from "./AllergyIndicator";
import { formatPrice, orderTypeLabel } from "../lib/format";

// Order placed screen with payment note and receipt-style summary (design screen G)
export default function OrderConfirmation({ order, notice = null, onReset, onCancelOrder, isCancelling = false, onEditAllergies = null, allergySecondsLeft = 0 }) {
  const items = order.items || [];
  const isCancelled = order.status === "cancelled";
  const hasAllergies = order.declared_allergens?.length > 0;

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="max-w-[440px] mx-auto px-lg py-xl lg:py-2xl flex flex-col gap-lg">
        <div className="flex flex-col items-center text-center gap-sm pt-sm animate-rise-in">
          {isCancelled ? (
            <div className="w-16 h-16 rounded-full bg-brick-red-tint border-2 border-brick-red flex items-center justify-center shadow-sm">
              <Icon name="x" className="w-8 h-8 text-brick-red" strokeWidth={2.5} />
            </div>
          ) : (
            <div className="w-16 h-16 rounded-full bg-sage-tint border-2 border-sage flex items-center justify-center shadow-sm">
              <Icon name="check" className="w-8 h-8 text-sage" strokeWidth={2.5} />
            </div>
          )}
          <h2 className="font-headline text-headline-lg text-espresso">{isCancelled ? "Order Cancelled" : "Order Confirmed!"}</h2>
          <p className="font-label text-label-lg text-taupe-accessible tabular-nums">
            Order #{order.order_id} • {orderTypeLabel(order).replace("Dine-In • ", "")}
          </p>
          {!isCancelled && order.status && order.status !== "placed" && (
            <div className="flex items-center gap-sm">
              <span className="font-body text-body-sm text-taupe-accessible">Status:</span>
              <StatusBadge status={order.status} />
            </div>
          )}
        </div>

        {notice && (
          <div
            role="status"
            className={`rounded-xl border p-lg font-body text-body-sm ${
              isCancelled ? "border-border-subtle bg-surface-warm text-espresso" : "border-amber/40 bg-amber-tint text-on-amber-tint"
            }`}
          >
            {notice}
          </div>
        )}

        {/* Allergies can be changed for a few seconds after ordering; after that they are read-only */}
        {!isCancelled && (
          <div className="flex flex-col items-center gap-xs">
            {!hasAllergies && <p className="font-body text-body-sm text-taupe-accessible">No allergies added.</p>}
            <AllergyIndicator
              allergens={order.declared_allergens}
              onEdit={onEditAllergies}
              secondsLeft={allergySecondsLeft}
              className={hasAllergies ? "w-full" : "!self-center"}
            />
            {hasAllergies && (
              <p className="font-body text-body-sm text-taupe-accessible text-center">
                The kitchen can see these allergies on your order.
              </p>
            )}
          </div>
        )}

        {!isCancelled && (
        <div className="rounded-xl border border-amber/40 bg-amber-tint p-lg flex items-start gap-md text-on-amber-tint">
          <Icon name="wallet" className="w-5 h-5 shrink-0 mt-0.5" />
          <p className="font-body text-body-sm">
            <strong className="font-label font-semibold">Payment Note:</strong> Our staff will share the final bill and payment QR
            with you at your table or counter.
          </p>
        </div>
        )}

        <section className="bg-surface rounded-xl border border-border-subtle shadow-sm overflow-hidden">
          <div className="p-lg border-b-2 border-dashed border-border-subtle flex items-center justify-between">
            <span className="font-label text-label-md text-taupe-accessible">Order Summary</span>
            <span className="font-mono text-mono-md text-espresso">#{order.order_id}</span>
          </div>
          <div className="p-lg flex flex-col gap-md">
            {items.map((i, idx) => (
              <div key={idx} className="flex items-start justify-between gap-sm">
                <div className="min-w-0">
                  <p className="font-title text-title-md text-espresso">
                    {i.quantity}x {i.item_name}
                  </p>
                  {i.special_request && (
                    <p className="font-body text-body-sm italic text-taupe-accessible">“{i.special_request}”</p>
                  )}
                </div>
                <span className="font-title text-title-md text-espresso tabular-nums whitespace-nowrap">{formatPrice(i.line_total)}</span>
              </div>
            ))}
            <div className="border-t-2 border-dashed border-border-subtle pt-md flex items-center justify-between">
              <span className="font-title text-title-lg text-espresso">Total</span>
              <span className="font-title text-title-lg text-espresso tabular-nums">{formatPrice(order.total)}</span>
            </div>
          </div>
        </section>

        {!isCancelled && onCancelOrder && (
          <CancelOrderButton order={order} onConfirmCancel={onCancelOrder} isCancelling={isCancelling} />
        )}

        <button
          type="button"
          onClick={onReset}
          className="min-h-[48px] w-full rounded-md bg-espresso text-on-primary hover:opacity-90 font-label text-label-lg shadow-sm cursor-pointer transition-opacity duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-espresso focus-visible:ring-offset-2"
        >
          Start New Order
        </button>
      </div>
    </div>
  );
}
