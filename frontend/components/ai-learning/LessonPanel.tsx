"use client";

/**
 * 学习内容面板：展示某一天的学习材料（复习衔接 → 知识点 → 练习目标 → 学习策略）。
 *
 * 内容块按后端给出的笔记文档顺序排列，知识点默认展开第一个，其余折叠，
 * 避免单个 Day 上万字正文把看板撑成一条长河。
 * 正文为 Markdown，交给 MarkdownView 渲染。
 *
 * 视觉（CHG-032）：换 Card / Badge / Banner / Button + token；
 * 内容块类型标签统一中性灰——蓝色只留给主 CTA、选中态与链接（色彩纪律）。
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import PracticePanel from "@/components/ai-learning/PracticePanel";
import DayGenerationPanel from "@/components/ai-learning/DayGenerationPanel";
import { buildDayOptions } from "@/components/ai-learning/dayOptions";
import { ReadingGateBadge } from "@/components/learning/ReadingGate";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Spinner from "@/components/ui/Spinner";
import { useReadingGate } from "@/hooks/useReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { countReadableChars, platformReadingGateKey } from "@/lib/readingGate";
import { getLesson } from "@/services/aiLearningService";
import { LearningLesson, LessonSection } from "@/types/aiLearning";

/** 子锚点中文名 */
const SUB_TYPE_LABEL: Record<string, string> = {
  concept: "概念",
  scenario: "应用场景",
  interview: "常见问题",
  terms: "术语",
  tool: "动手",
};

/** 状态是状态语义，用 Badge 色调表达 */
const STATUS_TONES: Record<string, "green" | "blue" | "neutral"> = {
  done: "green",
  unlocked: "blue",
  locked: "neutral",
};

const STATUS_LABEL: Record<string, string> = {
  done: "小测已通过",
  unlocked: "可学习",
  locked: "未解锁",
};

/** 原生 select 的统一外观（本期不做 Select 原语） */
const SELECT_CLASS =
  "rounded-md border border-line-strong bg-surface px-1.5 py-1 text-xs text-secondary " +
  "outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20 " +
  "disabled:opacity-50";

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
  courseSlug = "agent-learning",
  allowGeneratedDays = true,
  view = "lesson",
  active = true,
  showDayNavigation = true,
  onContinue,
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
  courseSlug?: string;
  allowGeneratedDays?: boolean;
  view?: "lesson" | "practice";
  active?: boolean;
  showDayNavigation?: boolean;
  onContinue?: () => void;
}) {
  const [lesson, setLesson] = useState<LearningLesson | null>(null);
  const [openIds, setOpenIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [emptyMessage, setEmptyMessage] = useState<string | null>(null);

  /** 取某天的学习内容。不传 day 时由后端按「当前应学习的 Day」决定 */
  const loadLesson = useCallback(async (day?: number) => {
    try {
      const data = await getLesson(day, courseSlug);
      setLesson(data);
      setOpenIds(defaultOpenIds(data.sections));
      setError(null);
      setEmptyMessage(null);
    } catch (err) {
      const message = err instanceof Error ? err.message : "获取学习内容失败";
      setLesson(null);
      if (message.includes("暂无学习内容")) setEmptyMessage(message);
      else setError(message);
    } finally {
      setLoading(false);
    }
  }, [courseSlug]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await getLesson(focusDay, courseSlug);
        if (cancelled) return;
        setLesson(data);
        setOpenIds(defaultOpenIds(data.sections));
        setError(null);
        setEmptyMessage(null);
      } catch (err) {
        if (cancelled) return;
        const message = err instanceof Error ? err.message : "获取学习内容失败";
        setLesson(null);
        if (message.includes("暂无学习内容")) setEmptyMessage(message);
        else setError(message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [focusDay, reloadToken, courseSlug]);

  // ==================== 阅读门禁（CHG-030 / CHG-047）====================
  // 只门禁「尚未通过的当前学习天」：回看已通过的天（day <= maxUnlockedDay）
  // 是复习行为，不设障碍。门禁状态上报给看板，由小测面板决定是否显示题目。
  const gated =
    !!lesson && lesson.sections.length > 0 && lesson.day > (maxUnlockedDay ?? 0);
  /**
   * 门禁估时用的可读字数（CHG-047）：剥掉 Markdown 记号后计数，
   * 与自定义课程使用同一量纲。注意不影响展示用的 `lesson.total_chars`。
   */
  const readableChars = useMemo(
    () => (lesson ? lesson.sections.reduce((sum, s) => sum + countReadableChars(s.content), 0) : 0),
    [lesson],
  );
  const { state, contentRef } = useReadingGate(
    lesson ? lesson.day : "none",
    gated ? readableChars : 0,
    !gated,
    lesson ? { storageKey: platformReadingGateKey(courseSlug, lesson.day), active: active && view === "lesson" } : undefined,
  );
  useEffect(() => {
    if (!gated || !lesson) return;
    onGateUpdate?.(lesson.day, state);
  }, [gated, lesson, onGateUpdate, state]);

  /** 生成内容生效后重新取课：此时新 Day 的内容才真正可读 */
  const handleGeneratedActivated = useCallback(async () => {
    setLoading(true);
    await loadLesson(focusDay);
  }, [loadLesson, focusDay]);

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
    <Card
      title={view === "practice" ? "核心实战与自评" : "讲义"}
      className="reader-panel"
      actions={
        lesson && showDayNavigation && (
          <>
            <Button
              variant="secondary"
              size="sm"
              disabled={loading || !lesson.prev_day || lesson.prev_day > currentCap}
              onClick={() => {
                setLoading(true);
                void loadLesson(lesson.prev_day as number);
              }}
              title="上一个有内容的天"
            >
              ← Day {lesson.prev_day ?? "-"}
            </Button>

            {dayOptions.length > 1 && (
              <select
                value={lesson.day}
                disabled={loading}
                onChange={(e) => {
                  setLoading(true);
                  void loadLesson(Number(e.target.value));
                }}
                className={SELECT_CLASS}
                title="切换要学习的 Day"
              >
                {dayOptions.map((d) => (
                  <option key={d} value={d}>
                    Day {d}
                  </option>
                ))}
              </select>
            )}

            <Button
              variant="secondary"
              size="sm"
              disabled={loading || !lesson.next_day || lesson.next_day > currentCap}
              onClick={() => {
                setLoading(true);
                void loadLesson(lesson.next_day as number);
              }}
              title="下一个有内容的天"
            >
              Day {lesson.next_day ?? "-"} →
            </Button>
          </>
        )
      }
    >
      {error && (
        <Banner tone="danger" className="mb-3" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}

      {loading && (
        <p className="flex items-center gap-2 py-4 text-sm text-muted">
          <Spinner size="md" />
          加载中…
        </p>
      )}

      {!loading && emptyMessage && (
        <p className="py-4 text-sm text-muted">
          {emptyMessage}
          <button
            onClick={() => {
              setLoading(true);
              void loadLesson();
            }}
            className="ml-2 text-primary hover:underline"
          >
            回到当前学习日
          </button>
        </p>
      )}

      {!loading && lesson && (
        <>
          <div hidden={view !== "lesson"}>
          {lesson.project_contract && <div className="mb-6 border-l-[3px] border-primary bg-primary-subtle px-4 py-3"><p className="text-xs text-primary">今天只做这一件事</p><p className="mt-2 text-sm leading-relaxed text-ink">{lesson.project_contract.artifact}</p></div>}
          {/* 本日元信息 */}
          <div className="mb-4 flex flex-wrap items-center gap-2 border-b border-line pb-3">
            <span className="text-sm font-medium text-ink">Day {lesson.day}</span>
            {lesson.topic && <span className="text-sm text-secondary">{lesson.topic}</span>}
            {lesson.stage && <Badge tone="neutral">{lesson.stage}</Badge>}
            {lesson.difficulty && (
              <span className="text-xs text-secondary">{lesson.difficulty}</span>
            )}
            <Badge tone={STATUS_TONES[lesson.status] ?? "neutral"}>
              {STATUS_LABEL[lesson.status] ?? lesson.status}
            </Badge>
            <span className="text-xs text-muted">
              {lesson.knowledge_count} 个知识点 · 约 {lesson.total_chars} 字
            </span>
            {lesson.sections.length > 0 && (
              <button
                onClick={toggleAll}
                className="ml-auto text-xs text-primary hover:underline"
              >
                {allOpen ? "全部折叠" : "全部展开"}
              </button>
            )}
          </div>

          {(lesson.prior_misses ?? []).length > 0 && (
            <div className="mb-4 rounded-lg border border-line bg-subtle px-3 py-2.5">
              <p className="mb-1 text-xs font-medium text-ink">上一天没稳住的点</p>
              <ul className="ml-4 list-disc space-y-0.5 text-xs text-secondary">
                {lesson.prior_misses.map((item, index) => (
                  <li key={index}>{item.question}</li>
                ))}
              </ul>
            </div>
          )}

          {/* 内容尚未就绪（生成中 / 待审 / 失败 / 已弃用）：交给生成面板 */}
          {allowGeneratedDays && lesson.sections.length === 0 && lesson.generation_status !== "active" && (
            <DayGenerationPanel
              key={lesson.day}
              day={lesson.day}
              courseSlug={courseSlug}
              onActivated={handleGeneratedActivated}
            />
          )}

          {/* 内容为空但生成状态正常：平台尚未覆盖该 Day */}
          {lesson.sections.length === 0 && lesson.generation_status === "active" && (
            <p className="py-4 text-sm text-muted">该天暂无学习内容。</p>
          )}

          {/* 内容块（门禁容器：滚动进度按本元素底部是否进入视口测算） */}
          {lesson.sections.length > 0 && lesson.project_contract && (
            <p className="mb-3 text-xs text-secondary">参考节奏：回忆 5 分钟 · 讲解 15 分钟 · 核心编码 30 分钟 · 测试复盘 10 分钟</p>
          )}
          <div className="space-y-2" ref={contentRef}>
            {lesson.sections.map((section, index) => {
              const open = openIds.includes(section.chunk_id);
              return (
                <div key={section.chunk_id} className="reader-section">
                  <button
                    onClick={() => toggle(section.chunk_id)}
                    className="flex w-full items-start gap-2 py-4 text-left hover:bg-subtle"
                  >
                    <span className="mt-0.5 w-5 shrink-0 font-mono text-xs text-muted">
                      {index + 1}.
                    </span>
                    <Badge tone="neutral" className="shrink-0">
                      {section.section_label}
                    </Badge>
                    <span className="min-w-0 flex-1">
                      <span className="block text-base leading-snug font-medium text-ink">
                        {section.title}
                      </span>
                      {section.sub_types.length > 0 && (
                        <span className="mt-1 flex flex-wrap gap-1">
                          {section.sub_types.map((st) => (
                            <Badge key={st} tone="neutral">
                              {SUB_TYPE_LABEL[st] ?? st}
                            </Badge>
                          ))}
                        </span>
                      )}
                    </span>
                    <span className="mt-0.5 shrink-0 text-xs text-muted">
                      {section.char_count} 字
                      <span className="ml-1 inline-block w-3">{open ? "▾" : "▸"}</span>
                    </span>
                  </button>

                  {open && (
                    <div className="pt-1 pb-6">
                      <MarkdownView content={section.content} />
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {gated ? (
            <ReadingGateBadge gate={state} />
          ) : (
            <p className="mt-3 text-xs text-muted">
              读完后请切到「小测」完成本日练习 — 3 题全对即进入下一 Day，未通过会留在今天。
            </p>
          )}
          {onContinue && <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-5"><p className="text-xs text-secondary">实战自评单独记录，不替代小测成绩。</p><Button onClick={onContinue}>{lesson.project_contract ? "去做核心实战 →" : "查看小测 →"}</Button></div>}
          </div>
          <div hidden={view !== "practice"}>
          {lesson.sections.length > 0 && lesson.project_contract ? (
            <PracticePanel
              key={`${lesson.day}:${lesson.practice_evidence?.submitted_at ?? "new"}`}
              day={lesson.day}
              courseSlug={courseSlug}
              contract={lesson.project_contract}
              evidence={lesson.practice_evidence}
            />
          ) : <p className="text-sm text-secondary">本讲的实战内容尚未就绪，请先查看讲义。</p>}
          </div>
        </>
      )}
    </Card>
  );
}
