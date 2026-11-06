"use client";

/**
 * 自定义课程看板。
 *
 * 布局遵守 ADR D17 / CHG-009：根容器 `flex h-full overflow-hidden`，
 * 左侧栏常驻（大纲导航 + 教练提问），`main` 是唯一页面级 `overflow-y-auto`。
 * 根容器高度由 AppShell 的 immersive 模式给出（CHG-032：由 `h-screen` 改为 `h-full`）。
 *
 * - status=draft：只渲染草稿大纲预览（确认 / 重新生成）。
 * - active|completed：左侧大纲导航 + 提问，右侧按讲义 / 小测 / 到期回忆切换。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";

import AskPanel from "@/components/custom-course/AskPanel";
import DraftOutline from "@/components/custom-course/DraftOutline";
import LessonPanel from "@/components/custom-course/LessonPanel";
import OutlineNav from "@/components/custom-course/OutlineNav";
import QuizPanel from "@/components/custom-course/QuizPanel";
import RecallDueList from "@/components/custom-course/RecallDueList";
import StudyTabs from "@/components/learning/StudyTabs";
import CourseProgress from "@/components/learning/CourseProgress";
import ResizableLearningSidebar from "@/components/learning/ResizableLearningSidebar";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { useElapsedSeconds } from "@/hooks/useElapsedSeconds";
import { formatElapsed } from "@/lib/formatElapsed";
import { customReadingGateKey } from "@/lib/readingGate";
import { markGateUnlocked } from "@/lib/readingGateStorage";
import GenerationReviewPanel, {
  reviewErrorMessage,
} from "@/components/generation-review/GenerationReviewPanel";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import BoardDrawer from "@/components/ui/BoardDrawer";
import Button, { buttonClasses } from "@/components/ui/Button";
import Spinner from "@/components/ui/Spinner";
import {
  getCourse,
  getLessonAiReview,
  regenerateOutline,
  reviewLesson,
  reviseLesson,
} from "@/services/customCourseService";
import { ApiError } from "@/services/http";
import { CustomCourseDetail } from "@/types/customCourse";
import { LessonAiReviewResponse } from "@/types/generationReview";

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

/** 大纲 / 讲义后台生成轮询（与后端 GENERATING_TIMEOUT_SECONDS=300 对齐） */
const OUTLINE_POLL_INTERVAL_MS = 2_500;
const OUTLINE_POLL_TIMEOUT_MS = 300_000;

/** 404 轮询间隔（毫秒）。 */
const LESSON_POLL_INTERVAL_MS = 3_000;
/** 404 轮询次数上限（≈300 秒），覆盖讲义后台生成的最长耗时。 */
const LESSON_POLL_MAX_ATTEMPTS = 100;

/**
 * 讲义「内容质检」区块（CHG-026）——**独立于** `LessonPanel`。
 *
 * ★ 审查结论不并入 `GET .../lessons/{day}`：那条 GET 的契约是学习视图、
 * 小测无答案（已有单测锁定），而审查意见可能直接点出答案。
 * 因此这里另走 `GET .../lessons/{day}/ai-review`，并在切 Day 时重拉——
 * 结论是按天挂在讲义行上的，不重拉会串天。
 *
 * ★ **必须与 `LessonPanel` 的后台生成配合**：本区块与 LessonPanel 并行挂载。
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
  const [reviewOpen, setReviewOpen] = useState(false);

  const load = useCallback(
    async (silent = false) => {
      try {
        setData(await getLessonAiReview(courseId, day));
        setMissing(false);
        setLoadError(null);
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

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const next = await getLessonAiReview(courseId, day);
        if (cancelled) return;
        setData(next);
        setMissing(false);
        setLoadError(null);
      } catch (err) {
        if (cancelled) return;
        setData(null);
        if (err instanceof ApiError && err.status === 404) {
          setMissing(true);
        } else {
          setMissing(false);
          setLoadError(err instanceof Error ? err.message : "获取审查结论失败");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [courseId, day]);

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
    <section className="rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold text-ink">内容质检</h2>
        <Button
          variant="ghost"
          size="sm"
          type="button"
          onClick={() => setReviewOpen((open) => !open)}
        >
          {reviewOpen ? "收起" : data?.reviewed_at ? "查看结论" : "检查讲义质量"}
        </Button>
      </div>
      <p className="mt-1 text-xs text-secondary">
        可选。结论仅供参考，不影响讲义内容，也不影响小测判分与解锁。
      </p>

      {reviewOpen && (
        <div className="mt-3">
      {loading ? (
        <p className="text-xs text-muted">加载中…</p>
      ) : missing ? (
        <p className="text-xs text-muted">
          Day {day} 的讲义尚未就绪——上方「讲义」正在生成时，这里会自动刷新。
          <button onClick={() => void load()} className="ml-2 text-primary hover:underline">
            立即刷新
          </button>
        </p>
      ) : loadError ? (
        <p className="text-xs text-danger">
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
          failHint="可按审查意见修订，或点讲义区「重新生成本日讲义」（都会重置该天小测）。"
          collapseCorrectness
        />
      )}
        </div>
      )}
    </section>
  );
}

export default function CourseBoard({ courseId }: { courseId: number }) {
  const [detail, setDetail] = useState<CustomCourseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState(0);
  const [tab, setTab] = useState<"lesson" | "quiz" | "review">("lesson");
  const mainRef = useRef<HTMLDivElement>(null);
  const changeTab = (next: typeof tab) => { setTab(next); mainRef.current?.scrollTo({ top: 0 }); };
  const selectDay = (day: number) => { setSelectedDay(day); changeTab("lesson"); };
  const [coachOpen, setCoachOpen] = useState(true);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [coachDrawerOpen, setCoachDrawerOpen] = useState(false);
  const outlineBtnRef = useRef<HTMLButtonElement>(null);
  const coachBtnRef = useRef<HTMLButtonElement>(null);
  /** 讲义被修订重写后自增，强制重挂 LessonPanel / QuizPanel 拉新内容 */
  const [contentRev, setContentRev] = useState(0);
  /** 交卷后重挂到期复习列表（答对会改召回行） */
  const [recallRev, setRecallRev] = useState(0);
  /**
   * 阅读门禁状态表（CHG-030，按 Day 索引）：由 LessonPanel 上报，
   * QuizPanel 据此在「读满时长 + 滑到底部」前隐藏题目。
   */
  const [gateMap, setGateMap] = useState<Record<number, ReadingGateState>>({});
  const outlineElapsed = useElapsedSeconds(detail?.status === "generating");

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

  /**
   * 小测面板的「我已读完」跳过（CHG-047）。两件事都必要：
   * ① 写盘——刷新 / 重开浏览器后仍解锁，并通过 `subscribeGateChange`
   *    通知讲义侧 hook 立即重读，从而同步显示为已解锁；
   * ② 乐观补 `gateMap`——小测天与讲义天可能不同（各有 Day 选择器），
   *    那一天没有 hook 在跑，不补就会永久锁死。
   */
  const handleGateSkip = useCallback(
    (day: number) => {
      markGateUnlocked(customReadingGateKey(courseId, day));
      setGateMap((prev) => ({
        ...prev,
        [day]: prev[day]
          ? { ...prev[day], unlocked: true, dwellDone: true, reachedBottom: true }
          : {
              requiredSeconds: 0,
              dwellSeconds: 0,
              dwellDone: true,
              scrollProgress: 1,
              reachedBottom: true,
              unlocked: true,
            },
      }));
    },
    [courseId],
  );

  const load = useCallback(async () => {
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
    let cancelled = false;
    void (async () => {
      try {
        const d = await getCourse(courseId);
        if (cancelled) return;
        setDetail(d);
        setError(null);
        setSelectedDay((prev) => {
          if (prev < 1 || prev > d.current_day) return d.current_day;
          return prev;
        });
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [courseId]);

  // 大纲后台生成：静默轮询详情，直到 draft / failed 或超时
  useEffect(() => {
    if (detail?.status !== "generating") return;
    const startedAt = Date.now();
    const timer = setInterval(() => {
      if (Date.now() - startedAt > OUTLINE_POLL_TIMEOUT_MS) {
        clearInterval(timer);
        return;
      }
      void getCourse(courseId)
        .then((d) => {
          setDetail(d);
        })
        .catch(() => {
          /* 轮询失败不打断页面 */
        });
    }, OUTLINE_POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [detail?.status, courseId]);

  /** 小测通过后：刷新详情并把选中的天推进到新解锁的 Day。 */
  const handlePassed = useCallback(
    async (nextDay: number) => {
      await load();
      setSelectedDay(nextDay);
      setTab("lesson");
      mainRef.current?.scrollTo({ top: 0 });
    },
    [load],
  );

  if (loading && !detail) {
    return (
      <div className="flex h-full w-full items-center justify-center gap-2 text-sm text-muted">
        <Spinner size="md" />
        加载中…
      </div>
    );
  }

  if (error && !detail) {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center gap-4">
        <Banner tone="danger">{error}</Banner>
        <Link href="/courses" className={buttonClasses({ variant: "secondary", size: "sm" })}>
          返回课程列表
        </Link>
      </div>
    );
  }

  if (!detail) return null;

  const showLearningNav =
    detail.status !== "draft" &&
    detail.status !== "generating" &&
    detail.status !== "failed";
  const drawerOpen = outlineOpen || coachDrawerOpen;

  return (
    <div className="bg-board flex h-full w-full overflow-hidden">
      <ResizableLearningSidebar
        collapsed={!coachOpen}
        collapsedContent={<div className="flex flex-col items-center gap-1 py-3">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setCoachOpen(true)}
              title="展开侧栏"
              aria-label="展开侧栏"
            >
              »
            </Button>
            <div className="my-1 w-6 border-t border-line" />
            <Link
              href="/courses"
              title="课程列表"
              className="flex h-8 w-8 items-center justify-center rounded-md text-muted transition-colors hover:bg-hover"
            >
              📚
            </Link>
          </div>}
        header={<div className="shrink-0 px-4 pt-4 pb-3">
              <div className="flex items-center gap-3">
                <Link
                  href="/courses"
                  className="text-xs text-muted transition-colors hover:text-secondary"
                >
                  ← 课程列表
                </Link>
              </div>
              <h2 className="mt-2 font-kai text-2xl leading-tight text-ink">
                {detail.title}
              </h2>
              <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-secondary">
                <Badge tone={STATUS_TONES[detail.status] ?? "neutral"}>
                  {STATUS_LABEL[detail.status] ?? detail.status}
                </Badge>
                <span>
                  通过 {detail.passed_days}/{detail.total_days}
                </span>
                <span>当前 Day {detail.current_day}</span>
              </div>
              <p className="mt-1 text-xs text-muted">
                主题：{detail.topic}
                {detail.assumptions.length > 0 && " · 含模型假设"}
              </p>
              <CourseProgress passed={detail.passed_days} total={detail.total_days} />
            </div>}
        outline={showLearningNav && <OutlineNav days={detail.days} selectedDay={selectedDay} onSelect={selectDay} className="h-full space-y-1 overflow-y-auto px-3 py-3" />}
        coach={showLearningNav && <AskPanel courseId={courseId} onCollapse={() => setCoachOpen(false)} />}
      />

      {/* 正文：唯一页面级滚动轴；抽屉打开时锁滚动 */}
      <div
        ref={mainRef}
        className={`min-w-0 flex-1 bg-surface px-4 py-6 sm:px-7 lg:px-9 ${drawerOpen ? "overflow-hidden" : "overflow-y-auto"}`}
      >
        <div className="mx-auto max-w-4xl space-y-5">
          <div className="space-y-3 lg:hidden">
            <Link
              href="/courses"
              className="text-xs text-muted transition-colors hover:text-secondary"
            >
              ← 课程列表
            </Link>
            <h2 className="font-kai text-xl text-ink">{detail.title}</h2>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-secondary">
              <Badge tone={STATUS_TONES[detail.status] ?? "neutral"}>
                {STATUS_LABEL[detail.status] ?? detail.status}
              </Badge>
              <span>
                通过 {detail.passed_days}/{detail.total_days}
              </span>
              <span>当前 Day {detail.current_day}</span>
            </div>
            {showLearningNav && (
              <div className="flex gap-2">
                <Button
                  ref={outlineBtnRef}
                  variant="secondary"
                  size="sm"
                  onClick={() => setOutlineOpen(true)}
                >
                  大纲
                </Button>
                <Button
                  ref={coachBtnRef}
                  variant="secondary"
                  size="sm"
                  onClick={() => setCoachDrawerOpen(true)}
                >
                  教练
                </Button>
              </div>
            )}
          </div>
          {!showLearningNav && <h1 className="sr-only">{detail.title}</h1>}
          {error && (
            <Banner tone="danger" onDismiss={() => setError(null)}>
              {error}
            </Banner>
          )}
          {showLearningNav && <><header><p className="text-xs text-secondary">自建课 / Day {selectedDay} · 共 {detail.total_days} 天</p><h1 className="mt-3 text-2xl leading-snug font-semibold sm:text-[28px]">{detail.days.find(day => day.day === selectedDay)?.title || detail.title}</h1><p className="mt-2 text-xs text-secondary">读完讲义后完成小测，答对 2 题进入下一天。</p></header><StudyTabs items={[{ value: "lesson", label: "讲义", panelId: "custom-lesson" }, { value: "quiz", label: "小测", panelId: "custom-quiz" }, { value: "review", label: "到期回忆", panelId: "custom-review" }]} value={tab} onChange={changeTab} label="本课内容" /></>}

          {detail.status === "generating" ? (
            <div className="rounded-lg border border-line bg-surface p-6">
              <h2 className="text-lg font-semibold text-ink">正在生成大纲</h2>
              <p className="mt-2 flex items-center gap-2 text-sm text-secondary">
                <Spinner size="md" />
                主题「{detail.topic}」的分天大纲正在后台生成，已等待{" "}
                {formatElapsed(outlineElapsed)}，通常需要 1～2 分钟。
              </p>
              <p className="mt-2 text-xs text-muted">
                可以离开本页，回来后会自动恢复进度。
              </p>
            </div>
          ) : detail.status === "failed" ? (
            <div className="space-y-3 rounded-lg border border-line bg-surface p-6">
              <h2 className="text-lg font-semibold text-ink">大纲生成失败</h2>
              <Banner tone="danger">{detail.error_message || "生成过程出错，请重试。"}</Banner>
              <Button
                size="sm"
                onClick={() => {
                  void (async () => {
                    setError(null);
                    try {
                      const d = await regenerateOutline(courseId);
                      setDetail(d);
                    } catch (err) {
                      setError(err instanceof Error ? err.message : "重新生成失败");
                    }
                  })();
                }}
              >
                重新生成大纲
              </Button>
            </div>
          ) : detail.status === "draft" ? (
            <DraftOutline detail={detail} onChanged={load} />
          ) : (
            <>
              <section id="custom-review" role="tabpanel" hidden={tab !== "review"} aria-label="到期回忆">
              <RecallDueList
                key={`recall-${contentRev}-${recallRev}`}
                courseId={courseId}
              />
              </section>
              {/* 兄弟 key 必须唯一：不能都写成 key={contentRev}（初始 0 会撞）。 */}
              <section id="custom-lesson" role="tabpanel" hidden={tab !== "lesson"} aria-label="本日讲义" className="space-y-5">
              <LessonPanel
                key={`lesson-${selectedDay}-${contentRev}`}
                courseId={courseId}
                day={selectedDay}
                maxUnlockedDay={detail.max_unlocked_day}
                currentDay={detail.current_day}
                onGateUpdate={handleGateUpdate}
                active={tab === "lesson" && !drawerOpen}
                onRegenerated={() => {
                  setContentRev((n) => n + 1);
                  void load();
                }}
              />
              {/* 内容质检：夹在讲义与小测之间，避免与「学习 → 练习」的主路径混淆 */}
              <LessonReviewSection
                key={`review-${selectedDay}`}
                courseId={courseId}
                day={selectedDay}
                onChanged={async () => {
                  // 修订成功后：详情（小测进度等）与小测/讲义面板都要拉新
                  await load();
                  setContentRev((n) => n + 1);
                }}
              />
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5"><p className="text-xs text-secondary">阅读解锁后开始小测；刷新会保留解锁标记。</p><Button onClick={() => changeTab("quiz")}>查看小测 →</Button></div>
              </section>
              <section id="custom-quiz" role="tabpanel" hidden={tab !== "quiz"} aria-label="本日小测">
              <QuizPanel
                key={`quiz-${selectedDay}-${contentRev}`}
                courseId={courseId}
                day={selectedDay}
                onSubmitted={() => {
                  setRecallRev((n) => n + 1);
                  void load();
                }}
                onPassed={handlePassed}
                maxUnlockedDay={detail.max_unlocked_day}
                gateMap={gateMap}
                onGateSkip={handleGateSkip}
              />
              </section>
            </>
          )}
        </div>
      </div>

      {showLearningNav && (
        <>
          <BoardDrawer
            open={outlineOpen}
            title="课程大纲"
            onClose={() => setOutlineOpen(false)}
            returnFocusRef={outlineBtnRef}
          >
            <OutlineNav
              className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-3 py-2"
              days={detail.days}
              selectedDay={selectedDay}
              onSelect={(day) => {
                selectDay(day);
                setOutlineOpen(false);
              }}
            />
          </BoardDrawer>
          <BoardDrawer
            open={coachDrawerOpen}
            title="向本课提问"
            onClose={() => setCoachDrawerOpen(false)}
            returnFocusRef={coachBtnRef}
          >
            <AskPanel courseId={courseId} />
          </BoardDrawer>
        </>
      )}
    </div>
  );
}
