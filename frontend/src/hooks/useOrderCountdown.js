"use client";

import { useState, useEffect } from "react";

function computeInitialSeconds(order, deadlineField) {
  if (!order || order.status !== "placed" || !order[deadlineField] || !order.server_time) {
    return 0;
  }
  const deadlineMs = new Date(order[deadlineField]).getTime();
  const serverNowMs = new Date(order.server_time).getTime();
  if (Number.isNaN(deadlineMs) || Number.isNaN(serverNowMs)) return 0;
  return Math.max(0, Math.floor((deadlineMs - serverNowMs) / 1000));
}

export function formatCountdown(totalSeconds) {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function formatAccessibleCountdown(totalSeconds) {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  const minPart = mins === 1 ? "1 minute" : `${mins} minutes`;
  const secPart = secs === 1 ? "1 second" : `${secs} seconds`;
  if (mins > 0) return `Cancel order, ${minPart} ${secPart} left`;
  return `Cancel order, ${secPart} left`;
}

// Seconds until one of the order's deadlines (0 once it passes or the order is no longer "placed").
// Counts from the server's clock, so a wrong device clock or a reload doesn't change the window.
export function useOrderDeadline(order, deadlineField) {
  const [secondsLeft, setSecondsLeft] = useState(() => computeInitialSeconds(order, deadlineField));

  useEffect(() => {
    const initial = computeInitialSeconds(order, deadlineField);
    setSecondsLeft(initial);
    if (initial <= 0) return undefined;

    const endsAt = Date.now() + initial * 1000;
    const interval = setInterval(() => {
      const left = Math.max(0, Math.ceil((endsAt - Date.now()) / 1000));
      setSecondsLeft(left);
      if (left <= 0) clearInterval(interval);
    }, 1000);

    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [order?.order_id, order?.status, order?.[deadlineField], order?.server_time, deadlineField]);

  return secondsLeft;
}

// Remaining cancellation window
export function useOrderCountdown(order) {
  const remainingSeconds = useOrderDeadline(order, "cancel_deadline");

  return {
    remainingSeconds,
    canCancel: order?.status === "placed" && remainingSeconds > 0,
    formattedTime: formatCountdown(remainingSeconds),
    accessibleLabel: formatAccessibleCountdown(remainingSeconds),
  };
}
