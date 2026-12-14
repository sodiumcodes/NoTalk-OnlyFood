"use client";

import { useState } from "react";
import Dialog from "./Dialog";
import Icon from "./Icon";
import { useOrderCountdown } from "../hooks/useOrderCountdown";

// Cancel button with a live countdown of the cancel window, plus a confirm step (design screen H)
export default function CancelOrderButton({ order, onConfirmCancel, isCancelling = false }) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const { remainingSeconds, canCancel, formattedTime, accessibleLabel } = useOrderCountdown(order);

  if (!canCancel || remainingSeconds <= 0) {
    return null;
  }

  const handleConfirm = async () => {
    await onConfirmCancel(order);
    setConfirmOpen(false);
  };

  const closeConfirm = () => {
    if (!isCancelling) setConfirmOpen(false);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setConfirmOpen(true)}
        disabled={isCancelling}
        aria-label={accessibleLabel}
        className="min-h-[48px] w-full rounded-md border border-brick-red/40 bg-surface text-brick-red hover:bg-brick-red-tint disabled:opacity-60 disabled:cursor-not-allowed font-label text-label-lg inline-flex items-center justify-center gap-sm cursor-pointer transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brick-red focus-visible:ring-offset-2"
      >
        <span>Cancel order</span>
        <span className="font-mono text-mono-md tabular-nums opacity-90">{formattedTime}</span>
      </button>

      <Dialog isOpen={confirmOpen} onClose={closeConfirm} labelledBy="cancel-title" className="bg-surface lg:max-w-[400px]">
        <div className="p-xl lg:p-2xl flex flex-col gap-lg text-center">
          <div className="mx-auto w-14 h-14 rounded-full bg-brick-red-tint flex items-center justify-center">
            <Icon name="alert-triangle" className="w-6 h-6 text-brick-red" />
          </div>
          <div className="flex flex-col gap-xs">
            <h2 id="cancel-title" className="font-headline text-headline-md text-espresso">Cancel this order?</h2>
            <p className="font-body text-body-md text-taupe-accessible tabular-nums">
              You have {formattedTime} left to cancel Order #{order.order_id}.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-md">
            <button
              type="button"
              onClick={closeConfirm}
              disabled={isCancelling}
              className="min-h-[48px] lg:min-h-[44px] rounded-md bg-surface border border-border-subtle text-espresso hover:bg-surface-warm disabled:opacity-50 font-label text-label-lg cursor-pointer transition-colors duration-state-change"
            >
              Keep order
            </button>
            <button
              type="button"
              onClick={handleConfirm}
              disabled={isCancelling}
              className="min-h-[48px] lg:min-h-[44px] rounded-md bg-brick-red text-on-primary hover:bg-brick-red-hover disabled:opacity-60 disabled:cursor-not-allowed font-label text-label-lg inline-flex items-center justify-center gap-xs cursor-pointer transition-colors duration-state-change"
            >
              {isCancelling ? (
                <>
                  <Icon name="loader" className="w-4 h-4 animate-spin" />
                  <span>Cancelling…</span>
                </>
              ) : (
                <span>Yes, cancel</span>
              )}
            </button>
          </div>
        </div>
      </Dialog>
    </>
  );
}
