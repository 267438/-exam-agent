"use client";

/**
 * 25 天路线表：展示每天的主题、掌握状态与小测成绩。
 *
 * 门控说明：Day > max_unlocked_day 的条目为锁定态，
 * 对应笔记里「学完 Day N 再开启 Day N+1」的约定。
 *
 * 视觉（CHG-032）：Card 原语 + token；状态用 Badge 的语义色调。
 */

import Badge from "@/components/ui/Badge";
import Card from "@/components/ui/Card";
import { LearningDay } from "@/types/aiLearning";

interface OutlineTableProps {
  days: LearningDay[];
  maxUnlockedDay: number;
}

/** 状态是状态语义，用 Badge 色调表达 */
const STATUS_TONES: Record<string, "green" | "blue" | "neutral"> = {
  done: "green",
  unlocked: "blue",
  locked: "neutral",
};

const STATUS_LABEL: Record<string, string> = {
  done: "小测通过",
  unlocked: "可学习",
  locked: "未解锁",
};

export default function OutlineTable({ days, maxUnlockedDay }: OutlineTableProps) {
  const hasPractice = days.some((day) => day.practice_available);
  return (
    <Card
      title={`🗺️ ${days.length} 天路线`}
      actions={
        <span className="text-sm text-secondary">
          已通过 {days.filter((day) => day.status === "done").length} 天 · 当前可学 Day {Math.min(maxUnlockedDay + 1, days.length)}
        </span>
      }
    >
      <p className="mb-4 text-xs text-secondary">
        按约定不提前推进：超出上限的内容教练会拒绝讲授。
      </p>

      <div className="max-h-96 overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-surface">
            <tr className="border-b border-line text-left text-xs text-secondary">
              <th className="py-2 pr-2 font-medium">Day</th>
              <th className="py-2 pr-2 font-medium">主题</th>
              <th className="py-2 pr-2 font-medium">阶段</th>
              <th className="py-2 pr-2 font-medium">状态</th>
              <th className="py-2 font-medium">小测</th>
              {hasPractice && <th className="py-2 font-medium">实战自评</th>}
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr
                key={d.day}
                className={`border-b border-line ${d.status === "locked" ? "opacity-60" : ""}`}
              >
                <td className="py-2 pr-2 font-mono text-secondary">{d.day}</td>
                <td className="py-2 pr-2 text-ink">
                  {d.topic || <span className="text-muted">—</span>}
                  {d.difficulty && (
                    <span className="ml-2 text-xs text-muted">{d.difficulty}</span>
                  )}
                </td>
                <td className="py-2 pr-2 text-xs text-secondary">{d.stage}</td>
                <td className="py-2 pr-2">
                  <Badge tone={STATUS_TONES[d.status] ?? "neutral"}>
                    {STATUS_LABEL[d.status] ?? d.status}
                  </Badge>
                </td>
                <td className="py-2 text-xs text-secondary">
                  {d.quiz_total
                    ? `${d.quiz_score ?? 0} / ${d.quiz_total}`
                    : d.study_date
                      ? "未作答"
                      : "—"}
                </td>
                {hasPractice && (
                  <td className="py-2 text-xs text-secondary">
                    {d.practice_available ? (d.practice_submitted ? "已提交" : "待提交") : "—"}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
