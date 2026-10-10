"use client";

import { useId, useRef } from "react";

export default function StudyTabs<T extends string>({ items, value, onChange, label }: {
  items: { value: T; label: string; count?: number; panelId?: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  const id = useId();
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  return (
    <nav className="study-tabs" aria-label={label}>
      <div role="tablist" className="flex gap-5 sm:gap-7" aria-label={label}>
        {items.map((item, index) => (
          <button
            key={item.value}
            ref={(element) => { buttons.current[index] = element; }}
            type="button"
            role="tab"
            id={`${id}-${item.value}`}
            aria-selected={value === item.value}
            aria-controls={item.panelId}
            tabIndex={value === item.value ? 0 : -1}
            onClick={() => onChange(item.value)}
            onKeyDown={(event) => {
              let next = index;
              if (event.key === "ArrowRight") next = (index + 1) % items.length;
              else if (event.key === "ArrowLeft") next = (index - 1 + items.length) % items.length;
              else if (event.key === "Home") next = 0;
              else if (event.key === "End") next = items.length - 1;
              else return;
              event.preventDefault();
              onChange(items[next].value);
              buttons.current[next]?.focus();
            }}
            className="study-tab"
          >
            {item.label}{item.count != null && item.count > 0 && <span className="ml-1.5 text-xs tabular-nums">{item.count}</span>}
          </button>
        ))}
      </div>
    </nav>
  );
}
