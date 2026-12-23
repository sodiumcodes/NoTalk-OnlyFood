"use client";

import { useEffect, useMemo, useState } from "react";
import Dialog from "./Dialog";
import Icon from "./Icon";
import { Countdown } from "./AllergyIndicator";
import { saveAllergies } from "../lib/api";
import { ALLERGY_OPTIONS, allergenKey, findConflicts, toggleAllergen, withExtraOptions } from "../lib/allergens";

// First step of checkout: the dishes with their listed allergens, and what the customer avoids.
// It is the one place allergies are asked, so the chat does not repeat the question.
// mode="edit" reuses it to change the saved allergies from "Your allergies". For a placed order, onSave
// saves to the order instead of the visit, and secondsLeft shows how long that is still possible.
export default function AllergyCheck({ sessionId, lines, savedAllergens, isOpen, onClose, onContinue, mode = "checkout", onSave = null, secondsLeft = null }) {
  const editing = mode === "edit";
  const [chosen, setChosen] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  // Start from the saved answer each time it opens
  useEffect(() => {
    if (!isOpen) return;
    setChosen(savedAllergens);
    setError("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  // The standard list, plus anything else saved or listed on these dishes (such as sesame)
  const options = useMemo(
    () => withExtraOptions(ALLERGY_OPTIONS, [...savedAllergens, ...lines.flatMap((l) => (l.allergens || []).map(allergenKey))]),
    [savedAllergens, lines]
  );
  const avoided = chosen.filter((v) => v !== "none");
  const anyConflict = lines.some((l) => findConflicts(l.allergens, avoided).length > 0);

  const handleClose = () => {
    if (!saving) onClose();
  };

  const handleContinue = async () => {
    setSaving(true);
    setError("");
    try {
      onContinue(await (onSave ? onSave(avoided) : saveAllergies(sessionId, avoided)));
    } catch (err) {
      setError(err.message || "Could not save your allergies. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog isOpen={isOpen} onClose={handleClose} labelledBy="allergy-title" className="bg-surface lg:max-w-[720px]">
      <div className="p-xl lg:p-2xl flex flex-col gap-lg overflow-y-auto">
        <header className="flex items-start justify-between gap-md">
          <div>
            <h2 id="allergy-title" className="font-headline text-headline-md text-espresso">
              {editing ? "Your allergies" : "Any allergies?"}
            </h2>
            <p className="font-body text-body-sm text-taupe-accessible">
              {onSave
                ? "Select anything you need to avoid. We'll update your order so the kitchen sees it."
                : editing
                ? "Select anything you need to avoid. We'll flag dishes that contain it and pass it on to the kitchen with your order."
                : "Check what your dishes contain and select anything you need to avoid."}
            </p>
            {onSave && <Countdown seconds={secondsLeft} />}
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close allergy check"
            className="w-10 h-10 -mr-sm -mt-xs rounded-full hover:bg-surface-warm inline-flex items-center justify-center shrink-0 cursor-pointer"
          >
            <Icon name="x" className="w-5 h-5" />
          </button>
        </header>

        <div className={`grid grid-cols-1 gap-lg lg:gap-xl ${lines.length > 0 ? "sm:grid-cols-2" : ""}`}>
          {lines.length > 0 && (
          <section className="flex flex-col gap-sm" aria-label="Your dishes">
            <h3 className="font-label text-label-md text-taupe-accessible">Your dishes</h3>
            {lines.map((line) => {
              const conflicts = findConflicts(line.allergens, avoided);
              return (
                <div
                  key={line.item_id}
                  className={`rounded-lg border p-md flex flex-col gap-xs ${
                    conflicts.length ? "bg-brick-red-tint border-brick-red/30" : "bg-cream border-border-subtle"
                  }`}
                >
                  <span className="font-label text-label-lg text-espresso">
                    {line.quantity}x {line.name}
                  </span>
                  <span className="font-body text-body-sm text-taupe-accessible">
                    {line.allergens?.length ? `Contains: ${line.allergens.join(", ")}` : "Allergens not listed. Please ask our staff."}
                  </span>
                  {conflicts.length > 0 && (
                    <span className="font-label text-label-sm text-on-brick-red-tint inline-flex items-center gap-xs">
                      <Icon name="alert-triangle" className="w-3.5 h-3.5 shrink-0" />
                      You avoid {conflicts.join(", ")}
                    </span>
                  )}
                </div>
              );
            })}
          </section>
          )}

          <section className="flex flex-col gap-sm" aria-label="Allergens to avoid">
            <h3 className="font-label text-label-md text-taupe-accessible">Allergens to avoid</h3>
            <div className="flex flex-wrap gap-sm">
              {options.map((opt) => {
                const selected = chosen.includes(opt.value);
                return (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={selected}
                    disabled={saving}
                    onClick={() => setChosen((prev) => toggleAllergen(prev, opt.value))}
                    className={`min-h-10 px-md py-xs rounded-full border font-label text-label-md inline-flex items-center gap-xs cursor-pointer transition-colors duration-state-change disabled:opacity-60 ${
                      selected
                        ? "bg-amber-tint border-amber text-on-amber-tint"
                        : "bg-surface border-border-subtle text-espresso hover:bg-terracotta-tint hover:border-terracotta/40"
                    }`}
                  >
                    {selected && <Icon name="check" className="w-3.5 h-3.5" />}
                    <span>{opt.label}</span>
                  </button>
                );
              })}
            </div>
          </section>
        </div>

        {anyConflict && (
          <p role="alert" className="rounded-lg border border-brick-red/30 bg-brick-red-tint p-md font-body text-body-sm text-on-brick-red-tint">
            Some of your dishes list an allergen you avoid. You can go back and remove them, or check with our staff before ordering.
          </p>
        )}
        {error && (
          <p role="alert" className="rounded-lg border border-brick-red/30 bg-brick-red-tint p-md font-body text-body-sm text-on-brick-red-tint">
            {error}
          </p>
        )}

        <div className="grid grid-cols-2 gap-md">
          <button
            type="button"
            onClick={handleClose}
            disabled={saving}
            className="min-h-[48px] lg:min-h-[44px] rounded-md bg-surface border border-border-subtle text-espresso hover:bg-surface-warm disabled:opacity-50 font-label text-label-lg cursor-pointer transition-colors duration-state-change"
          >
            {editing ? "Cancel" : "Back to cart"}
          </button>
          <button
            type="button"
            onClick={handleContinue}
            disabled={saving}
            className="min-h-[48px] lg:min-h-[44px] rounded-md bg-primary text-on-primary hover:bg-terracotta-hover disabled:bg-terracotta/80 font-label text-label-lg shadow-sm inline-flex items-center justify-center gap-xs cursor-pointer transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta focus-visible:ring-offset-2"
          >
            {saving ? <Icon name="loader" className="w-4 h-4 animate-spin" /> : null}
            <span>{saving ? "Saving…" : editing ? "Save" : "Continue"}</span>
          </button>
        </div>
      </div>
    </Dialog>
  );
}
