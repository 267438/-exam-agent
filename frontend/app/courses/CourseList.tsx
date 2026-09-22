"use client";

/**
 * 自定义课程列表（CHG-032）：卡片展示 title / 状态 / 进度，进入看板或删除。
 *
 * 骨架变化同错题本：原左侧全局导航由 AppShell 顶栏承担，本页改为 standard 居中内容页。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button, { buttonClasses } from "@/components/ui/Button";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import { deleteCourse, listCourses } from "@/services/customCourseService";
import { CustomCourseSummary } from "@/types/customCourse";

const STATUS_LABEL: Record<string, string> = {
  generating: "生成大纲中",
  failed: "大纲失败",
  draft: "草稿",
  active: "学习中",
  completed: "已完成",
};

/** 课程状态是状态语义，用 Badge 色调表达 */
const STATUS_TONES: Record<string, "amber" | "blue" | "green" | "red"> = {
  generating: "blue",
  failed: "red",
  draft: "amber",
  active: "blue",
  completed: "green",
};

export default function CourseList() {
  const [items, setItems] = useState<CustomCourseSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await listCourses();
      setItems(res.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await listCourses();
        if (cancelled) return;
        setItems(res.items);
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const hasGenerating = items.some((c) => c.status === "generating");
  useEffect(() => {
    if (!hasGenerating) return;
    const timer = setInterval(() => {
      void listCourses()
        .then((res) => setItems(res.items))
        .catch(() => {
          /* 静默 */
        });
    }, 2_500);
    return () => clearInterval(timer);
  }, [hasGenerating]);

  const handleDelete = async (id: number, title: string) => {
    if (!confirm(`确定删除课程「${title}」及其全部学习记录吗？`)) return;
    setDeletingId(id);
    setError(null);
    try {
      await deleteCourse(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="自建课"
        description="用主题生成，答对 2 题解锁下一天。"
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={load} loading={loading}>
              刷新
            </Button>
            <Link href="/courses/new" className={buttonClasses({ size: "sm" })}>
              + 新建课程
            </Link>
          </>
        }
      />

      {error && (
        <Banner tone="danger" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}

      {loading && items.length === 0 && (
        <div className="flex h-40 items-center justify-center gap-2 text-sm text-muted">
          <Spinner size="md" />
          加载中…
        </div>
      )}

      {!loading && items.length === 0 && (
        <div className="py-16 text-center text-muted">
          <p className="mb-3 text-4xl">📭</p>
          <p className="mb-4 text-sm">还没有自定义课程</p>
          <Link href="/courses/new" className={buttonClasses()}>
            创建第一门课程
          </Link>
        </div>
      )}

      <div className="space-y-3">
        {items.map((course) => (
          <div
            key={course.id}
            className="rounded-lg border border-line bg-surface p-4 transition-colors hover:border-line-strong"
          >
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <Link
                    href={`/courses/${course.id}`}
                    className="truncate text-base font-medium text-ink transition-colors hover:text-primary"
                  >
                    {course.title || course.topic}
                  </Link>
                  <Badge tone={STATUS_TONES[course.status] ?? "neutral"}>
                    {STATUS_LABEL[course.status] ?? course.status}
                  </Badge>
                </div>
                <p className="mt-1 truncate text-xs text-muted">主题：{course.topic}</p>
                <p className="mt-1 text-xs text-muted">
                  已通过 {course.passed_days} / {course.total_days} 天 · 当前 Day{" "}
                  {course.current_day}
                </p>
              </div>
              <div className="flex shrink-0 gap-2">
                <Link
                  href={`/courses/${course.id}`}
                  className={buttonClasses({ variant: "secondary", size: "sm" })}
                >
                  进入
                </Link>
                <Button
                  variant="danger-ghost"
                  size="sm"
                  loading={deletingId === course.id}
                  onClick={() => handleDelete(course.id, course.title || course.topic)}
                >
                  删除
                </Button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
