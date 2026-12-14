"use client";

import Icon from "./Icon";

// Cart lines that sold out or left the menu; ordering stays blocked until they are removed
export default function UnavailableItems({ items, onRemove, disabled }) {
  if (!items || items.length === 0) return null;

  return (
    <div role="alert" className="rounded-lg border border-amber/40 bg-amber-tint p-md flex flex-col gap-sm text-on-amber-tint">
      <div className="flex items-start gap-sm">
        <Icon name="alert-triangle" className="w-4 h-4 shrink-0 mt-0.5" />
        <p className="font-body text-body-sm">No longer available. Remove to continue with your order.</p>
      </div>
      {items.map((item) => (
        <div key={item.item_id} className="flex items-center justify-between gap-sm pl-xl">
          <span className="font-label text-label-md truncate">{item.name}</span>
          <button
            type="button"
            onClick={() => onRemove(item.item_id)}
            disabled={disabled}
            className="min-h-[36px] px-sm font-label text-label-md text-brick-red hover:underline disabled:opacity-50 shrink-0 cursor-pointer"
          >
            Remove
          </button>
        </div>
      ))}
    </div>
  );
}
