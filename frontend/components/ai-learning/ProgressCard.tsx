"use client";

/**
 * 学习进度卡：天数进度、间隔预警、薄弱点、门控上限。
 *
 * 视觉（CHG-032）：换用 Card 原语与设计 token；
 * 薄弱点与节奏提示属于状态语义，因此保留 warning 色调，其余底色一律中性。
 */

import Banner from "@/components/ui/Banner";
import Card from "@/components/ui/Card";
import { LearningProgress } from "@/types/aiLearning";

interface ProgressCardProps {
  progress: LearningProgress;
}

/** 间隔超过该天数即视为遗忘风险高 */
const FORGETTING_RISK_DAYS = 7;

export default function ProgressCard({ progress }: ProgressCardProps) {
  const { current_day, total_days, days_since_last, weak_points, progress_notes } =
    progress;
  const passed = progress.days.filter((day) => day.status === "done").length;
  const percent = Math.round((passed / total_days) * 100);
  const risky = (days_since_last ?? 0) >= FORGETTING_RISK_DAYS;

  return (
    <Card
      title="📊 学习进度"
      actions={
        <span className="text-sm text-secondary">
          Day {current_day} / {total_days}
        </span>
      }
    >
      {/* 进度条 */}
      <div className="mb-4 h-2.5 w-full overflow-hidden rounded-full bg-hover">
        <div
          className="h-full rounded-full bg-primary transition-all"
          style={{ width: `${percent}%` }}
        />
      </div>

      <dl className="mb-4 grid grid-cols-2 gap-3 text-sm">
        <div className="rounded-md bg-subtle p-3">
          <dt className="mb-1 text-secondary">最近学习</dt>
          <dd className="font-medium text-ink">{progress.last_study_date || "无记录"}</dd>
        </div>
        <div className={`rounded-md p-3 ${risky ? "bg-danger-subtle" : "bg-subtle"}`}>
          <dt className={`mb-1 ${risky ? "text-danger" : "text-secondary"}`}>距上次学习</dt>
          <dd className={`font-medium ${risky ? "text-danger-strong" : "text-ink"}`}>
            {days_since_last === null ? "—" : `${days_since_last} 天`}
            {risky && <span className="ml-2 text-xs">⚠️ 遗忘风险高</span>}
          </dd>
        </div>
        <div className="rounded-md bg-subtle p-3">
          <dt className="mb-1 text-secondary">待复习</dt>
          <dd className="font-medium text-ink">
            {progress.review_due} / {progress.review_total} 张卡
          </dd>
        </div>
        <div className="rounded-md bg-subtle p-3">
          <dt className="mb-1 text-secondary">可教学上限</dt>
          <dd className="font-medium text-ink">Day {current_day}</dd>
        </div>
      </dl>

      {progress_notes.length > 0 && (
        <Banner tone="neutral" className="mb-4">
          {progress_notes.map((note, i) => (
            <p key={i}>⏱️ {note}</p>
          ))}
        </Banner>
      )}

      <div>
        <h3 className="mb-2 text-sm font-medium text-secondary">
          🎯 薄弱点（{weak_points.length}）
        </h3>
        {weak_points.length === 0 ? (
          <p className="text-sm text-muted">暂无记录</p>
        ) : (
          <ul className="space-y-1.5">
            {weak_points.map((point, i) => (
              <li
                key={i}
                className="rounded-r-md border-l-2 border-warning bg-warning-subtle py-1.5 pl-3 text-sm text-ink"
              >
                {point}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
