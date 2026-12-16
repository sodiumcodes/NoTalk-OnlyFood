"use client";

import Icon from "./Icon";

function formatClock(date) {
  if (!date) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// Sticky top bar of the staff portal (design screen K): cafe, signed-in user, refresh and logout.
export default function StaffHeader({ cafeName, username, lastUpdated, loading, onRefresh, onLogout }) {
  return (
    <header className="bg-surface rounded-xl border border-border-subtle px-lg sm:px-xl py-md shadow-sm flex flex-wrap items-center justify-between gap-md">
      <div className="flex items-center gap-md min-w-0">
        <div className="w-10 h-10 rounded-xl bg-terracotta-tint flex items-center justify-center shrink-0">
          <Icon name="chef-hat" className="w-5 h-5 text-terracotta" />
        </div>
        <div className="min-w-0">
          <h1 className="font-headline text-headline-md text-espresso truncate">
            Staff Portal <span className="text-taupe-accessible">—</span> {cafeName}
          </h1>
          <p className="font-body text-body-sm text-taupe-accessible truncate">
            {username ? <>Signed in as <span className="font-mono text-espresso">{username}</span></> : "Live kitchen queue & menu"}
          </p>
        </div>
      </div>

      <div className="flex items-center gap-sm ml-auto">
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Refresh orders and menu"
          className="min-h-[44px] px-md rounded-md bg-surface-warm border border-border-subtle text-taupe-accessible hover:text-espresso font-label text-label-sm inline-flex items-center gap-xs cursor-pointer disabled:cursor-wait transition-colors duration-state-change"
        >
          <Icon name="refresh-cw" className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          <span className="tabular-nums">
            {loading ? "Updating…" : lastUpdated ? `Last updated ${formatClock(lastUpdated)}` : "Refresh"}
          </span>
        </button>
        <button
          type="button"
          onClick={onLogout}
          className="min-h-[44px] px-lg py-sm rounded-md bg-surface border border-border-subtle text-espresso hover:bg-surface-warm font-label text-label-lg inline-flex items-center gap-xs cursor-pointer transition-colors duration-state-change"
        >
          <Icon name="log-out" className="w-4 h-4" />
          <span>Logout</span>
        </button>
      </div>
    </header>
  );
}
