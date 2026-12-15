"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { createSession, getSessionStatus } from "../lib/api";

// Saved id of the cafe's session if it can still be used, with its saved preferences
async function restoreSession(storageKey, cafeId) {
  let storedId = null;
  // Private browsing can block localStorage
  try {
    storedId = window.localStorage.getItem(storageKey);
  } catch (e) {
    console.warn("Storage access failed, using memory state", e);
  }
  if (!storedId) return null;

  try {
    const status = await getSessionStatus(storedId);
    if (status.status === "active" && (!status.cafe_id || status.cafe_id === cafeId)) {
      return { id: storedId, preferences: status.preferences || null };
    }
  } catch (err) {
    if (![404, 409, 410].includes(err.status)) throw err;
  }
  try {
    window.localStorage.removeItem(storageKey);
  } catch (e) {}
  return null;
}

// Anonymous customer session, one per cafe. While a cafe's session is loading, sessionId is null,
// so nothing can be sent to the session of the cafe the customer just left.
export function useSession(cafeId) {
  const [session, setSession] = useState(null); // { id, cafeId, preferences }
  const [isClosed, setIsClosed] = useState(false);
  const [error, setError] = useState(null);
  const latestRun = useRef(0);

  const initSession = useCallback(async () => {
    const run = ++latestRun.current;
    setSession(null);
    setError(null);
    setIsClosed(false);
    if (!cafeId) return;

    const storageKey = `cafe_session_id_${cafeId}`;
    try {
      let next = await restoreSession(storageKey, cafeId);
      // The customer switched again while this was loading
      if (run !== latestRun.current) return;
      if (!next) {
        const created = await createSession(cafeId);
        next = { id: created.session_id, preferences: null };
        try {
          window.localStorage.setItem(storageKey, next.id);
        } catch (e) {
          console.warn("Failed to persist session_id", e);
        }
      }
      if (run === latestRun.current) setSession({ ...next, cafeId });
    } catch (err) {
      if (run === latestRun.current) setError(err.message || "Could not establish ordering session");
    }
  }, [cafeId]);

  useEffect(() => {
    initSession();
  }, [initSession]);

  const current = session?.cafeId === cafeId ? session : null;
  return {
    sessionId: current?.id ?? null,
    savedPreferences: current?.preferences ?? null,
    isClosed,
    setIsClosed,
    error,
    refreshSession: initSession,
  };
}
