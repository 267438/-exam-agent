"use client";

/**
 * 首页仪表盘（CHG-030）：模块导航 + 学习概览。
 *
 * 此前 `/` 直接重定向到 `/ai-learning`，没有真正的首页；
 * 现在首页作为各模块的枢纽，并汇总关键进度指标（大模型学习进度、
 * 待复习数、自定义课程、错题总数）。各卡片点击即进入对应模块。
 *
 * 数据全部走同源 BFF（services/*），任一指标失败只影响该卡片，不拖垮整页。
 *
 * 骨架变化（CHG-032）：页内自带的顶栏已删除，用户名与登出由 AppShell 顶栏统一提供，
 * 本页因此只需要渲染欢迎语与模块卡片。
 *
 * CHG-037：在欢迎语与模块卡片之间加入「今日待办」（`TodayTodo`）。
 * 该区块自包含（自己调 `/api/today` 只读聚合），本页既有的 4 个请求**刻意保留不动**：
 * 卡片上的「薄弱点数」等指标来自另一条更重的链路，合并会把重活搬进聚合接口；
 * 且待办失败只影响自己，与「各自失败互不影响」的既有基线一致。
 */

import { useEffect, useState } from "react";
import Link from "next/link";

import { getDueReviews, getLearningProgress } from "@/services/aiLearningService";
import { listCourses } from "@/services/customCourseService";
import { getWrongQuestions } from "@/services/reviewService";
import { formatQuotaLine } from "@/lib/quota";
import { useAuth } from "@/components/layout/AuthContext";
import TodayTodo from "@/components/TodayTodo";
import { buttonClasses } from "@/components/ui/Button";
import { LearningProgress } from "@/types/aiLearning";
import { CustomCourseSummary } from "@/types/customCourse";

/** 单个指标卡片的加载态占位 */
function StatSkeleton() {
  return <span className="inline-block h-4 w-16 animate-pulse rounded bg-hover" />;
}

export default function HomeDashboard() {
  const { me } = useAuth();
  const [progress, setProgress] = useState<LearningProgress | null>(null);
  const [reviewDue, setReviewDue] = useState<number | null>(null);
  const [courses, setCourses] = useState<CustomCourseSummary[] | null>(null);
  const [wrongTotal, setWrongTotal] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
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
    <div className="space-y-8">
      {/* 欢迎语 + 今日概览 */}
      <section>
        <h1 className="text-2xl font-semibold text-ink">
          {me?.id ? `${me.id}，欢迎回来` : "欢迎回来"} 👋
        </h1>
        <p className="mt-1 text-sm text-secondary">
          {me && (
            <>
              本月额度 <strong className="font-medium text-ink">{formatQuotaLine(me)}</strong>
              {me.usage_month ? `（${me.usage_month}）` : ""}
              。{" "}
            </>
          )}
          {courses && activeCourses[0] ? (
            <>
              继续《{activeCourses[0].title}》Day {activeCourses[0].current_day}/
              {activeCourses[0].total_days}。
            </>
          ) : courses && courses.length === 0 ? (
            "给一个主题，生成大纲并按天学习。"
          ) : progress ? (
            <>
              大模型学习推进到{" "}
              <strong className="font-medium text-ink">Day {progress.current_day}</strong>
              ，已满分通过 {progress.max_unlocked_day}/{progress.total_days} 天
              {reviewDue !== null && reviewDue > 0 && (
                <>
                  ；有 <strong className="font-medium text-warning-strong">{reviewDue}</strong>{" "}
                  张知识卡到期待复习
                </>
              )}
              。
            </>
          ) : (
            "正在汇总你的学习进度…"
          )}
        </p>
      </section>

      {/* 今日待办（CHG-037）：把「今天该做什么」提到模块目录之前。
          自包含组件，自己走 /api/today 只读聚合，与下方卡片的 4 个请求互不影响。 */}
      <TodayTodo />

      {/* 模块卡片：课程是主路径，其余模块降为旁路 */}
      <section className="grid gap-4 sm:grid-cols-2">
        {/* 课程（主任务） */}
        <Link
          href={
            activeCourses[0]
              ? `/courses/${activeCourses[0].id}`
              : courses && courses.length === 0
                ? "/courses/new"
                : "/courses"
          }
          className="group rounded-lg border border-line bg-surface p-5 transition-colors hover:border-primary/40 sm:col-span-2"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-ink">课程</h2>
            <span className="text-xs text-muted transition-colors group-hover:text-primary">
              {activeCourses[0] ? "继续 →" : "进入 →"}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-secondary">给一个主题，生成大纲并按天学习</p>
          <div className="mt-4 text-sm text-secondary">
            {courses ? (
              courses.length === 0 ? (
                <div className="flex flex-wrap items-center gap-3">
                  <span>还没有课程。</span>
                  <span className={buttonClasses({ size: "sm" })}>用一个主题开课</span>
                </div>
              ) : (
                <>
                  <strong className="text-lg font-medium text-ink">{courses.length}</strong> 门课程
                  {activeCourses.length > 0 && (
                    <span className="ml-2 text-xs text-primary">
                      {activeCourses.length} 门学习中
                    </span>
                  )}
                  {activeCourses[0] && (
                    <p className="mt-1.5 truncate text-xs text-muted">
                      继续：{activeCourses[0].title}（Day {activeCourses[0].current_day}/
                      {activeCourses[0].total_days}）
                    </p>
                  )}
                </>
              )
            ) : (
              <StatSkeleton />
            )}
          </div>
        </Link>

        {/* 大模型学习（旁路） */}
        <Link
          href="/ai-learning"
          className="group rounded-lg border border-line bg-surface p-5 transition-colors hover:border-primary/40"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-ink">大模型学习</h2>
            <span className="text-xs text-muted transition-colors group-hover:text-primary">
              进入 →
            </span>
          </div>
          <p className="mt-0.5 text-xs text-secondary">
            25 天 Agent 进阶路线 · 小测门控 · 间隔复习
          </p>
          <div className="mt-4">
            {progress ? (
              <>
                <div className="mb-1 flex justify-between text-xs text-secondary">
                  <span>已通过 {progress.max_unlocked_day} 天</span>
                  <span>{learningPct}%</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-hover">
                  <div
                    className="h-full rounded-full bg-primary transition-all"
                    style={{ width: `${learningPct}%` }}
                  />
                </div>
                <div className="mt-2 flex gap-3 text-xs text-muted">
                  <span>待复习 {reviewDue ?? "…"}</span>
                  <span>薄弱点 {progress.weak_points.length}</span>
                </div>
              </>
            ) : (
              <StatSkeleton />
            )}
          </div>
        </Link>

        {/* 错题本 */}
        <Link
          href="/review"
          className="group rounded-lg border border-line bg-surface p-5 transition-colors hover:border-primary/40"
        >
          <div className="flex items-center justify-between">
            <span className="text-2xl">📝</span>
            <span className="text-xs text-muted transition-colors group-hover:text-primary">
              进入 →
            </span>
          </div>
          <h2 className="mt-2 text-base font-semibold text-ink">错题本</h2>
          <p className="mt-0.5 text-xs text-secondary">错题归档 · LLM 复盘分析 · 掌握度追踪</p>
          <div className="mt-4 text-sm text-secondary">
            {wrongTotal !== null ? (
              <>
                <strong className="text-lg font-medium text-ink">{wrongTotal}</strong> 条错题
              </>
            ) : (
              <StatSkeleton />
            )}
          </div>
        </Link>

        {/* 智能对话 */}
        <Link
          href="/chat"
          className="group rounded-lg border border-line bg-surface p-5 transition-colors hover:border-primary/40"
        >
          <div className="flex items-center justify-between">
            <span className="text-2xl">💬</span>
            <span className="text-xs text-muted transition-colors group-hover:text-primary">
              进入 →
            </span>
          </div>
          <h2 className="mt-2 text-base font-semibold text-ink">智能对话</h2>
          <p className="mt-0.5 text-xs text-secondary">
            行测 / 申论 / 错题复盘，流式作答
          </p>
          <div className="mt-4 text-xs text-muted">按模块切换辅导策略</div>
        </Link>
      </section>
    </div>
  );
}
