"use client";

/**
 * 学习进度卡：天数进度、间隔预警、薄弱点、门控上限。
 */

import { LearningProgress } from "@/types/aiLearning";

interface ProgressCardProps {
  progress: LearningProgress;
}

/** 间隔超过该天数即视为遗忘风险高 */
const FORGETTING_RISK_DAYS = 7;

export default function ProgressCard({ progress }: ProgressCardProps) {
  const { current_day, total_days, days_since_last, weak_points, progress_notes } =
    progress;
  const percent = Math.round((current_day / total_days) * 100);
  const risky = (days_since_last ?? 0) >= FORGETTING_RISK_DAYS;

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-baseline justify-between mb-3">
        <h2 className="text-lg font-semibold text-gray-800">📊 学习进度</h2>
        <span className="text-sm text-gray-500">
          Day {current_day} / {total_days}
        </span>
      </div>

      {/* 进度条 */}
      <div className="w-full h-2.5 bg-gray-100 rounded-full overflow-hidden mb-4">
        <div
          className="h-full bg-blue-600 rounded-full transition-all"
          style={{ width: `${percent}%` }}
        />
      </div>

      <dl className="grid grid-cols-2 gap-3 text-sm mb-4">
        <div className="bg-gray-50 rounded-lg p-3">
          <dt className="text-gray-500 mb-1">最近学习</dt>
          <dd className="text-gray-800 font-medium">
            {progress.last_study_date || "无记录"}
          </dd>
        </div>
        <div
          className={`rounded-lg p-3 ${
            risky ? "bg-red-50" : "bg-gray-50"
          }`}
        >
          <dt className={`mb-1 ${risky ? "text-red-500" : "text-gray-500"}`}>
            距上次学习
          </dt>
          <dd
            className={`font-medium ${
              risky ? "text-red-600" : "text-gray-800"
            }`}
          >
            {days_since_last === null ? "—" : `${days_since_last} 天`}
            {risky && <span className="ml-2 text-xs">⚠️ 遗忘风险高</span>}
          </dd>
        </div>
        <div className="bg-gray-50 rounded-lg p-3">
          <dt className="text-gray-500 mb-1">待复习</dt>
          <dd className="text-gray-800 font-medium">
            {progress.review_due} / {progress.review_total} 张卡
          </dd>
        </div>
        <div className="bg-gray-50 rounded-lg p-3">
          <dt className="text-gray-500 mb-1">可教学上限</dt>
          <dd className="text-gray-800 font-medium">
            Day {progress.max_unlocked_day}
          </dd>
        </div>
      </dl>

      {progress_notes.length > 0 && (
        <div className="mb-4 text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-3">
          {progress_notes.map((note, i) => (
            <p key={i}>⏱️ {note}</p>
          ))}
        </div>
      )}

      <div>
        <h3 className="text-sm font-medium text-gray-700 mb-2">
          🎯 薄弱点（{weak_points.length}）
        </h3>
        {weak_points.length === 0 ? (
          <p className="text-sm text-gray-400">暂无记录</p>
        ) : (
          <ul className="space-y-1.5">
            {weak_points.map((point, i) => (
              <li
                key={i}
                className="text-sm text-gray-700 bg-orange-50 border-l-2 border-orange-400 pl-3 py-1.5 rounded-r"
              >
                {point}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
