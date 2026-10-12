"use client";

/**
 * 左侧大纲导航：列出全部天，已通过与可学习态可点，锁定态灰色并提示。
 *
 * 视觉（CHG-032）：选中态用 `primary-subtle`（蓝只给选中态与主 CTA），状态圆点走语义色。
 */

import { useState } from "react";

import { CourseDetailDay } from "@/types/customCourse";
import { formatMaterialRef } from "@/lib/materialRefs";

/** 状态圆点：绿=已完成，蓝=可学习，灰=未解锁 */
const DOT_STYLE: Record<string, string> = {
  done: "bg-success",
  unlocked: "bg-primary",
  locked: "bg-line-strong",
};

export default function OutlineNav({
  days,
  selectedDay,
  onSelect,
  className,
}: {
  days: CourseDetailDay[];
  selectedDay: number;
  onSelect: (day: number) => void;
  className?: string;
}) {
  const [hint, setHint] = useState<string | null>(null);

  return (
    <nav aria-label="课程路线" className={className ?? "max-h-[34%] shrink-0 space-y-1 overflow-y-auto px-3 py-3"}>
      <h2 className="px-2 pb-2 text-xs font-medium text-secondary">课程路线</h2>
      {days.map((d) => {
        const locked = d.status === "locked";
        const active = d.day === selectedDay;
        return (
          <button
            key={d.day}
            aria-current={active ? "step" : undefined}
            onClick={() => {
              if (locked) {
                setHint(`请先通过 Day ${d.day - 1} 再学习 Day ${d.day}`);
                return;
              }
              setHint(null);
              onSelect(d.day);
            }}
            title={
              locked
                ? `请先通过 Day ${d.day - 1}`
                : d.material_refs && d.material_refs.length > 0
                  ? `${d.title}（${d.material_refs.map(formatMaterialRef).join("、")}）`
                  : d.title
            }
            className={`flex w-full items-start gap-2 rounded-lg px-3 py-2.5 text-left text-sm transition-colors ${
              active
                ? "bg-primary-subtle text-primary"
                : locked
                  ? "cursor-not-allowed text-muted"
                  : "text-secondary hover:bg-hover"
            }`}
          >
            <span
              className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${DOT_STYLE[d.status] ?? "bg-line-strong"}`}
            />
            <span className="min-w-0 flex-1"><span className="block">{d.title}</span><span className="mt-1 block text-xs opacity-80">Day {d.day} · {d.status === "done" ? "已通过" : locked ? "待解锁" : "可学习"}</span></span>
            {d.quiz_score !== null && (
              <span className="ml-auto shrink-0 text-[10px] text-muted">
                {d.quiz_score}/{d.quiz_total ?? 3}
              </span>
            )}
          </button>
        );
      })}
      {hint && (
        <p className="mt-1 rounded-md border border-warning-border bg-warning-subtle px-2 py-1 text-[10px] text-warning-strong">
          {hint}
        </p>
      )}
    </nav>
  );
}
