"use client";

import { useState } from "react";
import Icon from "./Icon";
import { capitalize } from "../lib/format";

const PROMPTS = {
  dietary: "Dietary preference:",
  allergens: "Any allergens to avoid?",
};

// Saved allergies missing from the standard list still need a chip, or confirming would drop them
function withSavedOptions(options, saved) {
  const known = options.map((o) => o.value);
  const extra = saved.filter((v) => !known.includes(v)).map((v) => ({ label: capitalize(v), value: v }));
  return [...options.filter((o) => o.value !== "none"), ...extra, ...options.filter((o) => o.value === "none")];
}

// Quick-reply chips for a structured question from the bot (single- or multi-select).
// Allergies the customer already gave start selected, so the confirmed answer is the complete list.
export default function QuickReplies({ group, onSelect, disabled, savedAllergens = [] }) {
  const saved = group.key === "allergens" ? savedAllergens : [];
  const [chosen, setChosen] = useState(saved);
  const [submitted, setSubmitted] = useState(false);
  const options = group.key === "allergens" ? withSavedOptions(group.options, [...new Set([...saved, ...chosen])]) : group.options;
  const isMulti = group.type === "multi_select";
  const locked = disabled || submitted;

  const submit = (values) => {
    const labels = options.filter((o) => values.includes(o.value)).map((o) => o.label);
    setSubmitted(true);
    let text = labels.join(", ");
    if (group.key === "allergens") {
      text = values.includes("none") ? "No allergies" : `Allergies: ${labels.join(", ")}`;
    }
    onSelect(text, { [group.key]: isMulti ? values : values[0] });
  };

  const toggle = (value) => {
    if (locked) return;
    if (!isMulti) {
      setChosen([value]);
      submit([value]);
      return;
    }
    setChosen((prev) => {
      if (value === "none") return prev.includes("none") ? [] : ["none"];
      const withoutNone = prev.filter((v) => v !== "none");
      return withoutNone.includes(value) ? withoutNone.filter((v) => v !== value) : [...withoutNone, value];
    });
  };

  return (
    <div className="pl-xl lg:pl-2xl flex flex-col gap-sm w-full">
      <span className="font-label text-label-sm text-taupe-accessible">{PROMPTS[group.key] || "Choose an option:"}</span>
      <div className="flex flex-wrap gap-sm">
        {options.map((opt) => {
          const selected = chosen.includes(opt.value);
          const selectedStyle = isMulti
            ? "bg-amber-tint border border-amber text-on-amber-tint"
            : "bg-primary border border-primary text-on-primary";
          return (
            <button
              key={opt.value}
              type="button"
              aria-pressed={selected}
              disabled={locked && !selected}
              onClick={() => toggle(opt.value)}
              className={`min-h-10 px-md py-xs rounded-full font-label text-label-md inline-flex items-center gap-xs transition-colors duration-state-change ${
                selected ? selectedStyle : "bg-surface border border-border-subtle text-espresso hover:bg-terracotta-tint hover:border-terracotta/40"
              } ${locked ? "cursor-default" : "cursor-pointer"} disabled:opacity-50`}
            >
              {isMulti && selected && <Icon name="check" className="w-3.5 h-3.5" />}
              <span>{opt.label}</span>
            </button>
          );
        })}
      </div>
      {isMulti && !submitted && (
        <div>
          <button
            type="button"
            onClick={() => submit(chosen)}
            disabled={locked || chosen.length === 0}
            className="min-h-10 px-lg py-xs rounded-md bg-espresso text-on-primary hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed font-label text-label-md cursor-pointer transition-opacity duration-state-change"
          >
            Confirm
          </button>
        </div>
      )}
    </div>
  );
}
