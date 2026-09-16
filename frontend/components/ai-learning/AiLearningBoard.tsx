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

import { useCallback, useEffect, useState } from "react";

import AskPanel from "@/components/ai-learning/AskPanel";
import LessonPanel from "@/components/ai-learning/LessonPanel";
import OutlineTable from "@/components/ai-learning/OutlineTable";
import ProgressCard from "@/components/ai-learning/ProgressCard";
import QuizPanel from "@/components/ai-learning/QuizPanel";
import ReviewDueList from "@/components/ai-learning/ReviewDueList";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Spinner from "@/components/ui/Spinner";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { completeReview, getDueReviews, getLearningProgress } from "@/services/aiLearningService";
import { DueReviewResponse, LearningProgress } from "@/types/aiLearning";

export default function AiLearningBoard() {
  const [progress, setProgress] = useState<LearningProgress | null>(null);
  const [due, setDue] = useState<DueReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [completingId, setCompletingId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  /** 左侧栏是否展开 */
  const [coachOpen, setCoachOpen] = useState(true);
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

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, d] = await Promise.all([getLearningProgress(), getDueReviews()]);
      setProgress(p);
      setDue(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  /**
   * 小测提交 / 生成内容生效后的统一刷新：既刷新进度总览，
   * 也通知学习内容面板重新取课（新 Day 的内容此时才可读）。
   */
  const handleContentChanged = useCallback(async () => {
    await fetchData();
    setContentToken((n) => n + 1);
  }, [fetchData]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleComplete = async (chunkId: number) => {
    setCompletingId(chunkId);
    setError(null);
    try {
      const res = await completeReview(chunkId);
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

  return (
    <div className="flex h-full overflow-hidden bg-subtle">
      {/* 左侧常驻栏：进度摘要 + 教练提问（不随正文滚动） */}
      <aside
        className={`flex shrink-0 flex-col border-r border-line bg-surface transition-[width] duration-200 ${
          coachOpen ? "w-[300px] 2xl:w-[340px]" : "w-12"
        }`}
      >
        {coachOpen ? (
          <>
            {/* 顶部信息区（固定高度） */}
            <div className="shrink-0 px-4 pt-4 pb-3">
              <h1 className="text-base leading-tight font-semibold text-ink">🧠 大模型学习</h1>
              <p className="text-xs text-secondary">25 天 Agent 进阶路线</p>

              <Button
                variant="secondary"
                size="sm"
                className="mt-3 w-full"
                loading={loading}
                onClick={fetchData}
              >
                {loading ? "刷新中…" : "🔄 刷新数据"}
              </Button>

              {progress && (
                <div className="mt-3 flex flex-wrap gap-x-3 gap-y-0.5 border-t border-line pt-3 text-xs text-secondary">
                  <span>门控上限 Day {progress.max_unlocked_day}</span>
                  <span>待复习 {progress.review_due}</span>
                  <span>薄弱点 {progress.weak_points.length}</span>
                </div>
              )}
            </div>

            {/* 教练提问区（占满剩余高度，内部独立滚动） */}
            <div className="min-h-0 flex-1 border-t border-line">
              <AskPanel onCollapse={() => setCoachOpen(false)} />
            </div>
          </>
        ) : (
          <div className="flex flex-col items-center gap-1 py-3">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setCoachOpen(true)}
              title="展开侧栏（教练提问）"
              aria-label="展开侧栏"
            >
              »
            </Button>
          </div>
        )}
      </aside>

      {/* 正文区（独立滚动轴） */}
      <main className="min-w-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-4xl space-y-5">
          {error && (
            <Banner tone="danger" onDismiss={() => setError(null)}>
              {error}
            </Banner>
          )}

          {toast && <Banner tone="success">✅ {toast}</Banner>}

          {loading && !progress && (
            <p className="flex items-center gap-2 text-sm text-muted">
              <Spinner size="md" />
              加载中…
            </p>
          )}

          {progress && (
            <>
              <ProgressCard progress={progress} />
              <LessonPanel
                maxUnlockedDay={progress.max_unlocked_day}
                reloadToken={contentToken}
                focusDay={focusDay}
                onGateUpdate={handleGateUpdate}
              />
              <QuizPanel
                onSubmitted={handleContentChanged}
                maxUnlockedDay={progress.max_unlocked_day}
                gateMap={gateMap}
                onEnterNextDay={setFocusDay}
              />
              <ReviewDueList
                items={due?.items ?? []}
                onComplete={handleComplete}
                completingId={completingId}
              />
              <OutlineTable
                days={progress.days}
                maxUnlockedDay={progress.max_unlocked_day}
              />
            </>
          )}
        </div>
      </main>
    </div>
  );
}
