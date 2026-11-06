"use client";

/**
 * 顶栏「背景」：五种内置背景 + 一张本机图片。
 * 只改变这台浏览器的显示，不写账号、不请求后端。
 */

import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";

import {
  BG_PRESETS,
  applyCustomFile,
  applyPreset,
  backgroundKey,
  subscribeBackground,
} from "@/lib/backgrounds";
import { cn } from "@/components/ui/cn";

const PRESET_KEYS = ["mist", "ink", "grid", "books", "plain"] as const;

export default function BackgroundMenu() {
  const [open, setOpen] = useState(false);
  const key = useSyncExternalStore(subscribeBackground, backgroundKey, () => "mist" as const);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const fileId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const choosePreset = (preset: (typeof PRESET_KEYS)[number]) => {
    applyPreset(preset);
    setNote(null);
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setNote(null);
    try {
      const saved = await applyCustomFile(file);
      setNote(saved === "saved" ? "已保存在这台浏览器。" : "这次能看，刷新后会回到雾青山水。");
    } catch (err) {
      setNote(err instanceof Error ? err.message : "这张图片用不了");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        className="inline-flex h-11 min-w-11 items-center justify-center gap-1.5 rounded-md px-2.5 text-sm text-secondary transition-colors hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
        aria-label="更换背景"
        aria-expanded={open}
        aria-controls="bg-menu"
        onClick={() => setOpen((value) => !value)}
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <path d="M3 16l5-5 4 4 3-3 6 6" />
          <circle cx="16" cy="9" r="1.6" />
        </svg>
        <span className="hidden sm:inline">背景</span>
      </button>
      {open && (
        <div
          id="bg-menu"
          role="dialog"
          aria-label="更换背景"
          className="absolute right-0 z-40 mt-2 w-[min(344px,calc(100vw-1.5rem))] rounded-xl border border-line bg-surface p-4 shadow-[0_12px_32px_-8px_rgba(30,39,51,0.24)]"
        >
          <p className="mb-3 text-sm font-semibold text-ink">背景</p>
          <div className="grid grid-cols-3 gap-2.5">
            {PRESET_KEYS.map((preset) => {
              const item = BG_PRESETS[preset];
              const pressed = key === preset;
              return (
                <button
                  key={preset}
                  type="button"
                  aria-pressed={pressed}
                  onClick={() => choosePreset(preset)}
                  className="text-left text-xs text-secondary aria-pressed:font-semibold aria-pressed:text-ink"
                >
                  <span
                    className={cn(
                      "mb-1.5 block aspect-[16/10] rounded-md bg-cover bg-center",
                      pressed ? "shadow-[0_0_0_2px_var(--color-primary)]" : "shadow-[inset_0_0_0_1px_var(--color-line)]",
                    )}
                    style={
                      item.url
                        ? { backgroundImage: `url("${item.url}")` }
                        : { background: item.paper }
                    }
                  />
                  {item.name}
                </button>
              );
            })}
            <label
              htmlFor={fileId}
              className={cn(
                "cursor-pointer text-left text-xs text-secondary",
                key === "custom" && "font-semibold text-ink",
                busy && "pointer-events-none opacity-60",
              )}
            >
              <span
                className={cn(
                  "mb-1.5 grid aspect-[16/10] place-items-center rounded-md border border-dashed border-line-strong bg-[var(--paper)] text-lg text-muted",
                  key === "custom" && "shadow-[0_0_0_2px_var(--color-primary)]",
                )}
              >
                +
              </span>
              {busy ? "处理中…" : "本地图片"}
            </label>
            <input
              id={fileId}
              type="file"
              accept="image/*"
              className="sr-only"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                void onFile(file);
              }}
            />
          </div>
          <p className="mt-3 text-xs text-muted">
            {note ?? "只改变这台浏览器上的显示。换图后纸面底色跟着图走。"}
          </p>
        </div>
      )}
    </div>
  );
}
