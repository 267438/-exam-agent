"use client";

/**
 * 自定义课程列表：卡片展示 title / 状态 / 进度，进入看板或删除。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import HomeLink from "@/components/HomeLink";
import LogoutButton from "@/components/LogoutButton";
import { deleteCourse, listCourses } from "@/services/customCourseService";
import { CustomCourseSummary } from "@/types/customCourse";

const STATUS_LABEL: Record<string, string> = {
  draft: "草稿",
  active: "学习中",
  completed: "已完成",
};

const STATUS_STYLE: Record<string, string> = {
  draft: "bg-amber-100 text-amber-700",
  active: "bg-blue-100 text-blue-700",
  completed: "bg-green-100 text-green-700",
};

export default function CourseList() {
  const [items, setItems] = useState<CustomCourseSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listCourses();
      setItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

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
    <div className="flex h-screen overflow-hidden bg-gray-50">
      {/* 左侧导航 */}
      <aside className="w-60 shrink-0 bg-white border-r border-gray-200 flex flex-col p-4 gap-3">
        <h1 className="text-lg font-bold text-gray-800">📚 自定义课程</h1>
        <p className="text-[11px] text-gray-500 leading-relaxed">
          给一个主题，生成大纲并按天学习；小测答对 2 题解锁下一天。
        </p>
        <nav className="flex flex-col gap-1.5 mt-1">
          <HomeLink />
          <Link
            href="/chat"
            className="px-3 py-1.5 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            💬 返回对话
          </Link>
          <Link
            href="/ai-learning"
            className="px-3 py-1.5 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            🧠 大模型学习
          </Link>
          <Link
            href="/review"
            className="px-3 py-1.5 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            📝 错题本
          </Link>
        </nav>
        <Link
          href="/courses/new"
          className="mt-2 px-3 py-2 text-sm text-center bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
        >
          + 新建课程
        </Link>
        <div className="mt-auto">
          <LogoutButton className="text-xs text-gray-500 hover:text-red-600 transition-colors" />
        </div>
      </aside>

      {/* 正文：唯一页面级滚动轴 */}
      <main className="flex-1 min-w-0 overflow-y-auto p-6">
        <div className="max-w-4xl mx-auto space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-gray-800">我的课程</h2>
            <button
              onClick={load}
              disabled={loading}
              className="text-xs px-3 py-1.5 border border-gray-300 rounded-lg text-gray-600 hover:bg-gray-50 disabled:opacity-50"
            >
              {loading ? "刷新中…" : "🔄 刷新"}
            </button>
          </div>

          {error && (
            <div className="flex items-start justify-between gap-2 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-4 py-3">
              <span>❌ {error}</span>
              <button onClick={() => setError(null)} className="shrink-0">
                ×
              </button>
            </div>
          )}

          {loading && items.length === 0 && (
            <p className="text-sm text-gray-400">加载中…</p>
          )}

          {!loading && items.length === 0 && (
            <div className="text-center py-16 text-gray-400">
              <p className="text-4xl mb-3">📭</p>
              <p className="text-sm mb-4">还没有自定义课程</p>
              <Link
                href="/courses/new"
                className="inline-block px-4 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
              >
                创建第一门课程
              </Link>
            </div>
          )}

          <div className="space-y-3">
            {items.map((course) => (
              <div
                key={course.id}
                className="bg-white rounded-xl border border-gray-200 p-4 hover:shadow-sm transition-shadow"
              >
                <div className="flex items-start gap-3">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <Link
                        href={`/courses/${course.id}`}
                        className="text-base font-medium text-gray-800 hover:text-blue-600 truncate"
                      >
                        {course.title || course.topic}
                      </Link>
                      <span
                        className={`shrink-0 text-[11px] px-1.5 py-0.5 rounded ${
                          STATUS_STYLE[course.status] ?? "bg-gray-100 text-gray-500"
                        }`}
                      >
                        {STATUS_LABEL[course.status] ?? course.status}
                      </span>
                    </div>
                    <p className="text-xs text-gray-500 mt-1 truncate">主题：{course.topic}</p>
                    <p className="text-xs text-gray-400 mt-1">
                      已通过 {course.passed_days} / {course.total_days} 天 · 当前 Day{" "}
                      {course.current_day}
                    </p>
                  </div>
                  <div className="flex gap-2 shrink-0">
                    <Link
                      href={`/courses/${course.id}`}
                      className="px-3 py-1 text-xs text-blue-600 border border-blue-200 rounded-lg hover:bg-blue-50"
                    >
                      进入
                    </Link>
                    <button
                      onClick={() => handleDelete(course.id, course.title || course.topic)}
                      disabled={deletingId === course.id}
                      className="px-3 py-1 text-xs text-red-600 border border-red-200 rounded-lg hover:bg-red-50 disabled:opacity-50"
                    >
                      {deletingId === course.id ? "删除中…" : "删除"}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </main>
    </div>
  );
}
