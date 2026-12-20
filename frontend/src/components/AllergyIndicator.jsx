"use client";

import Icon from "./Icon";
import { capitalize } from "../lib/format";

const listText = (allergens) => allergens.map(capitalize).join(", ");

// Small countdown shown next to Add/Edit on a placed order while changes are still accepted
export function Countdown({ seconds }) {
  if (!(seconds > 0)) return null;
  return (
    <span
      className="inline-flex items-center gap-[2px] font-mono text-[11px] leading-none tabular-nums text-taupe-accessible"
      aria-label={`${seconds} seconds left to change allergies`}
    >
      <Icon name="clock" className="w-3 h-3" />
      0:{String(seconds).padStart(2, "0")}
    </span>
  );
}

// "Your allergies: Milk, Peanuts · Edit". With none declared, only a quiet "Add allergies" link
// (omitted when onEdit is missing, e.g. on a placed order).
export default function AllergyIndicator({ allergens = [], onEdit, disabled = false, compact = false, className = "", secondsLeft = null }) {
  const list = (allergens || []).filter((a) => a && a !== "none");

  if (list.length === 0) {
    if (!onEdit) return null;
    return (
      <div className={`self-start flex items-center gap-sm ${className}`}>
        <button
          type="button"
          onClick={onEdit}
          disabled={disabled}
          className="inline-flex items-center gap-xs font-label text-label-sm text-taupe-accessible hover:text-espresso underline-offset-2 hover:underline cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
        >
          <Icon name="plus" className="w-3.5 h-3.5" />
          Add allergies
        </button>
        <Countdown seconds={secondsLeft} />
      </div>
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
      <span className="ml-auto shrink-0 flex items-center gap-sm">
        <Countdown seconds={secondsLeft} />
        <span className="font-label text-label-sm underline underline-offset-2">Edit</span>
      </span>
    </button>
  );
}
