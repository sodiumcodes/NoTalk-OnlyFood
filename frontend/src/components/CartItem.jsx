"use client";

import { useState, useEffect } from "react";
import Icon from "./Icon";
import { formatPrice } from "../lib/format";

// Cart line with special-request field, remove link and quantity stepper (backend totals only)
export default function CartItem({ item, onUpdate, onRemove, disabled }) {
  const [note, setNote] = useState(item.special_request || "");

  // Keep the field in step when the server copy changes (e.g. after a stale-cart refresh)
  useEffect(() => {
    setNote(item.special_request || "");
  }, [item.special_request]);

  const handleSaveNote = () => {
    if (note !== (item.special_request || "")) {
      onUpdate(item.item_id, item.quantity, note);
    }
  };

  const stepBtn =
    "w-8 h-8 lg:w-7 lg:h-7 rounded-full inline-flex items-center justify-center text-espresso hover:bg-surface disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-transparent cursor-pointer transition-colors duration-state-change";

  return (
    <div className="flex flex-col gap-sm py-md first:pt-0 last:pb-0 border-b border-border-subtle last:border-0">
      <div className="flex items-start justify-between gap-sm">
        <div className="min-w-0">
          <h3 className="font-title text-title-md lg:font-label lg:text-label-lg text-espresso">{item.name}</h3>
          <p className="font-body text-body-sm text-taupe-accessible tabular-nums">{formatPrice(item.unit_price)} each</p>
        </div>
        <span className="font-title text-title-md lg:font-label lg:text-label-lg text-espresso tabular-nums whitespace-nowrap">
          {formatPrice(item.line_total)}
        </span>
      </div>

      <input
        type="text"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        onBlur={handleSaveNote}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        placeholder="Special request (e.g. less spicy)…"
        aria-label={`Special request for ${item.name}`}
        maxLength={255}
        disabled={disabled}
        className="w-full min-h-[40px] lg:min-h-[36px] rounded-md border border-border-subtle bg-cream px-md py-xs font-body text-body-sm text-espresso placeholder:text-taupe focus:border-terracotta focus:ring-2 focus:ring-terracotta/25 focus:outline-none disabled:opacity-60"
      />

      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={() => onRemove(item.item_id)}
          disabled={disabled}
          className="min-h-[36px] px-sm -ml-sm font-label text-label-md lg:text-label-sm text-brick-red hover:underline disabled:opacity-50 cursor-pointer"
        >
          Remove
        </button>
        <div className="inline-flex items-center rounded-full border border-border-subtle bg-surface-warm p-1 lg:p-0.5">
          <button
            type="button"
            aria-label="Decrease quantity"
            onClick={() => onUpdate(item.item_id, item.quantity - 1, item.special_request)}
            disabled={disabled || item.quantity <= 1}
            className={stepBtn}
          >
            <Icon name="minus" className="w-4 h-4 lg:w-3.5 lg:h-3.5" />
          </button>
          <span className="w-8 text-center font-label text-label-md tabular-nums">{item.quantity}</span>
          <button
            type="button"
            aria-label="Increase quantity"
            onClick={() => onUpdate(item.item_id, item.quantity + 1, item.special_request)}
            disabled={disabled}
            className={stepBtn}
          >
            <Icon name="plus" className="w-4 h-4 lg:w-3.5 lg:h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
