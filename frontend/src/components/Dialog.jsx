"use client";

import { useEffect } from "react";

// Bottom sheet on mobile, centered modal on desktop (design screens F and I)
export default function Dialog({ isOpen, onClose, labelledBy, className = "", children }) {
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-[60] flex items-end lg:items-center justify-center lg:p-xl">
      <div className="absolute inset-0 bg-scrim/45 animate-[fade-in_240ms_ease-out]" onClick={onClose} aria-hidden="true" />
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={`relative w-full max-h-[85dvh] rounded-t-2xl lg:rounded-xl shadow-2xl lg:border lg:border-border-subtle flex flex-col overflow-hidden animate-[sheet-in_240ms_cubic-bezier(0.2,0,0,1)] ${className}`}
      >
        {children}
      </section>
    </div>
  );
}
