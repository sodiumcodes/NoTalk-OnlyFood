"use client";

import BotAvatar from "./BotAvatar";
import Icon from "./Icon";
import SuggestionCard from "./SuggestionCard";
import QuickReplies from "./QuickReplies";
import { formatTime } from "../lib/format";

const NOTE_STYLES = {
  amber: { box: "bg-amber-tint border-amber/30 text-on-amber-tint", icon: "alert-triangle" },
  danger: { box: "bg-brick-red-tint border-brick-red/30 text-on-brick-red-tint", icon: "alert-circle" },
};

// One chat turn: user bubble, assistant bubble (with notes), suggestion cards and quick replies
export default function ChatMessage({ message, onAddSuggestion, onSelectOption, disabled, isLatest, savedAllergens }) {
  if (message.role === "system") {
    return (
      <div className="bg-surface-warm border border-border-subtle rounded-lg px-lg py-md text-center animate-rise-in">
        <p className="font-body text-body-sm text-taupe-accessible">{message.content}</p>
      </div>
    );
  }

  if (message.role === "user") {
    const time = formatTime(message.created_at);
    return (
      <div className="flex flex-col items-end gap-xs animate-rise-in">
        <div className="max-w-[82%] lg:max-w-[75%] bg-primary text-on-primary rounded-xl rounded-br-sm px-lg py-md shadow-sm">
          <p className="font-body text-body-md whitespace-pre-wrap break-words">{message.content}</p>
        </div>
        {time && <span className="font-label text-label-sm text-taupe-accessible tabular-nums">{time}</span>}
      </div>
    );
  }

  const notes = message.notes || [];
  const suggestions = message.suggestions || [];

  return (
    <div className="flex flex-col items-start gap-md animate-rise-in">
      <div className="flex items-end gap-sm max-w-[92%] lg:max-w-[85%]">
        <BotAvatar />
        <div className="bg-surface lg:bg-cream rounded-xl rounded-bl-sm border border-border-subtle px-lg py-md shadow-sm lg:shadow-none flex flex-col gap-sm min-w-0">
          <p className="font-body text-body-md text-espresso whitespace-pre-wrap break-words">{message.content}</p>
          {notes.map((note, i) => {
            const s = NOTE_STYLES[note.tone] || NOTE_STYLES.amber;
            return (
              <div key={i} className={`rounded-md border px-md py-sm flex items-start gap-sm ${s.box}`}>
                <Icon name={s.icon} className="w-4 h-4 shrink-0 mt-0.5" />
                <span className="font-body text-body-sm">{note.text}</span>
              </div>
            );
          })}
        </div>
      </div>

      {suggestions.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-md lg:gap-lg w-full pl-xl lg:pl-2xl">
          {suggestions.map((item) => (
            <SuggestionCard key={item.item_id} item={item} onAdd={onAddSuggestion} disabled={disabled} />
          ))}
        </div>
      )}

      {message.options?.options?.length > 0 && (
        <QuickReplies group={message.options} onSelect={onSelectOption} disabled={disabled || !isLatest} savedAllergens={savedAllergens} />
      )}
    </div>
  );
}

// Bouncing dots while the assistant is replying
export function TypingIndicator() {
  return (
    <div className="flex items-end gap-sm animate-rise-in">
      <BotAvatar />
      <div
        className="bg-surface lg:bg-cream rounded-xl rounded-bl-sm border border-border-subtle px-lg py-md shadow-sm lg:shadow-none flex items-center gap-1.5"
        role="status"
        aria-label="Assistant is typing"
      >
        <span className="w-2 h-2 rounded-full bg-taupe animate-bounce" />
        <span className="w-2 h-2 rounded-full bg-taupe animate-bounce [animation-delay:0.15s]" />
        <span className="w-2 h-2 rounded-full bg-taupe animate-bounce [animation-delay:0.3s]" />
      </div>
    </div>
  );
}
