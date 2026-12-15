"use client";

import { useEffect, useState } from "react";
import BotAvatar from "./BotAvatar";
import Icon from "./Icon";
import SuggestionCard from "./SuggestionCard";
import { TypingIndicator } from "./ChatMessage";

// Quick questions that fit what each cafe serves. "What's popular?" works everywhere.
const DEFAULT_STARTERS = ["Show vegetarian dishes", "Something spicy", "Recommend a drink", "What's popular?"];
const STARTERS_BY_CAFE = {
  // Global comfort food: pizza, pasta, burgers, desserts and coffee
  CAFE001: ["What's popular?", "Suggest a pizza or pasta", "Something cheesy", "Recommend a drink"],
  // South Indian tiffin and filter coffee, all vegetarian
  CAFE002: ["What's popular?", "Suggest a dosa", "Something light for breakfast", "Recommend a coffee"],
  // North Indian tandoor, curries and biryani, veg and non-veg
  CAFE003: ["What's popular?", "Show vegetarian dishes", "Something spicy", "Suggest a biryani"],
  // Asian wok, noodles, momos and coolers
  CAFE004: ["What's popular?", "Something spicy", "Suggest some noodles", "Recommend a drink"],
  // Bakery, brunch, cakes and coffee
  CAFE005: ["What's popular?", "Show me your best desserts", "Something for breakfast", "Recommend a coffee"],
};
const startersFor = (cafeId) => STARTERS_BY_CAFE[(cafeId || "").toUpperCase()] || DEFAULT_STARTERS;

const SLOW_START_MS = 5000;
const EXPECTED_WAKE_MS = 60000;

const CUISINE_TINTS = [
  "bg-terracotta-tint text-on-terracotta-tint",
  "bg-sage-tint text-on-sage-tint",
  "bg-amber-tint text-on-amber-tint",
  "bg-surface-warm text-espresso",
];

function BotBubble({ children }) {
  return (
    <div className="flex items-end gap-sm max-w-[92%] lg:max-w-[85%]">
      <BotAvatar />
      <div className="bg-surface lg:bg-cream rounded-xl rounded-bl-sm border border-border-subtle px-lg py-md shadow-sm lg:shadow-none min-w-0">
        <p className="font-body text-body-md text-espresso break-words">{children}</p>
      </div>
    </div>
  );
}

function CafePicker({ cafes, onSelect }) {
  if (cafes.length === 0) return <BotBubble>No cafes are available right now. Please check with the staff.</BotBubble>;
  return (
    <div className="pl-xl lg:pl-2xl flex flex-col gap-sm" role="group" aria-label="Select which cafe you are in">
      {cafes.map((cafe, i) => (
        <button
          key={cafe.id}
          type="button"
          onClick={() => onSelect(cafe)}
          className="text-left bg-surface rounded-xl border border-border-subtle px-lg py-md shadow-sm hover:border-terracotta/50 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta transition-colors duration-state-change flex items-center justify-between gap-md cursor-pointer"
        >
          <span className="flex flex-col gap-xs min-w-0">
            <span className="flex items-center gap-sm flex-wrap">
              <span className="font-title text-title-md text-espresso">{cafe.name}</span>
              {cafe.cuisine && (
                <span className={`font-label text-label-sm px-sm py-xs rounded-full ${CUISINE_TINTS[i % CUISINE_TINTS.length]}`}>
                  {cafe.cuisine}
                </span>
              )}
            </span>
            {cafe.tagline && <span className="font-body text-body-sm text-taupe-accessible">{cafe.tagline}</span>}
          </span>
          <Icon name="chevron-up" className="w-5 h-5 text-taupe-accessible shrink-0 rotate-90" />
        </button>
      ))}
    </div>
  );
}

// Same shape as a dish card, so the page does not jump when the specials arrive
function SpecialsSkeleton() {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-md lg:gap-lg w-full pl-xl lg:pl-2xl" role="status" aria-label="Loading today's specials">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="bg-surface rounded-xl border border-border-subtle overflow-hidden animate-pulse">
          <div className="aspect-[16/10] bg-surface-warm" />
          <div className="p-lg flex flex-col gap-md">
            <div className="h-5 w-2/3 rounded bg-surface-warm" />
            <div className="h-10 w-full rounded bg-surface-warm" />
            <div className="h-5 w-1/4 rounded bg-surface-warm" />
            <div className="h-11 w-full rounded-md bg-surface-warm" />
          </div>
        </div>
      ))}
    </div>
  );
}

// A server that was asleep needs up to a minute, so the wait is explained and shown moving instead of looking stuck
function CafesLoading() {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Date.now() - started), 1000);
    return () => clearInterval(timer);
  }, []);
  const slow = elapsed >= SLOW_START_MS;
  const seconds = Math.floor(elapsed / 1000);
  // Fills over the usual minute, then creeps so it never looks finished before it is
  const progress = Math.min(95, (elapsed / EXPECTED_WAKE_MS) * 85 + (elapsed > EXPECTED_WAKE_MS ? 5 : 0));
  return (
    <div className="flex flex-col gap-md" role="status" aria-live="polite">
      {slow ? (
        <div className="flex items-end gap-sm max-w-[92%] lg:max-w-[85%]">
          <BotAvatar />
          <div className="bg-surface lg:bg-cream rounded-xl rounded-bl-sm border border-border-subtle px-lg py-md shadow-sm lg:shadow-none min-w-0 flex flex-col gap-sm">
            <p className="font-body text-body-md text-espresso break-words">
              Sorry for any inconvenience. Our services are waking up and will be ready in just a minute.
            </p>
            <div className="flex items-center gap-sm">
              <div className="flex-1 h-1.5 rounded-full bg-surface-warm overflow-hidden">
                <div
                  className="h-full rounded-full bg-terracotta transition-[width] duration-1000 ease-linear"
                  style={{ width: `${progress}%` }}
                />
              </div>
              <span className="font-mono text-label-sm text-taupe-accessible tabular-nums">{seconds}s</span>
            </div>
          </div>
        </div>
      ) : (
        <TypingIndicator />
      )}
    </div>
  );
}

// How every visit starts: welcome, which cafe, today's specials, then a few things to ask.
// After switching cafe from the header, it starts straight at "Welcome to <cafe>".
// specials: null while loading, [] when there are none to show.
export default function ChatOpening({ cafes, cafesLoading, cafe, switched, onSelectCafe, sessionId, specials, onAdd, onAsk, disabled }) {
  const skipPicker = switched && cafe;
  return (
    <section className="flex flex-col gap-md" aria-label="Welcome">
      {!skipPicker && (
        <>
          <BotBubble>Hi, welcome! I&apos;m your cafe assistant. I can help you find something tasty and get your order ready.</BotBubble>
          {cafesLoading ? <CafesLoading /> : <BotBubble>Select which cafe you are in:</BotBubble>}
        </>
      )}

      {!cafesLoading && !cafe && <CafePicker cafes={cafes} onSelect={onSelectCafe} />}

      {cafe && (
        <>
          {!skipPicker && (
            <div className="self-end max-w-[82%] lg:max-w-[75%] bg-primary text-on-primary rounded-xl rounded-br-sm px-lg py-md shadow-sm">
              <p className="font-body text-body-md break-words">{cafe.name}</p>
            </div>
          )}
          <BotBubble>
            Welcome to {cafe.name}!{specials?.length === 0 ? "" : " Here are today's specials:"}
          </BotBubble>
          {specials === null && <SpecialsSkeleton />}
          {specials?.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-md lg:gap-lg w-full pl-xl lg:pl-2xl">
              {specials.map((item) => (
                <SuggestionCard key={`${sessionId}-${item.item_id}`} item={item} onAdd={onAdd} disabled={disabled} />
              ))}
            </div>
          )}
          <BotBubble>What are you in the mood for? Pick one of these, or just type it.</BotBubble>
          <div className="pl-xl lg:pl-2xl flex flex-wrap gap-sm">
            {startersFor(cafe.id).map((text) => (
              <button
                key={text}
                type="button"
                onClick={() => onAsk(text)}
                disabled={disabled}
                className="min-h-10 px-md py-xs rounded-full bg-surface border border-border-subtle text-espresso hover:bg-terracotta-tint hover:border-terracotta/40 disabled:opacity-50 disabled:cursor-not-allowed font-label text-label-md cursor-pointer transition-colors duration-state-change"
              >
                {text}
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
