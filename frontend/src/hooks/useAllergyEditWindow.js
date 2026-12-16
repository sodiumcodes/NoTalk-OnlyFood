"use client";

import { useEffect, useState } from "react";

export const ALLERGY_EDIT_WINDOW_SECONDS = 30;
const storageKey = (sessionId) => `cafe_allergy_edit_start_${sessionId}`;

function readStart(sessionId) {
  try {
    const saved = Number(window.localStorage.getItem(storageKey(sessionId)));
    if (Number.isFinite(saved) && saved > 0) return saved;
    const now = Date.now();
    window.localStorage.setItem(storageKey(sessionId), String(now));
    return now;
  } catch {
    return Date.now(); // private browsing: the window still works, it just restarts on reload
  }
}

const secondsLeftFrom = (start) =>
  Math.max(0, Math.ceil((start + ALLERGY_EDIT_WINDOW_SECONDS * 1000 - Date.now()) / 1000));

/**
 * Seconds left (30 → 0) for the "Add allergies" / "Edit" shortcut in this visit.
 * The window starts when the visit's session first appears on this device and survives a reload,
 * so it can't be restarted by refreshing. The allergy check at checkout is not affected.
 */
export function useAllergyEditWindow(sessionId) {
  const [secondsLeft, setSecondsLeft] = useState(0);

  useEffect(() => {
    if (!sessionId) {
      setSecondsLeft(0);
      return undefined;
    }
    const start = readStart(sessionId);
    setSecondsLeft(secondsLeftFrom(start));
    const timer = setInterval(() => {
      const left = secondsLeftFrom(start);
      setSecondsLeft(left);
      if (left <= 0) clearInterval(timer);
    }, 1000);
    return () => clearInterval(timer);
  }, [sessionId]);

  return secondsLeft;
}
