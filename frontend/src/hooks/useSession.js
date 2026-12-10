"use client";

import { useState, useEffect, useCallback } from "react";
import { createSession, getSessionStatus } from "../lib/api";

const STORAGE_KEY = "cafe_session_id";

// Custom hook managing anonymous customer session lifecycle scoped per cafe
export function useSession(cafeId) {
  const [sessionId, setSessionId] = useState(null);
  const [isClosed, setIsClosed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // Diet and allergy answers the backend has saved for this session (null until known)
  const [savedPreferences, setSavedPreferences] = useState(null);

  const storageKey = cafeId ? `cafe_session_id_${cafeId}` : null;

  // Initialize or restore session for the active cafe
  const initSession = useCallback(async () => {
    if (!cafeId || !storageKey) {
      setSessionId(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    setSavedPreferences(null);
    let storedId = null;

    // Wrap localStorage access in try/catch to handle private browsing restrictions
    try {
      storedId = window.localStorage.getItem(storageKey);
    } catch (e) {
      console.warn("Storage access failed, using memory state", e);
    }

    if (storedId) {
      try {
        const status = await getSessionStatus(storedId);
        // Discard if inactive or belonging to a different cafe
        if (status.status !== "active" || (status.cafe_id && status.cafe_id !== cafeId)) {
          try {
            window.localStorage.removeItem(storageKey);
          } catch (e) {}
        } else {
          setSessionId(storedId);
          setSavedPreferences(status.preferences || null);
          setIsClosed(false);
          setLoading(false);
          return;
        }
      } catch (err) {
        if (err.status === 404 || err.status === 409 || err.status === 410) {
          try {
            window.localStorage.removeItem(storageKey);
          } catch (e) {}
        } else {
          setError(err.message || "Failed to verify session");
          setLoading(false);
          return;
        }
      }
    }

    // Create a new session bound to the selected cafe
    try {
      const res = await createSession(cafeId);
      setSessionId(res.session_id);
      setIsClosed(false);
      try {
        window.localStorage.setItem(storageKey, res.session_id);
      } catch (e) {
        console.warn("Failed to persist session_id", e);
      }
    } catch (err) {
      setError(err.message || "Could not establish ordering session");
    } finally {
      setLoading(false);
    }
  }, [cafeId, storageKey]);

  useEffect(() => {
    initSession();
  }, [initSession]);

  return { sessionId, isClosed, setIsClosed, loading, error, savedPreferences, refreshSession: initSession };
}
