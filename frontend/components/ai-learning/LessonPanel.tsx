"use client";

/**
 * 学习内容面板：展示某一天的学习材料（复习衔接 → 知识点 → 练习目标 → 学习策略）。
 *
 * 内容块按后端给出的笔记文档顺序排列，知识点默认展开第一个，其余折叠，
 * 避免单个 Day 上万字正文把看板撑成一条长河。
 * 正文为 Markdown，交给 MarkdownView 渲染。
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import DayGenerationPanel from "@/components/ai-learning/DayGenerationPanel";
import { buildDayOptions } from "@/components/ai-learning/dayOptions";
import { ReadingGateBadge } from "@/components/learning/ReadingGate";
import { useReadingGate } from "@/hooks/useReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { getLesson } from "@/services/aiLearningService";
import { LearningLesson, LessonSection } from "@/types/aiLearning";

/** 子锚点中文名 */
const SUB_TYPE_LABEL: Record<string, string> = {
  concept: "概念",
  scenario: "应用场景",
  interview: "面试题",
  terms: "术语",
  tool: "动手",
};

/** 内容块配色（标签色按类型区分） */
const SECTION_STYLE: Record<string, string> = {
  review: "bg-amber-50 text-amber-700 border-amber-200",
  knowledge: "bg-blue-50 text-blue-700 border-blue-200",
  exercise: "bg-purple-50 text-purple-700 border-purple-200",
  strategy: "bg-green-50 text-green-700 border-green-200",
};

const STATUS_LABEL: Record<string, string> = {
  done: "已完成",
  unlocked: "可学习",
  locked: "未解锁",
};

/** 默认展开规则：复习与策略都很短，直接展开；知识点只展开第一个 */
function defaultOpenIds(sections: LessonSection[]): number[] {
  const firstKnowledge = sections.find((s) => s.section_type === "knowledge");
  return sections
    .filter(
      (s) =>
        s.section_type === "review" ||
        s.section_type === "strategy" ||
        s.chunk_id === firstKnowledge?.chunk_id,
    )
    .map((s) => s.chunk_id);
}

export default function LessonPanel({
  maxUnlockedDay,
  reloadToken,
  focusDay,
  onGateUpdate,
}: {
  maxUnlockedDay?: number;
  /** 外部刷新令牌：变化时重新取课（用于「按需生成的内容刚生效」） */
  reloadToken?: number;
  /**
   * 外部指定的跳转目标天（CHG-030）：小测满分通过并在弹框中确认
   * 「进入下一天」后由看板设置，本面板随之切到该天。
   */
  focusDay?: number;
  /** 阅读门禁状态上报（CHG-030）：看板据此决定小测面板是否解锁 */
  onGateUpdate?: (day: number, gate: ReadingGateState) => void;
}) {
  const [lesson, setLesson] = useState<LearningLesson | null>(null);
  const [openIds, setOpenIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [emptyMessage, setEmptyMessage] = useState<string | null>(null);

  /** 取某天的学习内容。不传 day 时由后端按「当前应学习的 Day」决定 */
  const loadLesson = useCallback(async (day?: number) => {
    setLoading(true);
    setError(null);
    setEmptyMessage(null);
    try {
      const data = await getLesson(day);
      setLesson(data);
      setOpenIds(defaultOpenIds(data.sections));
    } catch (err) {
      const message = err instanceof Error ? err.message : "获取学习内容失败";
      setLesson(null);
      // 「暂无学习内容」是正常空态（笔记未覆盖该 Day），不当错误展示
      if (message.includes("暂无学习内容")) setEmptyMessage(message);
      else setError(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLesson();
    // reloadToken 变化表示「生成的内容刚生效」，需要重新取课
  }, [loadLesson, reloadToken]);

  // 小测满分通过并确认「进入下一天」后，讲义同步切到该天
  useEffect(() => {
    if (focusDay && focusDay !== lesson?.day) {
      void loadLesson(focusDay);
    }
    // 只在 focusDay 变化时触发；lesson?.day 仅用于避免重复加载
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusDay]);

  // ==================== 阅读门禁（CHG-030）====================
  // 只门禁「尚未通过的当前学习天」：回看已通过的天（day <= maxUnlockedDay）
  // 是复习行为，不设障碍。门禁状态上报给看板，由小测面板决定是否显示题目。
  const gated =
    !!lesson && lesson.sections.length > 0 && lesson.day > (maxUnlockedDay ?? 0);
  const gate = useReadingGate(
    lesson ? lesson.day : "none",
    gated ? lesson.total_chars : 0,
    !gated,
  );
  const { unlocked, dwellSeconds, dwellDone, scrollProgress, reachedBottom } = gate;
  const requiredSeconds = gate.requiredSeconds;
  useEffect(() => {
    if (!gated || !lesson) return;
    onGateUpdate?.(lesson.day, {
      requiredSeconds,
      dwellSeconds,
      dwellDone,
      scrollProgress,
      reachedBottom,
      unlocked,
    });
  }, [
    gated,
    lesson,
    onGateUpdate,
    requiredSeconds,
    dwellSeconds,
    dwellDone,
    scrollProgress,
    reachedBottom,
    unlocked,
  ]);

  /** 生成内容生效后重新取课：此时新 Day 的内容才真正可读 */
  const handleGeneratedActivated = useCallback(async () => {
    await loadLesson();
  }, [loadLesson]);

  const dayOptions = useMemo(
    () => buildDayOptions(maxUnlockedDay, lesson?.day),
    [maxUnlockedDay, lesson?.day],
  );

  const allOpen = !!lesson && lesson.sections.every((s) => openIds.includes(s.chunk_id));

  const toggle = (chunkId: number) =>
    setOpenIds((prev) =>
      prev.includes(chunkId) ? prev.filter((id) => id !== chunkId) : [...prev, chunkId],
    );

  const toggleAll = () =>
    setOpenIds(allOpen ? [] : (lesson?.sections ?? []).map((s) => s.chunk_id));

  const currentCap = Math.min((maxUnlockedDay ?? 0) + 1, 25);

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-center justify-between mb-3 gap-2">
        <h2 className="text-lg font-semibold text-gray-800 shrink-0">📖 学习内容</h2>

        <div className="flex items-center gap-2">
          {lesson && (
            <>
              <button
                onClick={() => loadLesson(lesson.prev_day as number)}
                disabled={loading || !lesson.prev_day || lesson.prev_day > currentCap}
                className="text-xs px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                title="上一个有内容的天"
              >
                ← Day {lesson.prev_day ?? "-"}
              </button>

              {dayOptions.length > 1 && (
                <select
                  value={lesson.day}
                  disabled={loading}
                  onChange={(e) => loadLesson(Number(e.target.value))}
                  className="text-xs border border-gray-300 rounded px-1.5 py-1 text-gray-600 bg-white disabled:opacity-50"
                  title="切换要学习的 Day"
                >
                  {dayOptions.map((d) => (
                    <option key={d} value={d}>
                      Day {d}
                    </option>
                  ))}
                </select>
              )}

              <button
                onClick={() => loadLesson(lesson.next_day as number)}
                disabled={loading || !lesson.next_day || lesson.next_day > currentCap}
                className="text-xs px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                title="下一个有内容的天"
              >
                Day {lesson.next_day ?? "-"} →
              </button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="mb-3 flex items-start justify-between gap-2 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          <span>❌ {error}</span>
          <button onClick={() => setError(null)} className="shrink-0">
            ×
          </button>
        </div>
      )}

      {loading && <p className="text-sm text-gray-400 py-4">加载中…</p>}

      {!loading && emptyMessage && (
        <p className="text-sm text-gray-400 py-4">
          {emptyMessage}
          <button
            onClick={() => loadLesson()}
            className="ml-2 text-blue-600 hover:underline"
          >
            回到当前学习日
          </button>
        </p>
      )}

      {!loading && lesson && (
        <>
          {/* 本日元信息 */}
          <div className="flex flex-wrap items-center gap-2 mb-4 pb-3 border-b border-gray-100">
            <span className="text-sm font-medium text-gray-800">Day {lesson.day}</span>
            {lesson.topic && <span className="text-sm text-gray-600">{lesson.topic}</span>}
            {lesson.stage && (
              <span className="text-xs px-1.5 py-0.5 rounded bg-gray-100 text-gray-500">
                {lesson.stage}
              </span>
            )}
            {lesson.difficulty && (
              <span className="text-xs text-amber-600">{lesson.difficulty}</span>
            )}
            <span className="text-xs px-1.5 py-0.5 rounded bg-gray-100 text-gray-500">
              {STATUS_LABEL[lesson.status] ?? lesson.status}
            </span>
            <span className="text-xs text-gray-400">
              {lesson.knowledge_count} 个知识点 · 约 {lesson.total_chars} 字
            </span>
            {lesson.sections.length > 0 && (
              <button
                onClick={toggleAll}
                className="ml-auto text-xs text-blue-600 hover:underline"
              >
                {allOpen ? "全部折叠" : "全部展开"}
              </button>
            )}
          </div>

          {/* 内容尚未就绪（生成中 / 待审 / 失败 / 已弃用）：交给生成面板 */}
          {lesson.sections.length === 0 && lesson.generation_status !== "active" && (
            <DayGenerationPanel day={lesson.day} onActivated={handleGeneratedActivated} />
          )}

          {/* 内容为空但生成状态正常：平台尚未覆盖该 Day */}
          {lesson.sections.length === 0 && lesson.generation_status === "active" && (
            <p className="text-sm text-gray-400 py-4">该天暂无学习内容。</p>
          )}

          {/* 内容块（门禁容器：滚动进度按本元素底部是否进入视口测算） */}
          <div className="space-y-2" ref={gate.contentRef}>
            {lesson.sections.map((section, index) => {
              const open = openIds.includes(section.chunk_id);
              return (
                <div key={section.chunk_id} className="border border-gray-200 rounded-lg">
                  <button
                    onClick={() => toggle(section.chunk_id)}
                    className="w-full flex items-start gap-2 px-3 py-2.5 text-left hover:bg-gray-50 rounded-lg"
                  >
                    <span className="shrink-0 text-xs font-mono text-gray-400 mt-0.5 w-5">
                      {index + 1}.
                    </span>
                    <span
                      className={`shrink-0 text-[11px] px-1.5 py-0.5 rounded border ${
                        SECTION_STYLE[section.section_type] ??
                        "bg-gray-50 text-gray-600 border-gray-200"
                      }`}
                    >
                      {section.section_label}
                    </span>
                    <span className="flex-1 min-w-0">
                      <span className="block text-sm font-medium text-gray-800 leading-snug">
                        {section.title}
                      </span>
                      {section.sub_types.length > 0 && (
                        <span className="mt-1 flex flex-wrap gap-1">
                          {section.sub_types.map((st) => (
                            <span
                              key={st}
                              className="text-[10px] px-1.5 py-0.5 rounded bg-gray-100 text-gray-500"
                            >
                              {SUB_TYPE_LABEL[st] ?? st}
                            </span>
                          ))}
                        </span>
                      )}
                    </span>
                    <span className="shrink-0 text-xs text-gray-400 mt-0.5">
                      {section.char_count} 字
                      <span className="ml-1 inline-block w-3">{open ? "▾" : "▸"}</span>
                    </span>
                  </button>

                  {open && (
                    <div className="px-3 pb-3 pt-1 border-t border-gray-100">
                      <MarkdownView content={section.content} />
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {gated ? (
            <ReadingGateBadge gate={gate} />
          ) : (
            <p className="mt-3 text-xs text-gray-400">
              读完后请在下方「📝 小测」完成本日练习 — 3 题全对即进入下一 Day。
            </p>
          )}
        </>
      )}
    </section>
  );
}
