"use client";

/**
 * 到期复习列表：薄弱点优先、逾期越久越靠前，可一键标记完成。
 */

import { ReviewItem } from "@/types/aiLearning";

interface ReviewDueListProps {
  items: ReviewItem[];
  onComplete: (chunkId: number) => void;
  completingId: number | null;
}

/** 逾期超过该天数用更强的高亮 */
const SEVERE_OVERDUE_DAYS = 14;

export default function ReviewDueList({
  items,
  onComplete,
  completingId,
}: ReviewDueListProps) {
  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-baseline justify-between mb-3">
        <h2 className="text-lg font-semibold text-gray-800">🔔 到期复习</h2>
        <span className="text-sm text-gray-500">{items.length} 项</span>
      </div>

      {items.length === 0 ? (
        <p className="text-sm text-gray-400 py-4 text-center">
          暂无到期复习项 👍
        </p>
      ) : (
        <ul className="space-y-2 max-h-96 overflow-y-auto">
          {items.map((item) => {
            const severe = item.overdue_days >= SEVERE_OVERDUE_DAYS;
            return (
              <li
                key={item.chunk_id}
                className={`flex items-start gap-3 rounded-lg p-3 border ${
                  item.is_weak
                    ? "bg-orange-50 border-orange-200"
                    : "bg-gray-50 border-gray-200"
                }`}
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xs font-mono px-1.5 py-0.5 rounded bg-blue-100 text-blue-700">
                      Day {item.day}
                    </span>
                    {item.is_weak && (
                      <span className="text-xs px-1.5 py-0.5 rounded bg-orange-200 text-orange-800">
                        薄弱点
                      </span>
                    )}
                    <span
                      className={`text-xs ${
                        severe ? "text-red-600 font-medium" : "text-gray-500"
                      }`}
                    >
                      逾期 {item.overdue_days} 天
                    </span>
                  </div>
                  <p className="text-sm text-gray-800 truncate" title={item.title}>
                    {item.title}
                  </p>
                  <p className="text-xs text-gray-500 mt-1">
                    间隔 {item.interval_days} 天 · 已复习 {item.review_count} 次
                  </p>
                </div>
                <button
                  onClick={() => onComplete(item.chunk_id)}
                  disabled={completingId === item.chunk_id}
                  className="shrink-0 text-xs px-3 py-1.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {completingId === item.chunk_id ? "处理中…" : "✓ 已复习"}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
