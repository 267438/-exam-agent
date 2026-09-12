"use client";

/**
 * 左侧大纲导航：列出全部天，已通过与可学习态可点，锁定态灰色并提示。
 */

import { useState } from "react";

import { CourseDetailDay } from "@/types/customCourse";

const DOT_STYLE: Record<string, string> = {
  done: "bg-green-500",
  unlocked: "bg-blue-500",
  locked: "bg-gray-300",
};

export default function OutlineNav({
  days,
  selectedDay,
  onSelect,
}: {
  days: CourseDetailDay[];
  selectedDay: number;
  onSelect: (day: number) => void;
}) {
  const [hint, setHint] = useState<string | null>(null);

  return (
    <nav className="shrink-0 max-h-[40%] overflow-y-auto px-3 py-2 space-y-0.5">
      <h2 className="text-[11px] font-medium text-gray-500 px-1 pb-1">🗺️ 课程大纲</h2>
      {days.map((d) => {
        const locked = d.status === "locked";
        const active = d.day === selectedDay;
        return (
          <button
            key={d.day}
            onClick={() => {
              if (locked) {
                setHint(`请先通过 Day ${d.day - 1} 再学习 Day ${d.day}`);
                return;
              }
              setHint(null);
              onSelect(d.day);
            }}
            title={locked ? `请先通过 Day ${d.day - 1}` : d.title}
            className={`w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-left text-xs transition-colors ${
              active
                ? "bg-blue-50 text-blue-700"
                : locked
                  ? "text-gray-400 cursor-not-allowed"
                  : "text-gray-700 hover:bg-gray-100"
            }`}
          >
            <span className={`shrink-0 w-2 h-2 rounded-full ${DOT_STYLE[d.status] ?? "bg-gray-300"}`} />
            <span className="shrink-0 font-mono text-[10px] w-8">Day {d.day}</span>
            <span className="truncate">{d.title}</span>
            {d.quiz_score !== null && (
              <span className="ml-auto shrink-0 text-[10px] text-gray-400">
                {d.quiz_score}/{d.quiz_total ?? 3}
              </span>
            )}
          </button>
        );
      })}
      {hint && (
        <p className="text-[10px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1 mt-1">
          {hint}
        </p>
      )}
    </nav>
  );
}
