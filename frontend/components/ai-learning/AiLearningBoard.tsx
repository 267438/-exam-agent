"use client";

/**
 * 大模型学习看板：左侧常驻栏（导航 + 教练提问） + 右侧正文（进度 / 学习内容 / 小测 / 复习 / 路线）。
 *
 * 布局要点：外层 `h-screen overflow-hidden` + 两条独立滚动轴——
 * 左侧栏固定不随正文滚动，因此正文滑到任何位置都能直接向教练提问；
 * 教练的问答区自己内部滚动，长回答不会把左侧栏撑高。
 * 左侧栏可收起为 48px 图标条，把宽度还给正文。
 *
 * 页面为 Client Component（需要 state 与事件处理）。
 * metadata 只能由 Server Component 导出，因此放在同级的 ./page.tsx。
 */

import { useCallback, useEffect, useState } from "react";

import HomeLink from "@/components/HomeLink";
import LogoutButton from "@/components/LogoutButton";
import AskPanel from "@/components/ai-learning/AskPanel";
import LessonPanel from "@/components/ai-learning/LessonPanel";
import OutlineTable from "@/components/ai-learning/OutlineTable";
import ProgressCard from "@/components/ai-learning/ProgressCard";
import QuizPanel from "@/components/ai-learning/QuizPanel";
import ReviewDueList from "@/components/ai-learning/ReviewDueList";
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
  /** 当前登录用户名（CHG-010），来自 /api/auth/config 之外的同源轻量查询 */
  const [username, setUsername] = useState<string>("");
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

  // 取当前用户用于展示与登出（服务端已鉴权，这里只是回显）
  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/me")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data?.id) setUsername(String(data.id));
      })
      .catch(() => {
        /* 未登录时由 proxy.ts 兜底重定向，这里静默即可 */
      });
    return () => {
      cancelled = true;
    };
  }, []);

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
    <div className="flex h-screen overflow-hidden bg-gray-50">
      {/* 左侧常驻栏：导航 + 教练提问（不随正文滚动） */}
      <aside
        className={`shrink-0 flex flex-col bg-white border-r border-gray-200 transition-[width] duration-200 ${
          coachOpen ? "w-[300px] 2xl:w-[340px]" : "w-12"
        }`}
      >
        {coachOpen ? (
          <>
            {/* 顶部导航区（固定高度） */}
            <div className="px-4 pt-4 pb-3 shrink-0">
              <h1 className="text-base font-bold text-gray-800 leading-tight">🧠 大模型学习</h1>
              <p className="text-[11px] text-gray-500">25 天 Agent 进阶路线</p>

              <nav className="mt-3 space-y-1">
                <HomeLink />
                <a
                  href="/chat"
                  className="block px-3 py-1.5 text-sm rounded-lg text-gray-600 hover:bg-gray-100 transition-colors"
                >
                  💬 返回对话
                </a>
                <a
                  href="/review"
                  className="block px-3 py-1.5 text-sm rounded-lg text-gray-600 hover:bg-gray-100 transition-colors"
                >
                  📝 错题本
                </a>
                <a
                  href="/courses"
                  className="block px-3 py-1.5 text-sm rounded-lg text-gray-600 hover:bg-gray-100 transition-colors"
                >
                  🎓 自定义课程
                </a>
              </nav>

              <button
                onClick={fetchData}
                disabled={loading}
                className="w-full mt-3 px-3 py-1.5 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {loading ? "刷新中…" : "🔄 刷新数据"}
              </button>

              {progress && (
                <div className="mt-3 pt-3 border-t border-gray-100 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-gray-500">
                  <span>门控上限 Day {progress.max_unlocked_day}</span>
                  <span>待复习 {progress.review_due}</span>
                  <span>薄弱点 {progress.weak_points.length}</span>
                </div>
              )}

              {/* 当前用户 + 登出（CHG-010）。放在侧栏内而不是页面顶部：
                  本页根容器是 h-screen overflow-hidden，上方再插一条
                  固定高度的 header 会把正文挤出视口。 */}
              {username && (
                <div className="mt-3 pt-3 border-t border-gray-100 flex items-center justify-between gap-2">
                  <span
                    className="text-[11px] text-gray-500 truncate"
                    title={`当前登录用户：${username}`}
                  >
                    👤 {username}
                  </span>
                  <LogoutButton />
                </div>
              )}
            </div>

            {/* 教练提问区（占满剩余高度，内部独立滚动） */}
            <div className="flex-1 min-h-0 border-t border-gray-200">
              <AskPanel onCollapse={() => setCoachOpen(false)} />
            </div>
          </>
        ) : (
          <div className="flex flex-col items-center gap-1 py-3">
            <button
              onClick={() => setCoachOpen(true)}
              title="展开侧栏（教练提问）"
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100 transition-colors"
            >
              »
            </button>
            <div className="w-6 border-t border-gray-200 my-1" />
            <HomeLink variant="icon" />
            <a
              href="/chat"
              title="返回对话"
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100 transition-colors"
            >
              💬
            </a>
            <a
              href="/review"
              title="错题本"
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100 transition-colors"
            >
              📝
            </a>
            <a
              href="/courses"
              title="自定义课程"
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100 transition-colors"
            >
              🎓
            </a>
          </div>
        )}
      </aside>

      {/* 正文区（独立滚动轴） */}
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

          {toast && (
            <div className="text-sm bg-green-50 border border-green-200 text-green-700 rounded-lg px-4 py-3">
              ✅ {toast}
            </div>
          )}

          {loading && !progress && (
            <p className="text-sm text-gray-400">加载中…</p>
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
