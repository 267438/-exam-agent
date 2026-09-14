"use client";

/**
 * 自定义课程看板。
 *
 * 布局遵守 ADR D17 / CHG-009：根容器 `flex h-screen overflow-hidden`，
 * 左侧栏常驻（大纲导航 + 教练提问），`main` 是唯一页面级 `overflow-y-auto`。
 *
 * - status=draft：只渲染草稿大纲预览（确认 / 重新生成）。
 * - active|completed：左侧大纲导航 + 提问，右侧讲义 + 小测。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import AskPanel from "@/components/custom-course/AskPanel";
import DraftOutline from "@/components/custom-course/DraftOutline";
import LessonPanel from "@/components/custom-course/LessonPanel";
import OutlineNav from "@/components/custom-course/OutlineNav";
import QuizPanel from "@/components/custom-course/QuizPanel";
import LogoutButton from "@/components/LogoutButton";
import { getCourse } from "@/services/customCourseService";
import { CustomCourseDetail } from "@/types/customCourse";

const STATUS_LABEL: Record<string, string> = {
  draft: "草稿",
  active: "学习中",
  completed: "已完成",
};

export default function CourseBoard({ courseId }: { courseId: number }) {
  const [detail, setDetail] = useState<CustomCourseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState(1);
  const [coachOpen, setCoachOpen] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const d = await getCourse(courseId);
      setDetail(d);
      setSelectedDay((prev) => {
        if (prev < 1 || prev > d.current_day) return d.current_day;
        return prev;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [courseId]);

  useEffect(() => {
    load();
  }, [load]);

  /** 小测通过后：刷新详情并把选中的天推进到新解锁的 Day。 */
  const handlePassed = useCallback(
    async (nextDay: number) => {
      await load();
      setSelectedDay(nextDay);
    },
    [load],
  );

  if (loading && !detail) {
    return (
      <div className="flex items-center justify-center h-screen text-gray-400 text-sm">
        加载中…
      </div>
    );
  }

  if (error && !detail) {
    return (
      <div className="flex flex-col items-center justify-center h-screen gap-3">
        <p className="text-sm text-red-600">❌ {error}</p>
        <Link href="/courses" className="text-sm text-blue-600 hover:underline">
          返回课程列表
        </Link>
      </div>
    );
  }

  if (!detail) return null;

  return (
    <div className="flex h-screen overflow-hidden bg-gray-50">
      {/* 左侧常驻栏 */}
      <aside
        className={`shrink-0 flex flex-col bg-white border-r border-gray-200 transition-[width] duration-200 ${
          coachOpen ? "w-[300px] 2xl:w-[340px]" : "w-12"
        }`}
      >
        {coachOpen ? (
          <>
            <div className="px-4 pt-4 pb-3 shrink-0">
              <Link href="/courses" className="text-[11px] text-gray-400 hover:text-gray-600">
                ← 课程列表
              </Link>
              <h1 className="text-base font-bold text-gray-800 leading-tight mt-1">
                {detail.title}
              </h1>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-1 text-[11px] text-gray-500">
                <span
                  className={`px-1.5 py-0.5 rounded ${
                    detail.status === "completed"
                      ? "bg-green-100 text-green-700"
                      : detail.status === "active"
                        ? "bg-blue-100 text-blue-700"
                        : "bg-amber-100 text-amber-700"
                  }`}
                >
                  {STATUS_LABEL[detail.status] ?? detail.status}
                </span>
                <span>通过 {detail.passed_days}/{detail.total_days}</span>
                <span>当前 Day {detail.current_day}</span>
              </div>
              <p className="text-[11px] text-gray-400 mt-1">
                主题：{detail.topic}
                {detail.assumptions.length > 0 && " · 含模型假设"}
              </p>
              <div className="mt-2">
                <LogoutButton />
              </div>
            </div>

            {detail.status !== "draft" && (
              <div className="flex-1 min-h-0 overflow-hidden border-t border-gray-200 flex flex-col">
                <OutlineNav
                  days={detail.days}
                  selectedDay={selectedDay}
                  onSelect={setSelectedDay}
                />
                <div className="flex-1 min-h-0 border-t border-gray-200">
                  <AskPanel courseId={courseId} onCollapse={() => setCoachOpen(false)} />
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="flex flex-col items-center gap-1 py-3">
            <button
              onClick={() => setCoachOpen(true)}
              title="展开侧栏"
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100"
            >
              »
            </button>
            <Link
              href="/courses"
              title="课程列表"
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100"
            >
              📚
            </Link>
          </div>
        )}
      </aside>

      {/* 正文：唯一页面级滚动轴 */}
      <main className="flex-1 min-w-0 overflow-y-auto p-6">
        <div className="max-w-4xl mx-auto space-y-5">
          {error && (
            <div className="flex items-start justify-between gap-2 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-4 py-3">
              <span>❌ {error}</span>
              <button onClick={() => setError(null)} className="shrink-0">
                ×
              </button>
            </div>
          )}

          {detail.status === "draft" ? (
            <DraftOutline detail={detail} onChanged={load} />
          ) : (
            <>
              <LessonPanel courseId={courseId} day={selectedDay} />
              <QuizPanel
                courseId={courseId}
                day={selectedDay}
                onSubmitted={load}
                onPassed={handlePassed}
              />
            </>
          )}
        </div>
      </main>
    </div>
  );
}
