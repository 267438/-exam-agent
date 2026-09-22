"use client";

/**
 * 首页「今日待办」区块（CHG-037）。
 *
 * 把「今天该做什么」从模块目录里提炼成一份带链接的行动清单：
 * 继续学习 → 到期错题 → 自建课已掌握的点 → 公开课到期知识卡。
 *
 * 设计取舍：
 * - **自包含**：本组件自己拉数据，与首页既有的 4 张模块卡片解耦，
 *   失败时只影响自己（不需要回改既有请求），出问题删掉一处挂载即可回退。
 * - **错误不静默**：待办是首页的主行动面，静默失败会让首页失去意义，
 *   因此失败渲染可重试的 danger 横幅（区别于既有卡片的静默降级）。
 * - **只跳转不打卡**：待办项就是入口，不引入任何完成状态与写入（ADR D26）。
 * - href 与文案都在前端映射——后端只给语义化 `kind` 与事实。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import { getToday } from "@/services/todayService";
import type { TodayResponse, TodayTodoItem } from "@/types/today";

/** Badge 支持的色调（与 ui/Badge.tsx 的 TONES 对齐） */
type BadgeTone = "neutral" | "blue" | "green" | "red" | "amber";

/**
 * 内容状态 → 徽标。
 *
 * 遵守色彩纪律：绿/红/琥珀只用于状态反馈；
 * 「待审核 / 待生成」用琥珀而非绿——避免诱导用户点进去学一份还没生效的内容。
 */
const STATUS_BADGES: Record<string, { tone: BadgeTone; label: string }> = {
  active: { tone: "green", label: "可学习" },
  ready: { tone: "green", label: "可学习" },
  generating: { tone: "blue", label: "生成中" },
  pending_review: { tone: "amber", label: "待审核" },
  missing: { tone: "amber", label: "待生成" },
  not_generated: { tone: "amber", label: "待生成" },
  failed: { tone: "red", label: "生成失败" },
  rejected: { tone: "red", label: "已弃用" },
};

/** 每类待办的前置图标 */
const KIND_ICONS: Record<TodayTodoItem["kind"], string> = {
  review_due: "🔔",
  learn_day: "🧠",
  course_lesson: "🎓",
  wrong_due: "📝",
  recall_due: "🔁",
};

/** 待办项跳转目标（前端路由由前端决定）。 */
function todoHref(item: TodayTodoItem): string {
  // 自定义课走动态段；平台课与到期复习都落在 /ai-learning 看板
  // （该看板默认展示后端判定的当前天，因此无需 URL 参数深链）
  if (
    (item.kind === "course_lesson" || item.kind === "recall_due") &&
    item.course_id != null
  ) {
    return `/courses/${item.course_id}`;
  }
  if (item.kind === "wrong_due") {
    return "/review?due=1";
  }
  if (item.kind === "learn_day" && item.course_slug) {
    return `/public-courses/${item.course_slug}`;
  }
  if (item.kind === "review_due" && item.course_slug) {
    return `/public-courses/${item.course_slug}`;
  }
  return "/public-courses";
}

/** 待办项主文案。 */
function todoText(item: TodayTodoItem): string {
  switch (item.kind) {
    case "review_due":
      return `复习 ${item.count ?? 0} 张到期知识卡`;
    case "wrong_due":
      return `复习 ${item.count ?? 0} 道到期错题`;
    case "recall_due":
      return `复习《${item.course_title}》${item.count ?? 0} 个已掌握的点`;
    case "learn_day":
      return `继续《${item.course_title || "公开课"}》Day ${item.day ?? ""}`;
    case "course_lesson":
      return `继续《${item.course_title}》Day ${item.day ?? ""}`;
    default:
      return "待办";
  }
}

/** 待办项次级说明（逾期、薄弱点、总天数）。 */
function todoMeta(item: TodayTodoItem): string {
  const parts: string[] = [];
  if (item.kind === "review_due") {
    if (item.max_overdue_days > 0) parts.push(`最长逾期 ${item.max_overdue_days} 天`);
    if (item.weak_count > 0) parts.push(`含 ${item.weak_count} 个薄弱点`);
  } else if (item.total_days != null) {
    parts.push(item.kind === "learn_day" ? `共 ${item.total_days} 天` : `共 ${item.total_days} 讲`);
  }
  return parts.join(" · ");
}

/** 待办项的列表 key。公开课按 slug 区分，自建课按课程 ID 区分。 */
function todoKey(item: TodayTodoItem): string {
  return `${item.kind}:${item.course_slug ?? ""}:${item.course_id ?? ""}:${item.day ?? ""}`;
}

/** 加载态骨架行，风格与首页既有的 StatSkeleton 一致。 */
function TodoSkeleton() {
  return (
    <div className="space-y-2">
      {[0, 1].map((i) => (
        <div key={i} className="flex items-center gap-3 rounded-md border border-line px-3 py-3">
          <span className="h-5 w-5 shrink-0 animate-pulse rounded bg-hover" />
          <span className="h-4 flex-1 animate-pulse rounded bg-hover" />
        </div>
      ))}
    </div>
  );
}

export default function TodayTodo({ className }: { className?: string }) {
  const [data, setData] = useState<TodayResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const retry = useCallback(() => {
    setLoading(true);
    setError(false);
    setReloadKey((k) => k + 1);
  }, []);

  useEffect(() => {
    let cancelled = false;
    getToday()
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const todos = data?.todos ?? [];

  return (
    <Card
      title="今日待办"
      className={className}
      actions={
        !loading && (
          <Button variant="ghost" size="sm" onClick={retry}>
            刷新
          </Button>
        )
      }
    >
      {loading && <TodoSkeleton />}

      {!loading && error && (
        <Banner tone="danger">
          <div className="flex flex-wrap items-center gap-3">
            <span>今日待办加载失败。</span>
            <Button variant="secondary" size="sm" onClick={retry}>
              重试
            </Button>
          </div>
        </Banner>
      )}

      {!loading && !error && todos.length === 0 && (
        <div className="flex flex-wrap items-center gap-3 text-sm text-secondary">
          <span>还没有进行中的课。</span>
          <Link href="/public-courses" className="text-primary hover:underline">
            从公开课选一门
          </Link>
          <Link href="/courses/new" className="text-primary hover:underline">
            用主题开一门自建课
          </Link>
        </div>
      )}

      {!loading && !error && todos.length > 0 && (
        <ul className="space-y-2">
          {todos.map((item) => {
            const badge = STATUS_BADGES[item.status];
            const meta = todoMeta(item);
            return (
              <li key={todoKey(item)}>
                <Link
                  href={todoHref(item)}
                  className="group flex items-center gap-3 rounded-md border border-line px-3 py-2.5 transition-colors hover:border-primary/40 hover:bg-hover"
                >
                  <span aria-hidden className="shrink-0 text-lg">
                    {KIND_ICONS[item.kind]}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-ink">
                      {todoText(item)}
                    </span>
                    {meta && <span className="mt-0.5 block text-xs text-muted">{meta}</span>}
                  </span>
                  {badge && <Badge tone={badge.tone}>{badge.label}</Badge>}
                  <span className="shrink-0 text-xs text-muted transition-colors group-hover:text-primary">
                    去处理 →
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
