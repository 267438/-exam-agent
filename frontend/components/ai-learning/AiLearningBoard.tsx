"use client";

/**
 * 大模型学习看板：左侧常驻栏（进度摘要 + 教练提问） + 右侧正文（进度 / 学习内容 / 小测 / 复习 / 路线）。
 *
 * 布局要点：外层 `h-full overflow-hidden`（高度由 AppShell 的 immersive 模式给出，
 * CHG-032 由原先的 `h-screen` 改为 `h-full`）+ 两条独立滚动轴——
 * 左侧栏固定不随正文滚动，因此正文滑到任何位置都能直接向教练提问；
 * 教练的问答区自己内部滚动，长回答不会把左侧栏撑高。
 * 左侧栏可收起为 48px 图标条，把宽度还给正文。
 *
 * 页面为 Client Component（需要 state 与事件处理）。
 * metadata 只能由 Server Component 导出，因此放在同级的 ./page.tsx。
 *
 * 视觉（CHG-032）：
 * - 侧栏里原先的全局导航（返回首页 / 返回对话 / 错题本 / 自定义课程）与
 *   用户名·登出块**已移除**——现在统一由 AppShell 的顶栏提供，
 *   保留会造成同一入口在顶栏与侧栏各出现一次；
 *   这也是 AppShell 方案要解决的核心问题（原设计文档 §1.5「无全局导航」）。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import AskPanel from "@/components/ai-learning/AskPanel";
import LessonPanel from "@/components/ai-learning/LessonPanel";
import OutlineTable from "@/components/ai-learning/OutlineTable";
import ProgressCard from "@/components/ai-learning/ProgressCard";
import LearningOutline from "@/components/ai-learning/LearningOutline";
import CourseProgress from "@/components/learning/CourseProgress";
import ResizableLearningSidebar from "@/components/learning/ResizableLearningSidebar";
import StudyTabs from "@/components/learning/StudyTabs";
import QuizPanel from "@/components/ai-learning/QuizPanel";
import ReviewDueList from "@/components/ai-learning/ReviewDueList";
import Banner from "@/components/ui/Banner";
import BoardDrawer from "@/components/ui/BoardDrawer";
import Button from "@/components/ui/Button";
import Spinner from "@/components/ui/Spinner";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { platformReadingGateKey } from "@/lib/readingGate";
import { markGateUnlocked } from "@/lib/readingGateStorage";
import { completeReview, getDueReviews, getLearningProgress } from "@/services/aiLearningService";
import { DueReviewResponse, LearningProgress, RecallOutcome } from "@/types/aiLearning";

export default function AiLearningBoard({
  courseSlug = "agent-learning",
}: {
  courseSlug?: string;
}) {
  const [progress, setProgress] = useState<LearningProgress | null>(null);
  const [due, setDue] = useState<DueReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [completingId, setCompletingId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  /** 左侧栏是否展开（仅桌面） */
  const [coachOpen, setCoachOpen] = useState(true);
  const [coachDrawerOpen, setCoachDrawerOpen] = useState(false);
  const coachBtnRef = useRef<HTMLButtonElement>(null);
  const outlineBtnRef = useRef<HTMLButtonElement>(null);
  const mainRef = useRef<HTMLDivElement>(null);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [tab, setTab] = useState<"lesson" | "practice" | "quiz" | "review">("lesson");
  const changeTab = (next: typeof tab) => { setTab(next); mainRef.current?.scrollTo({ top: 0 }); };
  /**
   * 内容刷新令牌：按需生成的 Day 内容生效后自增，
   * 用于让常驻的 LessonPanel 重新取课（它自身不订阅 progress）。
   */
  const [contentToken, setContentToken] = useState(0);
  /**
   * 阅读门禁状态表（CHG-030，按 Day 索引）：由 LessonPanel 上报，
   * QuizPanel 据此在「读满时长 + 滑到底部」前隐藏题目。
   */
  const [gateMap, setGateMap] = useState<Record<number, ReadingGateState>>({});
  /** 讲义面板的跳转目标天：小测满分通过并在弹框确认「进入下一天」后设置 */
  const [focusDay, setFocusDay] = useState<number | undefined>(undefined);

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
      markGateUnlocked(platformReadingGateKey(courseSlug, day));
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
    [courseSlug],
  );

  const fetchData = useCallback(async () => {
    setError(null);
    try {
      const [progressResult, dueResult] = await Promise.allSettled([
        getLearningProgress(courseSlug),
        getDueReviews(courseSlug),
      ]);
      if (progressResult.status === "rejected") throw progressResult.reason;
      setProgress(progressResult.value);
      setDue(dueResult.status === "fulfilled" ? dueResult.value : null);
      if (dueResult.status === "rejected") {
        setError("课程已打开，但到期复习暂时无法加载。可点击重试，不影响讲义和小测。");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [courseSlug]);

  /**
   * 小测提交 / 生成内容生效后的统一刷新：既刷新进度总览，
   * 也通知学习内容面板重新取课（新 Day 的内容此时才可读）。
   */
  const handleContentChanged = useCallback(async () => {
    await fetchData();
    setContentToken((n) => n + 1);
  }, [fetchData]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [progressResult, dueResult] = await Promise.allSettled([
          getLearningProgress(courseSlug),
          getDueReviews(courseSlug),
        ]);
        if (progressResult.status === "rejected") throw progressResult.reason;
        if (cancelled) return;
        setProgress(progressResult.value);
        setFocusDay(progressResult.value.current_day);
        setDue(dueResult.status === "fulfilled" ? dueResult.value : null);
        setError(dueResult.status === "rejected" ? "课程已打开，但到期复习暂时无法加载。可点击重试，不影响讲义和小测。" : null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [courseSlug]);

  const handleComplete = async (chunkId: number, outcome: RecallOutcome, recall: string) => {
    setCompletingId(chunkId);
    setError(null);
    try {
      const res = await completeReview(chunkId, outcome, recall, courseSlug);
      setToast(
        `「${res.title}」已复习，下次到期 ${res.next_due_date}（间隔 ${res.interval_days} 天）`,
      );
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "标记复习完成失败");
    } finally {
      setCompletingId(null);
    }
  };

  // toast 自动消失
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  const selectedDay = focusDay ?? progress?.current_day ?? 1;
  const selected = progress?.days.find(day => day.day === selectedDay);
  const passed = progress?.days.filter(day => day.status === "done").length ?? 0;
  const hasPractice = progress?.days.some(day => day.practice_available) ?? false;
  const selectDay = (day: number) => { setFocusDay(day); changeTab("lesson"); setOutlineOpen(false); };
  const tabs: { value: typeof tab; label: string; count?: number }[] = [
    { value: "lesson", label: "讲义" },
    ...(hasPractice ? [{ value: "practice" as const, label: "实战自评" }] : []),
    { value: "quiz", label: "小测" }, { value: "review", label: "到期复习", count: due?.count },
  ];
  return (
    <div className="bg-board flex h-full w-full overflow-hidden">
      <ResizableLearningSidebar
        collapsed={!coachOpen}
        collapsedContent={<Button variant="ghost" size="sm" className="mt-3" aria-label="展开课程路线和教练" onClick={() => setCoachOpen(true)}>»</Button>}
        header={<div className="shrink-0 px-5 pt-5 pb-4"><p className="text-xs text-secondary">公开课 · {progress?.total_days ?? "—"} 天</p><h2 className="mt-2 font-kai text-2xl">{progress?.course_title || "公开课"}</h2><div className="mt-4 flex items-center justify-between text-xs text-secondary"><span>已通过 {passed} 天</span><span>{passed} / {progress?.total_days ?? "—"}</span></div><CourseProgress passed={passed} total={progress?.total_days ?? 0} /><Button variant="ghost" size="sm" loading={loading} onClick={() => { setLoading(true); void fetchData(); }}>刷新</Button></div>}
        outline={progress && <LearningOutline days={progress.days} selectedDay={selectedDay} onSelect={selectDay} className="h-full overflow-y-auto px-3 py-3" />}
        coach={<AskPanel onCollapse={() => setCoachOpen(false)} courseSlug={courseSlug} />}
      />
      <div ref={mainRef} className={`min-w-0 flex-1 bg-surface px-4 py-6 sm:px-7 lg:px-9 ${coachDrawerOpen || outlineOpen ? "overflow-hidden" : "overflow-y-auto"}`}>
        <div className="mx-auto max-w-4xl">
          {error && <Banner tone="danger" className="mb-5" onDismiss={() => setError(null)}><div className="flex flex-wrap items-center gap-3"><span className="min-w-0 flex-1">{error}</span><Button variant="secondary" size="sm" loading={loading} onClick={() => { setLoading(true); void fetchData(); }}>重试</Button></div></Banner>}
          {toast && <Banner tone="success" className="mb-5">{toast}</Banner>}
          {loading && !progress && <p className="flex items-center gap-2 text-sm text-muted"><Spinner size="md" />正在读取课程…</p>}
          {progress && <>
            <header className="mb-6"><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-xs text-secondary">{selected?.stage || progress.course_title || "公开课"} / Day {selectedDay}</p><div className="flex gap-2 lg:hidden"><Button ref={outlineBtnRef} variant="secondary" size="sm" onClick={() => setOutlineOpen(true)}>大纲</Button><Button ref={coachBtnRef} variant="secondary" size="sm" onClick={() => setCoachDrawerOpen(true)}>教练</Button></div></div><h1 className="mt-3 text-2xl leading-snug font-semibold text-ink sm:text-[28px]">{selected?.topic || `${progress.course_title || "公开课"} · Day ${selectedDay}`}</h1><p className="mt-2 text-xs text-secondary">{hasPractice ? "阅读讲义、完成核心实战，再做小测。" : "阅读讲义后完成小测。"}3 题全对进入下一天。</p></header>
            <StudyTabs items={tabs.map(item => ({ ...item, panelId: `public-${item.value === "practice" ? "lesson" : item.value}` }))} value={tab} onChange={changeTab} label="本讲内容" />
            <section id="public-lesson" role="tabpanel" hidden={tab !== "lesson" && tab !== "practice"} aria-label={tab === "practice" ? "实战自评" : "讲义"}>
              <LessonPanel key={`${courseSlug}:${selectedDay}`} maxUnlockedDay={progress.max_unlocked_day} reloadToken={contentToken} focusDay={selectedDay} onGateUpdate={handleGateUpdate} courseSlug={courseSlug} allowGeneratedDays={progress.allow_generated_days !== false} view={tab === "practice" ? "practice" : "lesson"} active={tab === "lesson" && !outlineOpen && !coachDrawerOpen} showDayNavigation={false} onContinue={() => changeTab(selected?.practice_available ? "practice" : "quiz")} />
            </section>
            <section id="public-quiz" role="tabpanel" hidden={tab !== "quiz"} aria-label="本日小测"><QuizPanel key={`${courseSlug}:${selectedDay}`} onSubmitted={handleContentChanged} maxUnlockedDay={progress.max_unlocked_day} gateMap={gateMap} onGateSkip={handleGateSkip} onEnterNextDay={selectDay} focusDay={selectedDay} showDayNavigation={false} courseSlug={courseSlug} allowGeneratedDays={progress.allow_generated_days !== false} /></section>
            <section id="public-review" role="tabpanel" hidden={tab !== "review"} aria-label="到期复习与学习记录" className="space-y-6">{due ? <ReviewDueList items={due.items} onComplete={handleComplete} completingId={completingId} /> : <Banner>到期复习尚未加载，请使用上方「重试」。讲义和小测不受影响。</Banner>}<details><summary className="cursor-pointer text-sm text-primary">学习进度与薄弱点</summary><div className="mt-4"><ProgressCard progress={progress} /></div></details><details><summary className="cursor-pointer text-sm text-primary">完整路线与成绩</summary><div className="mt-4"><OutlineTable days={progress.days} maxUnlockedDay={progress.max_unlocked_day} /></div></details></section>
          </>}
        </div>
      </div>
      <BoardDrawer open={outlineOpen} title="课程路线" onClose={() => setOutlineOpen(false)} returnFocusRef={outlineBtnRef}>{progress && <LearningOutline days={progress.days} selectedDay={selectedDay} onSelect={selectDay} className="min-h-0 flex-1 overflow-y-auto px-3 py-3" />}</BoardDrawer>
      <BoardDrawer open={coachDrawerOpen} title="向本课提问" onClose={() => setCoachDrawerOpen(false)} returnFocusRef={coachBtnRef}><AskPanel courseSlug={courseSlug} /></BoardDrawer>
    </div>
  );
}
