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
import HomeLink from "@/components/HomeLink";
import LogoutButton from "@/components/LogoutButton";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import GenerationReviewPanel, {
  reviewErrorMessage,
} from "@/components/generation-review/GenerationReviewPanel";
import {
  getCourse,
  getLessonAiReview,
  reviewLesson,
  reviseLesson,
} from "@/services/customCourseService";
import { ApiError } from "@/services/http";
import { CustomCourseDetail } from "@/types/customCourse";
import { LessonAiReviewResponse } from "@/types/generationReview";

const STATUS_LABEL: Record<string, string> = {
  draft: "草稿",
  active: "学习中",
  completed: "已完成",
};

/** 404 轮询间隔（毫秒）。 */
const LESSON_POLL_INTERVAL_MS = 3_000;
/** 404 轮询次数上限（≈120 秒），覆盖讲义同步生成的最长耗时。 */
const LESSON_POLL_MAX_ATTEMPTS = 40;

/**
 * 讲义「内容质检」区块（CHG-026）——**独立于** `LessonPanel`。
 *
 * ★ 审查结论不并入 `GET .../lessons/{day}`：那条 GET 的契约是学习视图、
 * 小测无答案（已有单测锁定），而审查意见可能直接点出答案。
 * 因此这里另走 `GET .../lessons/{day}/ai-review`，并在切 Day 时重拉——
 * 结论是按天挂在讲义行上的，不重拉会串天。
 *
 * ★ **必须与 `LessonPanel` 的同步生成配合**：本区块与 LessonPanel 并行挂载，
 * 而 LessonPanel 的 `GET lessons` 会**同步生成**讲义（10–40 秒）。
 * 首次打开某一天时，讲义行可能还没落库 → 本接口 404。若就此停在
 * 「暂无内容可质检」，用户在这一天生成完之后看到的仍是过期提示
 * （而且不会自己恢复）。因此 404 时做**有界轮询**，等讲义行出现即停止。
 */
function LessonReviewSection({
  courseId,
  day,
  onChanged,
}: {
  courseId: number;
  day: number;
  /** 讲义被修订重写后宿主需刷新讲义/小测面板（修订会重置该天小测） */
  onChanged?: () => void | Promise<void>;
}) {
  const [data, setData] = useState<LessonAiReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  /** 该天还没有讲义行（后端 404）：不是错误，只是讲义尚未就绪 */
  const [missing, setMissing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  /** 按审查意见修订：与审查同样独立于宿主的 loading，失败只影响本区块 */
  const [reviseBusy, setReviseBusy] = useState(false);
  const [reviseError, setReviseError] = useState<string | null>(null);
  /** 404 轮询计数（用 state 而非 ref，否则定时器不会续上） */
  const [pollTick, setPollTick] = useState(0);

  const load = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setLoadError(null);
      try {
        setData(await getLessonAiReview(courseId, day));
        setMissing(false);
      } catch (err) {
        setData(null);
        if (err instanceof ApiError && err.status === 404) {
          setMissing(true);
        } else {
          setMissing(false);
          setLoadError(err instanceof Error ? err.message : "获取审查结论失败");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [courseId, day],
  );

  // 切 Day 时重置轮询计数并重拉
  useEffect(() => {
    setPollTick(0);
    void load();
  }, [load]);

  // 讲义行还没落库（LessonPanel 正在同步生成）→ 静默轮询，等它出现
  useEffect(() => {
    if (!missing || pollTick >= LESSON_POLL_MAX_ATTEMPTS) return;
    const timer = setTimeout(() => {
      setPollTick((n) => n + 1);
      void load(true);
    }, LESSON_POLL_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [missing, pollTick, load]);

  /** 触发审查后重新拉取：结论落在后端，本地没有可合并的副本。 */
  const handleReview = async () => {
    setReviewBusy(true);
    setReviewError(null);
    try {
      await reviewLesson(courseId, day);
      await load(true);
    } catch (err) {
      setReviewError(reviewErrorMessage(err));
    } finally {
      setReviewBusy(false);
    }
  };

  /**
   * 按审查意见修订讲义（CHG-027）。
   *
   * 成功后旧审查结论清空，先静默重拉审查结论（不闪 loading）；
   * 再通知宿主刷新讲义与小测面板——讲义被重写、该天小测被重置，
   * 两个面板本地都没有可合并的副本，必须整体重挂拉新。
   */
  const handleRevise = async () => {
    setReviseBusy(true);
    setReviseError(null);
    try {
      await reviseLesson(courseId, day);
      await load(true);
      await onChanged?.();
    } catch (err) {
      setReviseError(reviewErrorMessage(err));
    } finally {
      setReviseBusy(false);
    }
  };

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <h2 className="text-lg font-semibold text-gray-800">🔍 内容质检</h2>
      <p className="text-xs text-gray-500 mt-1 mb-3">
        由另一家模型审查本日讲义与小测；结论仅供参考，不影响讲义内容，也不影响小测判分与解锁。
      </p>

      {loading ? (
        <p className="text-xs text-gray-400">加载中…</p>
      ) : missing ? (
        <p className="text-xs text-gray-400">
          Day {day} 的讲义尚未就绪——上方「讲义」正在生成时，这里会自动刷新。
          <button onClick={() => void load()} className="ml-2 underline">
            立即刷新
          </button>
        </p>
      ) : loadError ? (
        <p className="text-xs text-red-600">
          ⚠️ {loadError}
          <button onClick={() => void load()} className="ml-2 underline">
            重试
          </button>
        </p>
      ) : (
        <GenerationReviewPanel
          // 换天时重建面板：`showCorrectness`（正确性折叠）是组件内部状态，
          // 不换 key 会把上一天的展开状态带到新的一天。
          key={`${courseId}-${day}`}
          review={data?.review ?? null}
          reviewedAt={data?.reviewed_at ?? ""}
          model={data?.model ?? ""}
          configured={data?.ai_review_available ?? false}
          configuredModelName={data?.ai_review_model_name ?? ""}
          onReview={handleReview}
          loading={reviewBusy}
          error={reviewError}
          onRevise={handleRevise}
          revising={reviseBusy}
          reviseError={reviseError}
          failHint="可按审查意见修订（会重写讲义并重置该天小测），或人工核对后再作答。"
          collapseCorrectness
        />
      )}
    </section>
  );
}

export default function CourseBoard({ courseId }: { courseId: number }) {
  const [detail, setDetail] = useState<CustomCourseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState(1);
  const [coachOpen, setCoachOpen] = useState(true);
  /** 讲义被修订重写后自增，强制重挂 LessonPanel / QuizPanel 拉新内容 */
  const [contentRev, setContentRev] = useState(0);
  /**
   * 阅读门禁状态表（CHG-030，按 Day 索引）：由 LessonPanel 上报，
   * QuizPanel 据此在「读满时长 + 滑到底部」前隐藏题目。
   */
  const [gateMap, setGateMap] = useState<Record<number, ReadingGateState>>({});

  /** LessonPanel 上报门禁状态；字段全同时跳过，避免每秒一次的无效扩散渲染 */
  const handleGateUpdate = useCallback((day: number, gate: ReadingGateState) => {
    setGateMap((prev) => {
      const cur = prev[day];
      if (
        cur &&
        cur.requiredSeconds === gate.requiredSeconds &&
        cur.dwellSeconds === gate.dwellSeconds &&
        cur.dwellDone === gate.dwellDone &&
        cur.scrollProgress === gate.scrollProgress &&
        cur.reachedBottom === gate.reachedBottom &&
        cur.unlocked === gate.unlocked
      ) {
        return prev;
      }
      return { ...prev, [day]: gate };
    });
  }, []);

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
              <div className="flex items-center gap-3">
                <Link href="/courses" className="text-[11px] text-gray-400 hover:text-gray-600">
                  ← 课程列表
                </Link>
                <Link href="/" className="text-[11px] text-gray-400 hover:text-gray-600">
                  🏠 首页
                </Link>
              </div>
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
            <HomeLink variant="icon" />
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
              {/* 兄弟 key 必须唯一：不能都写成 key={contentRev}（初始 0 会撞）。 */}
              <LessonPanel
                key={`lesson-${contentRev}`}
                courseId={courseId}
                day={selectedDay}
                maxUnlockedDay={detail.max_unlocked_day}
                onGateUpdate={handleGateUpdate}
              />
              {/* 内容质检：夹在讲义与小测之间，避免与「学习 → 练习」的主路径混淆 */}
              <LessonReviewSection
                courseId={courseId}
                day={selectedDay}
                onChanged={async () => {
                  // 修订成功后：详情（小测进度等）与小测/讲义面板都要拉新
                  await load();
                  setContentRev((n) => n + 1);
                }}
              />
              <QuizPanel
                key={`quiz-${contentRev}`}
                courseId={courseId}
                day={selectedDay}
                onSubmitted={load}
                onPassed={handlePassed}
                maxUnlockedDay={detail.max_unlocked_day}
                gateMap={gateMap}
              />
            </>
          )}
        </div>
      </main>
    </div>
  );
}
