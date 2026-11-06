"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import { listPublicCourses, type PublicCourseItem } from "@/services/aiLearningService";

export default function PublicCourseCatalog() {
  const [items, setItems] = useState<PublicCourseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await listPublicCourses();
        if (cancelled) return;
        setItems(data);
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
  }, [reloadKey]);

  const retry = () => {
    setLoading(true);
    setError(null);
    setReloadKey((value) => value + 1);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="公开课"
        description="平台维护的既定课程，打开就能学。自建课请走「课程」。"
      />

      {error && <Banner tone="danger"><div className="flex flex-wrap items-center gap-3"><span className="min-w-0 flex-1">{error}</span><Button variant="secondary" size="sm" onClick={retry}>重新加载</Button></div></Banner>}

      {loading && (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Spinner size="md" />
          加载中…
        </p>
      )}

      {!loading && items.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2">
          {items.map((course) => (
            <li key={course.slug}>
              <Link
                href={`/public-courses/${course.slug}`}
                className="group flex min-h-48 flex-col rounded-xl border border-line bg-surface p-5 transition-[border-color,background-color,transform] hover:-translate-y-0.5 hover:border-primary hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 sm:p-6"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-primary-subtle font-mono text-sm font-semibold text-primary" aria-hidden="true">
                      {course.slug === "java-basics" ? "Java" : course.slug === "agent-learning" ? "AI" : "课"}
                    </span>
                    <h2 className="break-words text-lg font-semibold text-ink transition-colors group-hover:text-primary">{course.title}</h2>
                  </div>
                  {course.allow_generated_days ? (
                    <Badge tone="blue">可生成后续天</Badge>
                  ) : (
                    <Badge tone="neutral">既定 {course.total_days} 天</Badge>
                  )}
                </div>
                <p className="mt-5 text-sm leading-relaxed text-secondary">
                  {course.allow_generated_days
                    ? `既定 ${course.total_days} 天，之后可按需生成到 Day 25`
                    : `共 ${course.total_days} 天，满分过关`}
                </p>
                {course.source ? (
                  <p className="mt-2 text-xs leading-relaxed text-muted">{course.source}</p>
                ) : null}
                <div className="mt-auto flex items-center justify-between gap-3 border-t border-line pt-4 text-sm">
                  <span className="text-xs text-muted">按天学习 · 循序渐进</span>
                  <span className="shrink-0 font-medium text-primary">进入课程 <span aria-hidden="true" className="inline-block transition-transform group-hover:translate-x-0.5">→</span></span>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}

      {!loading && !error && items.length === 0 && (
        <div className="rounded-xl border border-line bg-surface px-6 py-14 text-center">
          <h2 className="font-kai text-2xl text-ink">暂时没有可打开的公开课</h2>
          <p className="mt-3 text-sm text-secondary">课程发布后会出现在这里，请稍后再来看看。</p>
          <Button variant="secondary" className="mt-6" onClick={retry}>重新加载</Button>
        </div>
      )}
    </div>
  );
}
