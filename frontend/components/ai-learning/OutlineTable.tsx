"use client";

/**
 * 25 天路线表：展示每天的主题、掌握状态与小测成绩。
 *
 * 门控说明：Day > max_unlocked_day 的条目为锁定态，
 * 对应笔记里「学完 Day N 再开启 Day N+1」的约定。
 */

import { LearningDay } from "@/types/aiLearning";

interface OutlineTableProps {
  days: LearningDay[];
  maxUnlockedDay: number;
}

/** 状态徽章样式 */
const STATUS_STYLE: Record<string, string> = {
  done: "bg-green-100 text-green-700",
  unlocked: "bg-blue-100 text-blue-700",
  locked: "bg-gray-100 text-gray-500",
};

const STATUS_LABEL: Record<string, string> = {
  done: "已完成",
  unlocked: "可学习",
  locked: "未解锁",
};

export default function OutlineTable({ days, maxUnlockedDay }: OutlineTableProps) {
  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-baseline justify-between mb-1">
        <h2 className="text-lg font-semibold text-gray-800">🗺️ 25 天路线</h2>
        <span className="text-sm text-gray-500">
          已通过 Day {maxUnlockedDay} · 当前可学 Day {Math.min(maxUnlockedDay + 1, 25)}
        </span>
      </div>
      <p className="text-xs text-gray-500 mb-4">
        按约定不提前推进：超出上限的内容教练会拒绝讲授。
      </p>

      <div className="max-h-96 overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-white">
            <tr className="text-left text-xs text-gray-500 border-b border-gray-200">
              <th className="py-2 pr-2 font-medium">Day</th>
              <th className="py-2 pr-2 font-medium">主题</th>
              <th className="py-2 pr-2 font-medium">阶段</th>
              <th className="py-2 pr-2 font-medium">状态</th>
              <th className="py-2 font-medium">小测</th>
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr
                key={d.day}
                className={`border-b border-gray-100 ${
                  d.status === "locked" ? "opacity-60" : ""
                }`}
              >
                <td className="py-2 pr-2 font-mono text-gray-700">{d.day}</td>
                <td className="py-2 pr-2 text-gray-800">
                  {d.topic || <span className="text-gray-400">—</span>}
                  {d.difficulty && (
                    <span className="ml-2 text-xs text-gray-400">
                      {d.difficulty}
                    </span>
                  )}
                </td>
                <td className="py-2 pr-2 text-xs text-gray-500">{d.stage}</td>
                <td className="py-2 pr-2">
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full ${
                      STATUS_STYLE[d.status] ?? STATUS_STYLE.locked
                    }`}
                  >
                    {STATUS_LABEL[d.status] ?? d.status}
                  </span>
                </td>
                <td className="py-2 text-xs text-gray-600">
                  {d.quiz_total
                    ? `${d.quiz_score ?? 0} / ${d.quiz_total}`
                    : d.study_date
                      ? "未作答"
                      : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
