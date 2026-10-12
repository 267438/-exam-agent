"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import { listPublicCourses, type PublicCourseItem } from "@/services/aiLearningService";

export default function PublicCourseCatalog() {
  const [items, setItems] = useState<PublicCourseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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
  }, []);

  return (
    <div className="space-y-6">
      <PageHeader
        title="公开课"
        description="平台维护的既定课程，打开就能学。自建课请走「课程」。"
      />

      {error && <Banner tone="danger">{error}</Banner>}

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
                className="block rounded-xl border border-line bg-surface p-4 transition-colors hover:border-primary hover:bg-hover"
              >
                <div className="flex items-start justify-between gap-2">
                  <h2 className="text-base font-semibold text-ink">{course.title}</h2>
                  {course.allow_generated_days ? (
                    <Badge tone="blue">可生成后续天</Badge>
                  ) : (
                    <Badge tone="neutral">既定 {course.total_days} 天</Badge>
                  )}
                </div>
                <p className="mt-2 text-sm text-secondary">
                  {course.allow_generated_days
                    ? `既定 ${course.total_days} 天，之后可按需生成到 Day 25`
                    : `共 ${course.total_days} 天，满分过关`}
                </p>
                {course.source ? (
                  <p className="mt-1 text-xs text-muted">{course.source}</p>
                ) : null}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
