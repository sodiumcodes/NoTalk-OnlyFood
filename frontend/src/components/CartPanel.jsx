"use client";

import { useEffect } from "react";
import CartItem from "./CartItem";
import Icon from "./Icon";
import UnavailableItems from "./UnavailableItems";
import AllergyIndicator from "./AllergyIndicator";
import { formatPrice } from "../lib/format";

// Cart: persistent 320px sidebar on desktop, bottom sheet on mobile (design screens C and E)
export default function CartPanel({
  cart,
  itemCount,
  staleNotice,
  cartError = null,
  isOpen,
  onClose,
  onUpdateItem,
  onRemoveItem,
  onCheckout,
  disabled,
  completedOrder = null,
  allergens = [],
  onEditAllergies = null,
  allergyEditSecondsLeft = null,
}) {
  // After checkout the panel shows the placed order (read-only) with its cancel window
  const isOrderPlaced = Boolean(completedOrder);
  const isCancelled = completedOrder?.status === "cancelled";
  const lines = isOrderPlaced ? completedOrder.items || [] : cart.lines || [];
  const hasItems = lines.length > 0;
  const unavailable = isOrderPlaced ? [] : cart.unavailable_lines || [];
  const displayTotal = isOrderPlaced ? completedOrder.total : cart.total;
  const title = isCancelled ? "Cancelled Order" : isOrderPlaced ? "Placed Order" : "Your Cart";

  // Close the mobile sheet with Escape
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  return (
    <>
      {/* Mobile scrim */}
      <div
        onClick={onClose}
        aria-hidden="true"
        className={`fixed inset-0 z-40 bg-scrim/45 lg:hidden transition-opacity duration-surface-enter ${
          isOpen ? "opacity-100" : "opacity-0 pointer-events-none"
        }`}
      />

      <aside
        aria-label="Your cart"
        className={`fixed inset-x-0 bottom-0 z-50 max-h-[85dvh] rounded-t-2xl shadow-2xl bg-surface flex flex-col overflow-hidden transition-transform duration-surface-enter ease-surface-enter
          ${isOpen ? "translate-y-0" : "translate-y-full"}
          lg:static lg:z-auto lg:translate-y-0 lg:max-h-full lg:w-[320px] lg:rounded-xl lg:border lg:border-border-subtle lg:shadow-sm lg:self-start`}
      >
        {/* Drag handle (mobile) */}
        <div className="pt-md pb-xs flex justify-center lg:hidden">
          <div className="w-10 h-1 rounded-full bg-border-subtle" />
        </div>

        <header className="px-lg py-md lg:pt-lg lg:pb-md lg:mx-lg lg:px-0 border-b border-border-subtle flex items-center justify-between">
          <h2 className="font-headline text-headline-md lg:text-title-lg text-espresso">{title}</h2>
          <span className="hidden lg:inline-flex font-label text-label-sm px-md py-xs rounded-full bg-surface-warm text-espresso tabular-nums">
            {itemCount} {itemCount === 1 ? "item" : "items"}
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close cart"
            className="lg:hidden w-[44px] h-[44px] -mr-sm rounded-full hover:bg-surface-warm inline-flex items-center justify-center text-espresso cursor-pointer"
          >
            <Icon name="x" className="w-5 h-5" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto min-h-0">
          <div className="p-lg flex flex-col gap-lg">
            {!isOrderPlaced && staleNotice && (
              <div role="alert" className="rounded-lg border border-amber/40 bg-amber-tint p-md flex items-start gap-sm text-on-amber-tint">
                <Icon name="alert-triangle" className="w-4 h-4 shrink-0 mt-0.5" />
                <span className="font-body text-body-sm">{staleNotice}</span>
              </div>
            )}

            {!isOrderPlaced && cartError && (
              <div role="alert" className="rounded-lg border border-brick-red/30 bg-brick-red-tint p-md flex items-start gap-sm text-on-brick-red-tint">
                <Icon name="alert-circle" className="w-4 h-4 text-brick-red shrink-0 mt-0.5" />
                <span className="font-body text-body-sm">{cartError}</span>
              </div>
            )}

            <UnavailableItems items={unavailable} onRemove={onRemoveItem} disabled={disabled} />

            {isOrderPlaced && hasItems ? (
              <div className="flex flex-col gap-md">
                {lines.map((item, idx) => (
                  <div key={idx} className="flex items-start justify-between gap-sm">
                    <div className="min-w-0">
                      <p className="font-label text-label-lg text-espresso">
                        {item.quantity}x {item.item_name}
                      </p>
                      {item.special_request && (
                        <p className="font-body text-body-sm italic text-taupe-accessible">“{item.special_request}”</p>
                      )}
                    </div>
                    <span className="font-label text-label-lg text-espresso tabular-nums whitespace-nowrap">
                      {formatPrice(item.line_total)}
                    </span>
                  </div>
                ))}
              </div>
            ) : hasItems ? (
              <div className="flex flex-col">
                {lines.map((item) => (
                  <CartItem
                    key={item.item_id}
                    item={item}
                    onUpdate={onUpdateItem}
                    onRemove={onRemoveItem}
                    disabled={disabled}
                  />
                ))}
              </div>
            ) : unavailable.length > 0 ? null : (
              <div className="py-2xl flex flex-col items-center text-center gap-md">
                <div className="w-16 h-16 rounded-full bg-surface-warm border border-border-subtle flex items-center justify-center">
                  <Icon name="shopping-bag" className="w-8 h-8 text-taupe-accessible" strokeWidth={1.75} />
                </div>
                <p className="font-body text-body-md text-taupe-accessible">Your cart is currently empty.</p>
              </div>
            )}
          </div>
        </div>

        <footer className="p-lg lg:pt-md lg:mx-lg lg:px-0 border-t border-border-subtle bg-surface flex flex-col gap-md">
          {/* A placed order shows the allergies sent with it; otherwise the visit's current ones, editable */}
          {isOrderPlaced ? (
            <AllergyIndicator allergens={completedOrder.declared_allergens} compact />
          ) : (
            <AllergyIndicator
              allergens={allergens}
              onEdit={onEditAllergies}
              secondsLeft={allergyEditSecondsLeft}
              disabled={disabled}
              compact
            />
          )}
          <div className="flex items-center justify-between">
            <span className="font-body text-body-md text-taupe-accessible">Order Total</span>
            <span className="font-title text-title-lg text-espresso tabular-nums">{formatPrice(displayTotal || 0)}</span>
          </div>
          {isOrderPlaced ? (
            isCancelled ? (
              <div className="min-h-[44px] w-full rounded-md bg-brick-red-tint border border-brick-red/30 text-on-brick-red-tint font-label text-label-lg inline-flex items-center justify-center">
                Order Cancelled
              </div>
            ) : null
          ) : (
          <button
            type="button"
            onClick={onCheckout}
            disabled={disabled || !hasItems || unavailable.length > 0}
            className="min-h-[48px] lg:min-h-[44px] w-full rounded-md bg-primary text-on-primary hover:bg-terracotta-hover disabled:bg-border-subtle disabled:text-taupe-accessible disabled:shadow-none disabled:cursor-not-allowed font-label text-label-lg shadow-sm cursor-pointer transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta focus-visible:ring-offset-2"
          >
            Review &amp; Order
          </button>
          )}
        </footer>
      </aside>
    </>
  );
}
