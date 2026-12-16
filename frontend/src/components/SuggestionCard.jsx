"use client";

import { useState } from "react";
import Icon from "./Icon";
import DietBadge from "./DietBadge";
import { formatPrice } from "../lib/format";

// Dish suggestion card (design screen D). Adds straight to the cart without another LLM round trip.
export default function SuggestionCard({ item, onAdd, disabled }) {
  const [state, setState] = useState("idle"); // idle | adding | added | error
  const [imageFailed, setImageFailed] = useState(false);

  const handleAdd = async () => {
    setState("adding");
    try {
      await onAdd(item.item_id);
      setState("added");
    } catch (e) {
      console.error("Failed to add suggestion to cart:", e);
      setState("error");
    }
  };

  const unavailable = item.is_available === false;
  const showImage = item.image_url && !imageFailed;

  return (
    <article
      className={`group bg-surface rounded-xl border shadow-sm overflow-hidden flex flex-col h-full transition-all duration-state-change ease-state-change ${
        unavailable
          ? "border-border-subtle opacity-75"
          : state === "added"
          ? "border-sage/40"
          : "border-border-subtle hover:border-terracotta/40 hover:shadow-lg hover:-translate-y-0.5"
      }`}
    >
      {showImage ? (
        <div className="relative aspect-[16/10] w-full overflow-hidden">
          <img
            src={item.image_url}
            alt={item.name}
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={() => setImageFailed(true)}
            className={`w-full h-full object-cover ${unavailable ? "grayscale" : ""}`}
          />
          {unavailable && (
            <span className="absolute top-sm left-sm px-md py-xs rounded-full bg-espresso/85 text-on-primary font-label text-label-sm">
              Sold out
            </span>
          )}
        </div>
      ) : (
        <div className="aspect-[16/10] w-full bg-gradient-to-br from-cream to-surface-warm border-b border-border-subtle flex flex-col items-center justify-center gap-xs">
          <div className="w-12 h-12 rounded-full bg-surface border border-border-subtle flex items-center justify-center">
            <Icon name="utensils" className="w-5 h-5 text-taupe-accessible" />
          </div>
          <span className="font-label text-label-sm text-taupe-accessible">
            {unavailable ? "Sold out" : "Freshly prepared"}
          </span>
        </div>
      )}

      <div className="p-lg flex flex-col gap-sm flex-1">
        <div className="flex items-start justify-between gap-sm">
          <h3 className="font-title text-title-md text-espresso truncate" title={item.name}>
            {item.name}
          </h3>
          <DietBadge type={item.diet_label || item.veg_type} />
        </div>
        {item.description && (
          <p className="font-body text-body-sm text-taupe-accessible line-clamp-2 flex-1">{item.description}</p>
        )}
        <span className={`font-title text-title-md tabular-nums ${unavailable ? "text-taupe-accessible" : "text-espresso"}`}>
          {formatPrice(item.price)}
        </span>

        {unavailable ? (
          <button
            type="button"
            disabled
            className="min-h-[44px] w-full rounded-md bg-border-subtle text-taupe-accessible font-label text-label-lg inline-flex items-center justify-center cursor-not-allowed"
          >
            Unavailable
          </button>
        ) : state === "adding" ? (
          <button
            type="button"
            disabled
            className="min-h-[44px] w-full rounded-md bg-sage/80 text-on-secondary font-label text-label-lg inline-flex items-center justify-center gap-xs cursor-not-allowed"
          >
            <Icon name="loader" className="w-4 h-4 animate-spin" />
            <span>Adding…</span>
          </button>
        ) : state === "added" ? (
          <button
            type="button"
            onClick={handleAdd}
            disabled={disabled}
            title="Add another"
            className="min-h-[44px] w-full rounded-md bg-sage-tint text-on-sage-tint border border-sage/40 font-label text-label-lg inline-flex items-center justify-center gap-xs cursor-pointer disabled:cursor-not-allowed transition-colors duration-state-change"
          >
            <Icon name="check" className="w-4 h-4 text-sage" />
            <span>Added to cart</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={handleAdd}
            disabled={disabled}
            className="min-h-[44px] w-full rounded-md bg-secondary text-on-secondary hover:bg-secondary-hover active:scale-[0.97] disabled:opacity-50 disabled:cursor-not-allowed font-label text-label-lg inline-flex items-center justify-center gap-xs cursor-pointer transition-all duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage focus-visible:ring-offset-2"
          >
            <Icon name="plus" className="w-4 h-4" />
            <span>Add to cart</span>
          </button>
        )}
        {state === "error" && (
          <p role="alert" className="font-body text-body-sm text-brick-red">
            Couldn&apos;t add this right now. Please try again.
          </p>
        )}
      </div>
    </article>
  );
}
