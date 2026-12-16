"use client";

import Icon from "./Icon";
import { capitalize } from "../lib/format";

const listText = (allergens) => allergens.map(capitalize).join(", ");

// "Your allergies: Milk, Peanuts · Edit". With none declared, only a quiet "Add allergies" link
// (omitted when onEdit is missing, e.g. on a placed order).
export default function AllergyIndicator({ allergens = [], onEdit, disabled = false, compact = false, className = "" }) {
  const list = (allergens || []).filter((a) => a && a !== "none");

  if (list.length === 0) {
    if (!onEdit) return null;
    return (
      <button
        type="button"
        onClick={onEdit}
        disabled={disabled}
        className={`self-start inline-flex items-center gap-xs font-label text-label-sm text-taupe-accessible hover:text-espresso underline-offset-2 hover:underline cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed ${className}`}
      >
        <Icon name="plus" className="w-3.5 h-3.5" />
        Add allergies
      </button>
    );
  }

  const body = (
    <>
      <Icon name="alert-triangle" className="w-4 h-4 shrink-0 text-brick-red" />
      <span className="min-w-0 font-body text-body-sm">
        <span className="font-label">Your allergies:</span> {listText(list)}
      </span>
    </>
  );

  if (!onEdit) {
    return (
      <div
        className={`rounded-md border border-brick-red/30 bg-brick-red-tint text-on-brick-red-tint px-md ${compact ? "py-xs" : "py-sm"} flex items-center gap-sm ${className}`}
      >
        {body}
      </div>
    );
  }

  return (
    <button
      type="button"
      onClick={onEdit}
      disabled={disabled}
      aria-label={`Your allergies: ${listText(list)}. Edit allergies`}
      className={`w-full text-left rounded-md border border-brick-red/30 bg-brick-red-tint text-on-brick-red-tint px-md ${compact ? "py-xs" : "py-sm"} flex items-center gap-sm cursor-pointer hover:border-brick-red/60 transition-colors duration-state-change disabled:opacity-60 disabled:cursor-not-allowed ${className}`}
    >
      {body}
      <span className="ml-auto shrink-0 font-label text-label-sm underline underline-offset-2">Edit</span>
    </button>
  );
}
