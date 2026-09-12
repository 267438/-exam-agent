"use client";

/**
 * 讲义面板：按天读取（首次触发同步生成，可能 10–40s）。
 *
 * 复用平台课的 MarkdownView；不改其解析行为。
 */

import { useEffect, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import { getLesson } from "@/services/customCourseService";
import { CourseLesson } from "@/types/customCourse";

export default function LessonPanel({
  courseId,
  day,
}: {
  courseId: number;
  day: number;
}) {
  const [lesson, setLesson] = useState<CourseLesson | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setLesson(null);
    getLesson(courseId, day)
      .then((data) => {
        if (!cancelled) setLesson(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "获取讲义失败");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [courseId, day]);

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-baseline justify-between mb-3">
        <h2 className="text-lg font-semibold text-gray-800">
          📖 Day {day} 讲义{lesson?.day_title ? ` · ${lesson.day_title}` : ""}
        </h2>
      </div>

      {loading && (
        <p className="text-sm text-gray-400 py-6 text-center">正在生成当天讲义，请稍候…</p>
      )}

      {error && (
        <div className="text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          ❌ {error}
        </div>
      )}

      {!loading && lesson && (
        <>
          {lesson.knowledge_points.length > 0 && (
            <div className="mb-4 flex flex-wrap gap-1.5">
              {lesson.knowledge_points.map((k, i) => (
                <span
                  key={i}
                  className="text-[11px] px-2 py-0.5 rounded-full bg-blue-50 text-blue-600 border border-blue-200"
                >
                  {k}
                </span>
              ))}
            </div>
          )}
          <MarkdownView content={lesson.lesson_markdown} />
          <p className="mt-4 text-xs text-gray-400">
            读完后请在下方「📝 小测」完成练习 — 答对 2 题即可进入下一天。
          </p>
        </>
      )}
    </section>
  );
}
