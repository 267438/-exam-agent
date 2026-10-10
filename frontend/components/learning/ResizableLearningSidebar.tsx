"use client";

import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import type { KeyboardEvent, PointerEvent, ReactNode } from "react";

const STORAGE_KEY = "exam-agent:learning-sidebar:v1";
const CHANGE_EVENT = "learning-sidebar-resized";
const DEFAULT_SIZE = { width: 280, outlineRatio: 34 };
type Size = typeof DEFAULT_SIZE;
type Axis = "width" | "height";
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

function readSize() {
  try { return window.localStorage.getItem(STORAGE_KEY) ?? ""; }
  catch { return ""; }
}
function subscribe(onChange: () => void) {
  const storage = (event: StorageEvent) => { if (event.key === STORAGE_KEY || event.key === null) onChange(); };
  window.addEventListener("storage", storage);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", storage);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}
function parseSize(raw: string): Size {
  try {
    const size = JSON.parse(raw);
    return {
      width: typeof size?.width === "number" && Number.isFinite(size.width) ? clamp(size.width, 260, 640) : DEFAULT_SIZE.width,
      outlineRatio: typeof size?.outlineRatio === "number" && Number.isFinite(size.outlineRatio) ? clamp(size.outlineRatio, 0, 100) : DEFAULT_SIZE.outlineRatio,
    };
  } catch { return DEFAULT_SIZE; }
}
type Drag = {
  axis: Axis; pointerId: number; x: number; y: number; width: number; outlineHeight: number;
  size: Size;
};

function ResizeHandle({ axis, value, min, max, controls, onStart, onMove, onFinish, onReset, onKeyDown }: {
  axis: Axis; value: number; min: number; max: number; controls: string;
  onStart: (event: PointerEvent<HTMLDivElement>) => void;
  onMove: (event: PointerEvent<HTMLDivElement>) => void;
  onFinish: (event: PointerEvent<HTMLDivElement>) => void;
  onReset: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void;
}) {
  const horizontal = axis === "height";
  return (
    <div role="separator" tabIndex={0}
      aria-label={horizontal ? "调整教练区域高度" : "调整教练区域宽度"}
      aria-orientation={horizontal ? "horizontal" : "vertical"}
      aria-controls={controls} aria-valuemin={Math.round(min)} aria-valuemax={Math.round(max)}
      aria-valuenow={Math.round(value)} aria-valuetext={`${Math.round(value)} 像素`}
      title={horizontal ? "向上拖动扩大教练区；方向键调整，双击恢复默认高度" : "向右拖动加宽；方向键调整，双击恢复默认宽度"}
      style={{ touchAction: "none" }}
      onPointerDown={onStart} onPointerMove={onMove} onPointerUp={onFinish}
      onPointerCancel={onFinish} onLostPointerCapture={onFinish}
      onDoubleClick={onReset} onKeyDown={onKeyDown}
      className={`group flex items-center justify-center outline-none focus-visible:ring-2 focus-visible:ring-primary ${horizontal ? "h-2 shrink-0 cursor-row-resize bg-subtle" : "absolute inset-y-0 -right-1 z-20 w-2 cursor-col-resize"}`}>
      <span className={`rounded-full bg-line-strong group-hover:bg-primary ${horizontal ? "h-1 w-10" : "h-10 w-1"}`} aria-hidden="true" />
    </div>
  );
}

/** 桌面课程侧栏：右边拖宽，上边拖高；不卸载大纲或教练，也不操作业务接口。 */
export default function ResizableLearningSidebar({ header, outline, coach, collapsed, collapsedContent }: {
  header: ReactNode;
  outline?: ReactNode;
  coach?: ReactNode;
  collapsed: boolean;
  collapsedContent: ReactNode;
}) {
  const id = useId();
  const asideRef = useRef<HTMLElement>(null);
  const splitRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<Drag | null>(null);
  const raw = useSyncExternalStore(subscribe, readSize, () => "");
  const [draft, setDraft] = useState<Size | null>(null);
  const [dragAxis, setDragAxis] = useState<Axis | null>(null);
  const size = draft ?? parseSize(raw);
  const [geometry, setGeometry] = useState({ width: 1024, height: 0 });
  const maxWidth = Math.max(260, Math.min(640, geometry.width - 520));
  const width = clamp(size.width, 260, maxWidth);
  const usableHeight = Math.max(0, geometry.height - 8);
  const minOutline = Math.min(64, usableHeight);
  const minCoach = Math.min(220, usableHeight - minOutline);
  const maxOutline = Math.max(minOutline, usableHeight - minCoach);
  const outlineHeight = clamp(usableHeight * size.outlineRatio / 100, minOutline, maxOutline);
  const coachHeight = usableHeight - outlineHeight;

  useEffect(() => {
    const aside = asideRef.current;
    if (!aside?.parentElement) return;
    const observer = new ResizeObserver(() => {
      const next = { width: aside.parentElement?.clientWidth ?? 1024, height: splitRef.current?.clientHeight ?? 0 };
      setGeometry(prev => prev.width === next.width && prev.height === next.height ? prev : next);
    });
    observer.observe(aside.parentElement);
    if (splitRef.current) observer.observe(splitRef.current);
    return () => observer.disconnect();
  }, [collapsed]);

  useEffect(() => {
    if (!dragAxis) return;
    const previousCursor = document.body.style.cursor;
    const previousSelect = document.body.style.userSelect;
    document.body.style.cursor = dragAxis === "width" ? "col-resize" : "row-resize";
    document.body.style.userSelect = "none";
    return () => {
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousSelect;
    };
  }, [dragAxis]);

  const save = (next: Size) => {
    setDraft(next);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      window.dispatchEvent(new Event(CHANGE_EVENT));
    } catch { /* 本机存储不可用时，本次页面仍可调整。 */ }
  };
  const start = (event: PointerEvent<HTMLDivElement>, axis: Axis) => {
    if (event.button !== 0 || dragRef.current) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      axis, pointerId: event.pointerId, x: event.clientX, y: event.clientY, width, outlineHeight,
      size,
    };
    setDragAxis(axis);
  };
  const move = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const next = drag.axis === "width"
      ? { ...drag.size, width: clamp(drag.width + event.clientX - drag.x, 260, maxWidth) }
      : { ...drag.size, outlineRatio: usableHeight > 0 ? clamp(drag.outlineHeight + event.clientY - drag.y, minOutline, maxOutline) / usableHeight * 100 : DEFAULT_SIZE.outlineRatio };
    drag.size = next;
    setDraft(next);
  };
  const finish = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    dragRef.current = null;
    setDragAxis(null);
    save(drag.size);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };
  const resizeKey = (event: KeyboardEvent<HTMLDivElement>, axis: Axis) => {
      const step = event.shiftKey ? 40 : 20;
      if (axis === "width") {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        save({ ...size, width: event.key === "Home" ? 260 : event.key === "End" ? maxWidth : clamp(width + (event.key === "ArrowRight" ? step : -step), 260, maxWidth) });
      } else {
        if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? maxOutline : event.key === "End" ? minOutline : clamp(outlineHeight + (event.key === "ArrowUp" ? -step : step), minOutline, maxOutline);
        save({ ...size, outlineRatio: usableHeight > 0 ? next / usableHeight * 100 : DEFAULT_SIZE.outlineRatio });
      }
  };

  return (
    <aside ref={asideRef} id={`${id}-sidebar`} className="relative hidden shrink-0 flex-col border-r border-line bg-surface lg:flex" style={{ width: collapsed ? 48 : width }}>
      {collapsed ? collapsedContent : <>
        {header}
        <div ref={splitRef} className="flex min-h-0 flex-1 flex-col">
          {outline && coach ? <>
            <div className="min-h-0 shrink-0 overflow-hidden" style={{ height: geometry.height ? outlineHeight : "34%" }}>{outline}</div>
            <ResizeHandle axis="height" value={coachHeight} min={minCoach} max={usableHeight - minOutline} controls={`${id}-coach`}
              onStart={event => start(event, "height")} onMove={move} onFinish={finish}
              onReset={() => save({ ...size, outlineRatio: DEFAULT_SIZE.outlineRatio })} onKeyDown={event => resizeKey(event, "height")} />
            <div id={`${id}-coach`} className="min-h-0 flex-1 overflow-hidden">{coach}</div>
          </> : <div id={`${id}-coach`} className="min-h-0 flex-1 overflow-hidden">{coach}</div>}
        </div>
        <ResizeHandle axis="width" value={width} min={260} max={maxWidth} controls={`${id}-sidebar`}
          onStart={event => start(event, "width")} onMove={move} onFinish={finish}
          onReset={() => save({ ...size, width: DEFAULT_SIZE.width })} onKeyDown={event => resizeKey(event, "width")} />
      </>}
    </aside>
  );
}
