"use client";

// Needs Review list (temporary styling; restyled in a later step). Availability lives in StaffMenuAvailability.
export default function StaffMenuSection({ reviewItems, busyItemId, onApproveReview }) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold text-gray-900">Needs Review ({reviewItems.length})</h2>
      {reviewItems.length === 0 && <p className="text-xs text-gray-500">Nothing needs review.</p>}
      {reviewItems.map((it) => (
        <div key={it.id} className="p-3 border border-gray-200 rounded-lg bg-white flex items-center justify-between text-xs gap-2">
          <span><b>{it.name}</b> — {it.diet_label} ({it.diet_reason})</span>
          <button
            type="button"
            disabled={busyItemId === it.id}
            onClick={() => onApproveReview(it)}
            className="px-2.5 py-1 bg-emerald-50 text-emerald-700 border border-emerald-200 rounded disabled:opacity-50"
          >
            {busyItemId === it.id ? "Saving..." : "Approve"}
          </button>
        </div>
      ))}
    </section>
  );
}
