"use client";

import { useState } from "react";
import Icon from "./Icon";
import DietBadge from "./DietBadge";
import { formatPrice, capitalize } from "../lib/format";
import { ALLERGY_OPTIONS, allergenKey } from "../lib/allergens";

const DIET_OPTIONS = [
  { value: "veg", label: "Veg" },
  { value: "non_veg", label: "Non-Veg" },
  { value: "egg", label: "Egg" },
  { value: "unclear", label: "Unclear" },
];

// Labels DietBadge can draw; anything else shows as "Unclear".
const KNOWN_DIETS = ["veg", "vegan", "non_veg", "non-veg", "egg"];

const SUGGESTED_ALLERGENS = ALLERGY_OPTIONS.filter((o) => o.value !== "none");

const isInferred = (item, field) => (item.inferred_fields || []).includes(field);

const normaliseAllergen = (a) => String(a).trim().toLowerCase().replace(/\s+/g, " ");

function sameAllergens(a, b) {
  const x = new Set((a || []).map(allergenKey));
  const y = new Set((b || []).map(allergenKey));
  return x.size === y.size && [...x].every((v) => y.has(v));
}

// Inferred allergens first (they matter most to customers), then more inferred fields, then by name.
export function sortReviewItems(items) {
  return [...items].sort(
    (a, b) =>
      Number(isInferred(b, "allergens")) - Number(isInferred(a, "allergens")) ||
      (b.inferred_fields || []).length - (a.inferred_fields || []).length ||
      a.name.localeCompare(b.name)
  );
}

function InferredPill() {
  return (
    <span className="px-sm py-[1px] rounded-full bg-amber-tint text-on-amber-tint font-label text-label-sm" title="Filled in by the AI from the description">
      Inferred
    </span>
  );
}

function FieldLabel({ children, inferred }) {
  return (
    <div className="flex items-center gap-sm">
      <span className="font-label text-label-md text-taupe-accessible">{children}</span>
      {inferred && <InferredPill />}
    </div>
  );
}

function AllergenChips({ allergens }) {
  if (!allergens || allergens.length === 0) {
    return (
      <p className="font-body text-body-sm text-taupe">
        None listed <span className="text-taupe-accessible">· the bot tells customers to check with staff</span>
      </p>
    );
  }
  return (
    <div className="flex flex-wrap gap-xs">
      {allergens.map((a) => (
        <span key={a} className="px-sm py-[2px] rounded-full bg-brick-red-tint text-on-brick-red-tint font-label text-label-sm">
          {capitalize(a)}
        </span>
      ))}
    </div>
  );
}

const inputClass =
  "min-h-[44px] w-full rounded-md border border-border-subtle bg-surface px-md font-body text-body-md text-espresso " +
  "placeholder:text-taupe focus:border-terracotta focus:ring-2 focus:ring-terracotta/25 focus:outline-none";

function ReviewEditor({ item, busy, onSave, onCancel }) {
  const [allergens, setAllergens] = useState(() => [...(item.allergens || [])]);
  const [newAllergen, setNewAllergen] = useState("");
  const [dietLabel, setDietLabel] = useState(item.diet_label || "unclear");
  const [dietReason, setDietReason] = useState(item.diet_reason || "");
  const [category, setCategory] = useState(item.category || "");

  const addAllergen = (value) => {
    const v = normaliseAllergen(value);
    if (!v) return;
    if (!allergens.some((a) => allergenKey(a) === allergenKey(v))) setAllergens((prev) => [...prev, v]);
    setNewAllergen("");
  };

  const suggestions = SUGGESTED_ALLERGENS.filter((o) => !allergens.some((a) => allergenKey(a) === allergenKey(o.value)));

  // Only changed fields are sent, so untouched inferred fields stay marked as inferred.
  const buildPayload = () => {
    const payload = { needs_review: false };
    if (!sameAllergens(allergens, item.allergens)) payload.allergens = allergens;
    if (dietLabel !== (item.diet_label || "unclear")) payload.diet_label = dietLabel;
    // An emptied text field is sent as null, which clears it.
    if (dietReason.trim() !== (item.diet_reason || "")) payload.diet_reason = dietReason.trim() || null;
    if (category.trim() !== (item.category || "")) payload.category = category.trim() || null;
    return payload;
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    const payload = buildPayloadWithPending();
    if (newAllergen.trim()) addAllergen(newAllergen); // show the typed allergen as a chip too
    onSave(payload);
  };

  // Include an allergen still sitting in the input when Save is pressed.
  const buildPayloadWithPending = () => {
    const pending = normaliseAllergen(newAllergen);
    if (!pending || allergens.some((a) => allergenKey(a) === allergenKey(pending))) return buildPayload();
    const list = [...allergens, pending];
    const payload = buildPayload();
    if (!sameAllergens(list, item.allergens)) payload.allergens = list;
    else delete payload.allergens;
    return payload;
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-lg border-t border-border-subtle pt-lg">
      <div className="flex flex-col gap-sm">
        <FieldLabel inferred={isInferred(item, "allergens")}>Allergens</FieldLabel>
        <div className="flex flex-wrap gap-xs">
          {allergens.length === 0 && <span className="font-body text-body-sm text-taupe">None listed</span>}
          {allergens.map((a) => (
            <span key={a} className="inline-flex items-center gap-xs pl-sm pr-xs py-[2px] rounded-full bg-brick-red-tint text-on-brick-red-tint font-label text-label-sm">
              {capitalize(a)}
              <button
                type="button"
                onClick={() => setAllergens((prev) => prev.filter((x) => x !== a))}
                aria-label={`Remove ${a}`}
                className="w-5 h-5 rounded-full inline-flex items-center justify-center hover:bg-brick-red/15 cursor-pointer"
              >
                <Icon name="x" className="w-3 h-3" />
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-sm">
          <input
            type="text"
            value={newAllergen}
            onChange={(e) => setNewAllergen(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addAllergen(newAllergen);
              }
            }}
            list={`allergen-suggestions-${item.id}`}
            placeholder="Add an allergen, e.g. sesame"
            aria-label="Add an allergen"
            className={inputClass}
          />
          <datalist id={`allergen-suggestions-${item.id}`}>
            {suggestions.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </datalist>
          <button
            type="button"
            onClick={() => addAllergen(newAllergen)}
            disabled={!newAllergen.trim()}
            className="min-h-[44px] px-md rounded-md bg-surface-warm border border-border-subtle text-espresso font-label text-label-md inline-flex items-center gap-xs cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <Icon name="plus" className="w-4 h-4" /> Add
          </button>
        </div>
        {suggestions.length > 0 && (
          <div className="flex flex-wrap items-center gap-xs">
            <span className="font-body text-body-sm text-taupe-accessible">Quick add:</span>
            {suggestions.map((o) => (
              <button
                key={o.value}
                type="button"
                onClick={() => addAllergen(o.value)}
                className="px-sm py-[2px] rounded-full border border-dashed border-border-subtle text-taupe-accessible hover:text-espresso hover:bg-surface-warm font-label text-label-sm cursor-pointer"
              >
                + {o.label}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-lg">
        <label className="flex flex-col gap-xs">
          <FieldLabel inferred={isInferred(item, "diet_label")}>Diet</FieldLabel>
          <select value={dietLabel} onChange={(e) => setDietLabel(e.target.value)} className={`${inputClass} bg-cream`}>
            {DIET_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-xs">
          <FieldLabel inferred={isInferred(item, "category")}>Category</FieldLabel>
          <input type="text" value={category} onChange={(e) => setCategory(e.target.value)} className={inputClass} />
        </label>
      </div>

      <label className="flex flex-col gap-xs">
        <FieldLabel inferred={isInferred(item, "diet_reason")}>Diet reason</FieldLabel>
        <input
          type="text"
          value={dietReason}
          onChange={(e) => setDietReason(e.target.value)}
          placeholder="Why this diet label is right"
          className={inputClass}
        />
      </label>

      <div className="flex flex-wrap justify-end gap-sm">
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="min-h-[44px] px-lg rounded-md bg-surface border border-border-subtle text-espresso hover:bg-surface-warm font-label text-label-lg cursor-pointer disabled:opacity-50"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={busy}
          className="min-h-[44px] px-lg rounded-md bg-secondary text-on-secondary hover:bg-sage-hover font-label text-label-lg inline-flex items-center gap-xs cursor-pointer disabled:opacity-60 disabled:cursor-wait"
        >
          {busy && <Icon name="loader" className="w-4 h-4 animate-spin" />}
          Save &amp; mark reviewed
        </button>
      </div>
    </form>
  );
}

function ReviewCard({ item, busy, onReview }) {
  const [editing, setEditing] = useState(false);

  return (
    <article className="bg-surface rounded-xl border border-border-subtle shadow-sm p-lg flex flex-col gap-md">
      <div className="flex flex-wrap items-start justify-between gap-md">
        <div className="min-w-0">
          <h3 className="font-title text-title-md text-espresso break-words">{item.name}</h3>
          <p className="font-body text-body-sm text-taupe-accessible flex flex-wrap items-center gap-xs">
            <span>{item.category || "No category"}</span>
            {isInferred(item, "category") && <InferredPill />}
            <span aria-hidden="true">·</span>
            <span className="tabular-nums">{formatPrice(item.price)}</span>
          </p>
        </div>
        {!editing && (
          <div className="flex items-center gap-sm shrink-0">
            <button
              type="button"
              onClick={() => setEditing(true)}
              disabled={busy}
              className="min-h-[44px] px-lg rounded-md bg-surface border border-border-subtle text-espresso hover:bg-surface-warm font-label text-label-lg cursor-pointer disabled:opacity-50"
            >
              Edit
            </button>
            <button
              type="button"
              onClick={() => onReview(item, { needs_review: false })}
              disabled={busy}
              className="min-h-[44px] px-lg rounded-md bg-secondary text-on-secondary hover:bg-sage-hover font-label text-label-lg inline-flex items-center gap-xs cursor-pointer disabled:opacity-60 disabled:cursor-wait"
            >
              {busy ? <Icon name="loader" className="w-4 h-4 animate-spin" /> : <Icon name="check" className="w-4 h-4" />}
              Looks right
            </button>
          </div>
        )}
      </div>

      {item.description && (
        <p className="font-body text-body-sm text-espresso bg-surface-warm rounded-md px-md py-sm">{item.description}</p>
      )}

      {editing ? (
        <ReviewEditor
          item={item}
          busy={busy}
          onCancel={() => setEditing(false)}
          onSave={(payload) => onReview(item, payload)}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
          <div className="flex flex-col gap-xs">
            <FieldLabel inferred={isInferred(item, "allergens")}>Allergens</FieldLabel>
            <AllergenChips allergens={item.allergens} />
          </div>
          <div className="flex flex-col gap-xs">
            <FieldLabel inferred={isInferred(item, "diet_label") || isInferred(item, "diet_reason")}>Diet</FieldLabel>
            <div className="flex items-center gap-sm">
              {KNOWN_DIETS.includes(String(item.diet_label || "").toLowerCase()) ? (
                <DietBadge type={item.diet_label} />
              ) : (
                <span className="px-sm py-xs rounded-full bg-surface-warm text-taupe-accessible font-label text-label-sm">UNCLEAR</span>
              )}
            </div>
            {item.diet_reason && <p className="font-body text-body-sm text-taupe-accessible">{item.diet_reason}</p>}
          </div>
        </div>
      )}
    </article>
  );
}

// Needs Review tab: dishes whose allergens, diet or category were inferred by the AI and await a staff check.
export default function StaffReviewQueue({ items, busyItemId, onReview }) {
  if (items.length === 0) {
    return (
      <div className="bg-surface rounded-xl border border-border-subtle p-2xl flex flex-col items-center gap-sm text-center">
        <div className="w-12 h-12 rounded-full bg-sage-tint flex items-center justify-center">
          <Icon name="check" className="w-6 h-6 text-sage" />
        </div>
        <p className="font-title text-title-md text-espresso">All menu data has been reviewed.</p>
      </div>
    );
  }

  return (
    <section className="flex flex-col gap-lg" aria-label="Needs review">
      <p className="font-body text-body-md text-taupe-accessible">
        These dishes have details the AI filled in from their descriptions. Please check them, allergens first,
        since customers rely on them. Fields marked <InferredPill /> haven&apos;t been confirmed by staff yet.
      </p>
      <div className="flex flex-col gap-md">
        {sortReviewItems(items).map((it) => (
          <ReviewCard key={it.id} item={it} busy={busyItemId === it.id} onReview={onReview} />
        ))}
      </div>
    </section>
  );
}
