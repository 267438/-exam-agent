"use client";

/**
 * 到期复习列表：薄弱点优先、逾期越久越靠前，可一键标记完成。
 *
 * 视觉（CHG-032）：Card 原语 + token；薄弱点用 warning 语义色。
 */

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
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
    <Card
      title="🔔 到期复习"
      actions={<span className="text-sm text-secondary">{items.length} 项</span>}
    >
      {items.length === 0 ? (
        <p className="py-4 text-center text-sm text-muted">暂无到期复习项 👍</p>
      ) : (
        <ul className="max-h-96 space-y-2 overflow-y-auto">
          {items.map((item) => {
            const severe = item.overdue_days >= SEVERE_OVERDUE_DAYS;
            return (
              <li
                key={item.chunk_id}
                className={`flex items-start gap-3 rounded-md border p-3 ${
                  item.is_weak
                    ? "border-warning-border bg-warning-subtle"
                    : "border-line bg-subtle"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="mb-1 flex items-center gap-2">
                    <Badge tone="neutral">Day {item.day}</Badge>
                    {item.is_weak && <Badge tone="amber">薄弱点</Badge>}
                    <span
                      className={`text-xs ${
                        severe ? "font-medium text-danger" : "text-muted"
                      }`}
                    >
                      逾期 {item.overdue_days} 天
                    </span>
                  </div>
                  <p className="truncate text-sm text-ink" title={item.title}>
                    {item.title}
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    间隔 {item.interval_days} 天 · 已复习 {item.review_count} 次
                  </p>
                </div>
                <Button
                  size="sm"
                  className="shrink-0"
                  loading={completingId === item.chunk_id}
                  onClick={() => onComplete(item.chunk_id)}
                >
                  ✓ 已复习
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
