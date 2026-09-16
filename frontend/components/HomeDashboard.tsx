"use client";

/**
 * 首页仪表盘（CHG-030）：模块导航 + 学习概览。
 *
 * 此前 `/` 直接重定向到 `/ai-learning`，没有真正的首页；
 * 现在首页作为各模块的枢纽，并汇总关键进度指标（大模型学习进度、
 * 待复习数、自定义课程、错题总数）。各卡片点击即进入对应模块。
 *
 * 数据全部走同源 BFF（services/*），任一指标失败只影响该卡片，不拖垮整页。
 */

import { useEffect, useState } from "react";
import Link from "next/link";

import LogoutButton from "@/components/LogoutButton";
import { getDueReviews, getLearningProgress } from "@/services/aiLearningService";
import { listCourses } from "@/services/customCourseService";
import { getWrongQuestions } from "@/services/reviewService";
import { LearningProgress } from "@/types/aiLearning";
import { CustomCourseSummary } from "@/types/customCourse";

/** 单个指标卡片的加载态占位 */
function StatSkeleton() {
  return <span className="inline-block h-4 w-16 animate-pulse rounded bg-gray-200" />;
}

export default function HomeDashboard() {
  const [username, setUsername] = useState("");
  const [progress, setProgress] = useState<LearningProgress | null>(null);
  const [reviewDue, setReviewDue] = useState<number | null>(null);
  const [courses, setCourses] = useState<CustomCourseSummary[] | null>(null);
  const [wrongTotal, setWrongTotal] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/me")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data?.id) setUsername(String(data.id));
      })
      .catch(() => {});
    getLearningProgress()
      .then((p) => !cancelled && setProgress(p))
      .catch(() => {});
    getDueReviews()
      .then((d) => !cancelled && setReviewDue(d.count))
      .catch(() => {});
    listCourses()
      .then((c) => !cancelled && setCourses(c.items))
      .catch(() => {});
    getWrongQuestions({ page: 1, page_size: 1 })
      .then((r) => !cancelled && setWrongTotal(r.total))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const learningPct = progress
    ? Math.round((progress.max_unlocked_day / progress.total_days) * 100)
    : 0;
  const activeCourses = courses?.filter((c) => c.status === "active") ?? [];

  return (
    <div className="min-h-screen bg-gray-50">
      {/* 顶栏 */}
      <header className="bg-white border-b border-gray-200">
        <div className="max-w-5xl mx-auto px-6 py-4 flex items-center gap-3">
          <h1 className="text-lg font-bold text-gray-800">📚 考公 Agent</h1>
          <span className="text-xs text-gray-400">智能备考辅导系统</span>
          <div className="ml-auto flex items-center gap-3">
            {username && (
              <span className="text-xs text-gray-500" title={`当前登录用户：${username}`}>
                👤 {username}
              </span>
            )}
            <LogoutButton />
          </div>
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-6 py-8 space-y-8">
        {/* 欢迎语 + 今日概览 */}
        <section>
          <h2 className="text-2xl font-bold text-gray-800">
            {username ? `${username}，欢迎回来` : "欢迎回来"} 👋
          </h2>
          <p className="mt-1 text-sm text-gray-500">
            {progress ? (
              <>
                大模型学习推进到{" "}
                <strong className="text-gray-700">Day {progress.current_day}</strong>
                ，已满分通过 {progress.max_unlocked_day}/{progress.total_days} 天
                {reviewDue !== null && reviewDue > 0 && (
                  <>
                    ；有 <strong className="text-amber-600">{reviewDue}</strong> 张知识卡到期待复习
                  </>
                )}
                。
              </>
            ) : (
              "正在汇总你的学习进度…"
            )}
          </p>
        </section>

        {/* 模块卡片 */}
        <section className="grid gap-4 sm:grid-cols-2">
          {/* 大模型学习 */}
          <Link
            href="/ai-learning"
            className="group rounded-xl border border-gray-200 bg-white p-5 hover:border-blue-300 hover:shadow-md transition-all"
          >
            <div className="flex items-center justify-between">
              <span className="text-2xl">🧠</span>
              <span className="text-xs text-gray-400 group-hover:text-blue-500 transition-colors">
                进入 →
              </span>
            </div>
            <h3 className="mt-2 text-base font-semibold text-gray-800">大模型学习</h3>
            <p className="mt-0.5 text-xs text-gray-500">25 天 Agent 进阶路线 · 小测门控 · 间隔复习</p>
            <div className="mt-4">
              {progress ? (
                <>
                  <div className="flex justify-between text-[11px] text-gray-500 mb-1">
                    <span>已通过 {progress.max_unlocked_day} 天</span>
                    <span>{learningPct}%</span>
                  </div>
                  <div className="h-2 rounded-full bg-gray-100 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-blue-500 transition-all"
                      style={{ width: `${learningPct}%` }}
                    />
                  </div>
                  <div className="mt-2 flex gap-3 text-[11px] text-gray-500">
                    <span>⏰ 待复习 {reviewDue ?? "…"}</span>
                    <span>⚠️ 薄弱点 {progress.weak_points.length}</span>
                  </div>
                </>
              ) : (
                <StatSkeleton />
              )}
            </div>
          </Link>

          {/* 自定义课程 */}
          <Link
            href="/courses"
            className="group rounded-xl border border-gray-200 bg-white p-5 hover:border-blue-300 hover:shadow-md transition-all"
          >
            <div className="flex items-center justify-between">
              <span className="text-2xl">🎓</span>
              <span className="text-xs text-gray-400 group-hover:text-blue-500 transition-colors">
                进入 →
              </span>
            </div>
            <h3 className="mt-2 text-base font-semibold text-gray-800">自定义课程</h3>
            <p className="mt-0.5 text-xs text-gray-500">给一个主题，生成大纲并按天学习</p>
            <div className="mt-4 text-sm text-gray-600">
              {courses ? (
                <>
                  <strong className="text-lg text-gray-800">{courses.length}</strong> 门课程
                  {activeCourses.length > 0 && (
                    <span className="ml-2 text-xs text-blue-600">
                      {activeCourses.length} 门学习中
                    </span>
                  )}
                  {activeCourses[0] && (
                    <p className="mt-1.5 text-[11px] text-gray-400 truncate">
                      继续：{activeCourses[0].title}（Day {activeCourses[0].current_day}/
                      {activeCourses[0].total_days}）
                    </p>
                  )}
                </>
              ) : (
                <StatSkeleton />
              )}
            </div>
          </Link>

          {/* 错题本 */}
          <Link
            href="/review"
            className="group rounded-xl border border-gray-200 bg-white p-5 hover:border-blue-300 hover:shadow-md transition-all"
          >
            <div className="flex items-center justify-between">
              <span className="text-2xl">📝</span>
              <span className="text-xs text-gray-400 group-hover:text-blue-500 transition-colors">
                进入 →
              </span>
            </div>
            <h3 className="mt-2 text-base font-semibold text-gray-800">错题本</h3>
            <p className="mt-0.5 text-xs text-gray-500">错题归档 · LLM 复盘分析 · 掌握度追踪</p>
            <div className="mt-4 text-sm text-gray-600">
              {wrongTotal !== null ? (
                <>
                  <strong className="text-lg text-gray-800">{wrongTotal}</strong> 条错题
                </>
              ) : (
                <StatSkeleton />
              )}
            </div>
          </Link>

          {/* 智能对话 */}
          <Link
            href="/chat"
            className="group rounded-xl border border-gray-200 bg-white p-5 hover:border-blue-300 hover:shadow-md transition-all"
          >
            <div className="flex items-center justify-between">
              <span className="text-2xl">💬</span>
              <span className="text-xs text-gray-400 group-hover:text-blue-500 transition-colors">
                进入 →
              </span>
            </div>
            <h3 className="mt-2 text-base font-semibold text-gray-800">智能对话</h3>
            <p className="mt-0.5 text-xs text-gray-500">行测 / 申论 / 学习计划 / 错题复盘，流式作答</p>
            <div className="mt-4 text-[11px] text-gray-400">
              支持按备考阶段与模块切换辅导策略
            </div>
          </Link>
        </section>
      </main>
    </div>
  );
}
