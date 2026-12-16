"use client";

import { useEffect } from "react";
import Icon from "./Icon";

// Same colours as StatusBadge
const TONES = {
  preparing: { box: "bg-amber-tint text-on-amber-tint border-amber/40", icon: "chef-hat", title: "Being prepared" },
  ready: { box: "bg-sage-tint text-on-sage-tint border-sage/40", icon: "check", title: "Ready" },
  completed: { box: "bg-surface-warm text-espresso border-border-subtle", icon: "receipt", title: "Completed" },
};
const AUTO_HIDE_MS = 8000;

function Toast({ toast, onDismiss }) {
  const tone = TONES[toast.status] || TONES.completed;

  // "Ready" stays until the customer dismisses it; the rest fade on their own.
  useEffect(() => {
    if (toast.status === "ready") return undefined;
    const timer = setTimeout(() => onDismiss(toast.id), AUTO_HIDE_MS);
    return () => clearTimeout(timer);
  }, [toast.id, toast.status, onDismiss]);

  return (
    <div className={`pointer-events-auto animate-rise-in w-full rounded-xl border shadow-lg p-md flex items-start gap-md ${tone.box}`}>
      <div className="w-9 h-9 rounded-full bg-surface/70 flex items-center justify-center shrink-0">
        <Icon name={tone.icon} className="w-5 h-5" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="font-label text-label-md">{tone.title}</p>
        <p className="font-body text-body-sm">{toast.text}</p>
      </div>
      <button
        type="button"
        onClick={() => onDismiss(toast.id)}
        aria-label="Dismiss notification"
        className="w-8 h-8 -mr-xs -mt-xs rounded-full inline-flex items-center justify-center hover:bg-surface/60 cursor-pointer shrink-0"
      >
        <Icon name="x" className="w-4 h-4" />
      </button>
    </div>
  );
}

// In-app order updates: top of the screen on phones, bottom-right on desktop.
export default function OrderStatusToasts({ toasts, onDismiss }) {
  return (
    <div
      aria-live="polite"
      className="fixed z-50 pointer-events-none inset-x-0 top-[76px] px-lg flex flex-col gap-sm lg:inset-x-auto lg:top-auto lg:bottom-xl lg:right-xl lg:w-[380px] lg:px-0 lg:flex-col-reverse"
    >
      {toasts.map((t) => (
        <Toast key={t.id} toast={t} onDismiss={onDismiss} />
      ))}
    </div>
  );
}
