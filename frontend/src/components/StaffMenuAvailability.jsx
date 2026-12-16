"use client";

import { useMemo, useState } from "react";
import Icon from "./Icon";
import DietBadge from "./DietBadge";
import { formatPrice, capitalize } from "../lib/format";

const FILTERS = [
  { key: "all", label: "All", match: () => true },
  { key: "available", label: "Available", match: (it) => it.is_available },
  { key: "unavailable", label: "Unavailable", match: (it) => !it.is_available },
];

const UNCATEGORISED = "Other";

function AvailabilitySwitch({ item, pending, onToggle }) {
  const on = item.is_available;
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={`${item.name}: ${on ? "Available" : "Unavailable"}`}
      disabled={pending}
      onClick={() => onToggle(item)}
      className="inline-flex items-center gap-sm cursor-pointer shrink-0 rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-terracotta/30 disabled:cursor-wait"
    >
      <span className={`font-label text-label-sm w-[76px] text-right ${on ? "text-sage" : "text-taupe-accessible"}`}>
        {on ? "Available" : "Unavailable"}
      </span>
      <span
        className={`w-12 h-7 rounded-full p-1 flex items-center transition-colors duration-state-change ${
          on ? "bg-sage justify-end" : "bg-border-subtle justify-start"
        } ${pending ? "opacity-60" : ""}`}
      >
        <span className="w-5 h-5 rounded-full bg-surface shadow-sm flex items-center justify-center">
          {pending && <Icon name="loader" className="w-3 h-3 text-taupe-accessible animate-spin" />}
        </span>
      </span>
    </button>
  );
}

// Menu tab of the staff portal: search, availability filter and per-item switches grouped by category.
export default function StaffMenuAvailability({ menu, pendingIds, onToggle }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");

  const q = query.trim().toLowerCase();
  const searched = useMemo(
    () =>
      q
        ? menu.filter((it) => it.name.toLowerCase().includes(q) || (it.category || "").toLowerCase().includes(q))
        : menu,
    [menu, q]
  );

  const current = FILTERS.find((f) => f.key === filter) || FILTERS[0];

  // Groups follow the search box and filter; "n of m available" counts the whole category.
  const groups = useMemo(() => {
    const totals = new Map();
    menu.forEach((it) => {
      const cat = it.category || UNCATEGORISED;
      const t = totals.get(cat) || { total: 0, available: 0 };
      t.total += 1;
      if (it.is_available) t.available += 1;
      totals.set(cat, t);
    });
    const byCat = new Map();
    searched.filter(current.match).forEach((it) => {
      const cat = it.category || UNCATEGORISED;
      if (!byCat.has(cat)) byCat.set(cat, []);
      byCat.get(cat).push(it);
    });
    return [...byCat.entries()]
      .sort(([a], [b]) => (a === UNCATEGORISED) - (b === UNCATEGORISED) || a.localeCompare(b))
      .map(([category, items]) => ({
        category,
        items: [...items].sort((a, b) => a.name.localeCompare(b.name)),
        ...totals.get(category),
      }));
  }, [menu, searched, current]);

  // When the search finds items but the chip hides them all, say which chip is in the way.
  const filterWord = filter === "all" ? "" : `${filter} `;
  let emptyMessage = "No items to show";
  if (menu.length === 0) emptyMessage = "No menu items yet";
  else if (q && searched.length === 0) emptyMessage = `No items match “${query.trim()}”`;
  else if (q) emptyMessage = `No ${filterWord}items match “${query.trim()}”`;
  else if (filter === "unavailable") emptyMessage = "Everything is available";
  else if (filter === "available") emptyMessage = "Nothing is available right now";

  return (
    <section className="flex flex-col gap-lg" aria-label="Menu availability">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-md">
        <div className="relative w-full md:max-w-md">
          <Icon name="search" className="w-4 h-4 text-taupe-accessible absolute left-md top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search menu items or categories…"
            aria-label="Search menu items"
            className="min-h-[44px] w-full rounded-md border border-border-subtle bg-surface pl-2xl pr-lg font-body text-body-md text-espresso placeholder:text-taupe focus:border-terracotta focus:ring-2 focus:ring-terracotta/25 focus:outline-none"
          />
        </div>
        <div className="flex flex-wrap items-center gap-sm" role="group" aria-label="Filter by availability">
          {FILTERS.map((f) => {
            const count = searched.filter(f.match).length;
            const active = f.key === filter;
            return (
              <button
                key={f.key}
                type="button"
                aria-pressed={active}
                onClick={() => setFilter(f.key)}
                className={`min-h-[36px] px-md py-xs rounded-full font-label text-label-sm inline-flex items-center gap-xs cursor-pointer transition-colors duration-state-change ${
                  active ? "bg-primary text-on-primary" : "bg-surface border border-border-subtle text-espresso hover:bg-surface-warm"
                }`}
              >
                {f.label}
                <span
                  className={`min-w-[20px] px-[6px] rounded-full tabular-nums text-center ${
                    active ? "bg-on-primary/20" : "bg-surface-warm text-taupe-accessible"
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {groups.length === 0 ? (
        <div className="bg-surface rounded-xl border border-dashed border-border-subtle p-2xl flex flex-col items-center gap-sm text-center">
          <div className="w-12 h-12 rounded-full bg-surface-warm flex items-center justify-center">
            <Icon name="search" className="w-6 h-6 text-taupe-accessible" />
          </div>
          <p className="font-title text-title-md text-espresso">{emptyMessage}</p>
          <div className="flex flex-wrap items-center justify-center gap-lg">
            {filter !== "all" && menu.length > 0 && (
              <button
                type="button"
                onClick={() => setFilter("all")}
                className="font-label text-label-md text-primary underline cursor-pointer"
              >
                Show all
              </button>
            )}
            {q && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="font-label text-label-md text-primary underline cursor-pointer"
              >
                Clear search
              </button>
            )}
          </div>
        </div>
      ) : (
        groups.map((g) => (
          <div key={g.category} className="flex flex-col gap-sm">
            <div className="flex items-baseline justify-between gap-md">
              <h2 className="font-title text-title-lg text-espresso">{g.category}</h2>
              <span className="font-body text-body-sm text-taupe-accessible tabular-nums">
                {g.available} of {g.total} available
              </span>
            </div>
            <ul className="grid grid-cols-1 lg:grid-cols-2 gap-sm">
              {g.items.map((it) => (
                <li
                  key={it.id}
                  className={`bg-surface rounded-xl border border-border-subtle shadow-sm p-lg flex items-center justify-between gap-md transition-opacity duration-state-change ${
                    it.is_available ? "" : "opacity-60"
                  }`}
                >
                  <div className="min-w-0 flex flex-col gap-xs">
                    <h3 className="font-title text-title-md text-espresso break-words">{it.name}</h3>
                    <div className="flex flex-wrap items-center gap-sm">
                      <span className="font-body text-body-sm text-taupe-accessible tabular-nums">{formatPrice(it.price)}</span>
                      <DietBadge type={it.diet_label} />
                    </div>
                    {it.allergens?.length > 0 ? (
                      <div className="flex flex-wrap gap-xs" aria-label={`${it.name} allergens`}>
                        {it.allergens.map((a) => (
                          <span key={a} className="px-sm py-[1px] rounded-full bg-surface-warm text-taupe-accessible font-label text-label-sm">
                            {capitalize(a)}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <p className="font-body text-body-sm italic text-taupe-accessible">No allergens listed</p>
                    )}
                  </div>
                  <AvailabilitySwitch item={it} pending={pendingIds?.has(it.id)} onToggle={onToggle} />
                </li>
              ))}
            </ul>
          </div>
        ))
      )}
    </section>
  );
}
