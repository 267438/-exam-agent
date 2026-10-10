"use client";

import type { LearningDay } from "@/types/aiLearning";

export default function LearningOutline({ days, selectedDay, onSelect, className }: {
  days: LearningDay[];
  selectedDay: number;
  onSelect: (day: number) => void;
  className?: string;
}) {
  return (
    <nav className={className ?? "max-h-[34%] shrink-0 overflow-y-auto px-3 py-3"} aria-label="课程路线">
      <h2 className="mb-2 px-2 text-xs font-medium text-secondary">课程路线</h2>
      {days.map((day) => (
        <button key={day.day} type="button" disabled={day.status === "locked"}
          aria-current={selectedDay === day.day ? "step" : undefined}
          onClick={() => onSelect(day.day)}
          className={`mb-1 flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left text-sm ${selectedDay === day.day ? "bg-primary-subtle text-primary" : "text-secondary hover:bg-hover disabled:cursor-not-allowed disabled:text-muted disabled:hover:bg-transparent"}`}
          title={day.status === "locked" ? `通过 Day ${day.day - 1} 后解锁` : day.topic}>
          <span className="w-5 shrink-0 pt-0.5 text-xs tabular-nums" aria-hidden="true">{day.status === "done" ? "✓" : day.day.toString().padStart(2, "0")}</span>
          <span className="min-w-0"><span className="block">{day.topic || `Day ${day.day}`}</span><span className="mt-1 block text-xs opacity-80">Day {day.day} · {day.status === "done" ? "已通过" : day.status === "locked" ? "待解锁" : "可学习"}</span></span>
        </button>
      ))}
    </nav>
  );
}
