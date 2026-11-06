"use client";

/**
 * 小测面板：取题 → 作答 → 提交判分 → 展示逐题判定与下一步建议。
 *
 * 取题不暴露答案；提交后展示服务端的判定结果、依据和正确结论。
 *
 * 视觉（CHG-032）：判决配色收敛到 token（绿/琥珀/红只用于判分反馈），
 * 按钮走 Button 原语——「提交判分 / 进入下一天」是主 CTA，「重做 / 再测一次」降权。
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import DayGenerationPanel from "@/components/ai-learning/DayGenerationPanel";
import { buildDayOptions } from "@/components/ai-learning/dayOptions";
import { QuizGateLocked } from "@/components/learning/ReadingGate";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import ConfirmModal from "@/components/ui/ConfirmModal";
import Spinner from "@/components/ui/Spinner";
import Textarea from "@/components/ui/Textarea";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { knowledgePointMark } from "@/lib/knowledgePointMark";
import { getQuiz, submitQuiz } from "@/services/aiLearningService";
import { QuizGradeItem, QuizResponse, QuizSubmitResponse } from "@/types/aiLearning";

/** 判定结果的语义色调 */
const JUDGEMENT_TONES: Record<string, "green" | "amber" | "red" | "neutral"> = {
  正确: "green",
  部分正确: "amber",
  错误: "red",
  无法判定: "neutral",
};

/** 判定块的外观（按色调查表，避免 className 拼接冲突） */
const JUDGEMENT_CLASS: Record<string, string> = {
  green: "border-success-border bg-success-subtle text-success-strong",
  amber: "border-warning-border bg-warning-subtle text-warning-strong",
  red: "border-danger-border bg-danger-subtle text-danger-strong",
  neutral: "border-line bg-subtle text-secondary",
};

/** 原生 select 的统一外观（本期不做 Select 原语） */
const SELECT_CLASS =
  "rounded-md border border-line-strong bg-surface px-1.5 py-0.5 text-xs text-secondary " +
  "outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20 " +
  "disabled:opacity-50";

export default function QuizPanel({
  onSubmitted,
  maxUnlockedDay,
  gateMap,
  onGateSkip,
  onEnterNextDay,
  courseSlug = "agent-learning",
  allowGeneratedDays = true,
  focusDay,
  showDayNavigation = true,
}: {
  /** 提交判分成功后的回调，用于让看板刷新进度与小测成绩 */
  onSubmitted?: () => void;
  /** 门控上限，用于生成可切换的 Day 选项（不传则不显示切换器） */
  maxUnlockedDay?: number;
  /**
   * 阅读门禁状态表（CHG-030，按 Day 索引，由学习内容面板上报）。
   * 未通过的天在「读满时长 + 滑到底部」前不显示题目。
   */
  gateMap?: Record<number, ReadingGateState>;
  /**
   * 门禁跳过（CHG-047）：由锁定占位的「我已读完」按钮触发，
   * 交给看板统一执行「写盘 + 乐观解锁」。
   */
  onGateSkip?: (day: number) => void;
  /** 在确认弹框中点「进入下一天」后的回调（让看板把讲义也切过去） */
  onEnterNextDay?: (day: number) => void;
  courseSlug?: string;
  allowGeneratedDays?: boolean;
  focusDay?: number;
  showDayNavigation?: boolean;
}) {
  const [quiz, setQuiz] = useState<QuizResponse | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizSubmitResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** 「进入下一天」确认弹框的目标天；null = 未打开（CHG-030） */
  const [confirmNextDay, setConfirmNextDay] = useState<number | null>(null);

  /** 取题。不传 day 时由后端按「当前应练习的 Day」决定 */
  const loadQuiz = useCallback(async (day?: number) => {
    try {
      setQuiz(await getQuiz(day, courseSlug));
      setError(null);
      setResult(null);
      setAnswers({});
    } catch (err) {
      setError(err instanceof Error ? err.message : "获取小测失败");
    } finally {
      setLoading(false);
    }
  }, [courseSlug]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await getQuiz(focusDay, courseSlug);
        if (cancelled) return;
        setQuiz(data);
        setError(null);
        setResult(null);
        setAnswers({});
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "获取小测失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [courseSlug, focusDay]);

  /**
   * 生成内容生效后的回调：重新取题（此时新 Day 已有题目），
   * 并通知看板刷新进度——门控上限会随之一并前进。
   */
  const handleGeneratedActivated = useCallback(async () => {
    setLoading(true);
    await loadQuiz(focusDay);
    onSubmitted?.();
  }, [loadQuiz, focusDay, onSubmitted]);

  const answeredCount = Object.values(answers).filter((v) => v.trim()).length;
  const allAnswered =
    !!quiz && quiz.questions.length > 0 && answeredCount === quiz.questions.length;

  // ==================== 阅读门禁（CHG-030）====================
  // 只有「尚未通过的当前学习天」受门禁约束；回看已通过的天直接可练。
  // 门禁状态由学习内容面板上报；未上报（讲义还没加载）视为未解锁。
  const quizGated = !!quiz && quiz.day > (maxUnlockedDay ?? 0);
  const quizGate = quiz ? gateMap?.[quiz.day] : undefined;
  const quizLocked = quizGated && !quizGate?.unlocked && !result;

  /** 弹框确认后进入下一天：取新一天的题，并通知看板把讲义也切过去 */
  const handleConfirmNextDay = () => {
    if (confirmNextDay === null) return;
    const target = confirmNextDay;
    setConfirmNextDay(null);
    setLoading(true);
    if (focusDay === undefined) void loadQuiz(target);
    onEnterNextDay?.(target);
  };

  /** 可切换的 Day：与学习面板共用同一规则，便于回头重练旧 Day */
  const dayOptions = useMemo(
    () => buildDayOptions(maxUnlockedDay, quiz?.day),
    [maxUnlockedDay, quiz?.day],
  );

  const handleSubmit = async () => {
    if (!quiz) return;
    setSubmitting(true);
    setError(null);
    try {
      const payload = quiz.questions.map((q) => ({
        question_index: q.index,
        answer: answers[q.index] ?? "",
      }));
      setResult(await submitQuiz(quiz.day, payload, courseSlug));
      onSubmitted?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Card
      title="小测"
      className="reader-panel"
      actions={
        showDayNavigation && quiz &&
        dayOptions.length > 1 && (
          <select
            value={quiz.day}
            disabled={loading}
            onChange={(e) => {
              setLoading(true);
              void loadQuiz(Number(e.target.value));
            }}
            className={SELECT_CLASS}
            title="切换要练习的 Day"
          >
            {dayOptions.map((d) => (
              <option key={d} value={d}>
                Day {d}
              </option>
            ))}
          </select>
        )
      }
    >
      <p className="mb-3 flex items-center gap-2 text-xs text-muted">
        {quiz && (
          <>
            <span>
              Day {quiz.day} · {quiz.questions.length} 题
            </span>
            {!quiz.all_done && <Badge tone="blue">当前学习日</Badge>}
          </>
        )}
      </p>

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

      {/* 该天没有题目：区分「内容尚未就绪」与「该天本就无题」 */}
      {!loading &&
        quiz &&
        quiz.questions.length === 0 &&
        (quiz.generation_status === "active" ? (
          <p className="py-4 text-sm text-muted">
            该 Day 暂无小测题目。
            <button
              onClick={() => {
                setLoading(true);
                void loadQuiz();
              }}
              className="ml-2 text-primary hover:underline"
            >
              重新取题
            </button>
          </p>
        ) : allowGeneratedDays ? (
          <div className="mb-3">
            <DayGenerationPanel
              key={quiz.day}
              day={quiz.day}
              courseSlug={courseSlug}
              onActivated={handleGeneratedActivated}
            />
          </div>
        ) : (
          <p className="py-4 text-sm text-muted">该 Day 暂无小测题目。</p>
        ))}

      {/* 已通过全部已生成的课程：转入「生成下一日」入口 */}
      {!loading && allowGeneratedDays && quiz?.all_done && (
        <div className="mb-3 space-y-2">
          <Banner tone="success">
            🎉 你已通过全部已生成的课程（截至 Day {quiz.day}）。可先生成 Day {quiz.day + 1}{" "}
            继续学习，或先处理「到期复习」。
          </Banner>
          <DayGenerationPanel
            key={quiz.day + 1}
            day={quiz.day + 1}
            courseSlug={courseSlug}
            onActivated={handleGeneratedActivated}
          />
        </div>
      )}

      {/* 25 天全部通过 */}
      {!loading && quiz?.all_done && quiz.day >= 25 && (
        <Banner tone="success" className="mb-3">
          🎉 25 天课程已全部通过，无需再生成新内容。
        </Banner>
      )}

      {/* 阅读门禁未满足：题目区整体替换为锁定占位（CHG-030；CHG-047 加入跳过按钮） */}
      {!loading && quiz && quiz.questions.length > 0 && quizLocked && (
        <QuizGateLocked
          day={quiz.day}
          gate={quizGate}
          onSkip={onGateSkip ? () => onGateSkip(quiz.day) : undefined}
        />
      )}

      {!loading && quiz && quiz.questions.length > 0 && !quizLocked && (
        <>
          {!quiz.all_done && <p className="mb-4 text-xs text-secondary">{quiz.note}</p>}

          <ol className="mb-4 space-y-4">
            {quiz.questions.map((q) => {
              const grade: QuizGradeItem | undefined = result?.items.find(
                (it) => it.question_index === q.index,
              );
              const point = knowledgePointMark(q.knowledge_point, q.index);
              return (
                <li key={q.chunk_id} className="rounded-lg border border-line p-3">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <Badge tone="neutral" className="font-mono">
                      第 {q.index} 题
                    </Badge>
                    <Badge tone="neutral">{point.label}</Badge>
                    {point.name && (
                      <span className="text-xs text-secondary">{point.name}</span>
                    )}
                  </div>
                  <p id={`public-question-${q.index}`} className="mb-3 text-[15px] leading-7 whitespace-pre-wrap text-ink">
                    {q.content}
                  </p>

                  {q.has_options ? (
                    <div className="space-y-2" role="radiogroup" aria-labelledby={`public-question-${q.index}`}>
                      {q.options.map((opt) => {
                        const chosen = answers[q.index] === opt.key;
                        return (
                          <label
                            key={opt.key}
                            className={`flex cursor-pointer items-start gap-2 rounded-lg border-2 px-3 py-2.5 text-sm transition-colors ${
                              chosen
                                ? "border-primary bg-primary-subtle"
                                : "border-line bg-surface hover:bg-subtle"
                            }`}
                          >
                            <input
                              type="radio"
                              name={`q-${q.index}`}
                              checked={chosen}
                              disabled={!!result}
                              onChange={() =>
                                setAnswers((prev) => ({
                                  ...prev,
                                  [q.index]: opt.key,
                                }))
                              }
                              className="mt-0.5 h-4 w-4 accent-primary"
                            />
                            <span className="text-ink">
                              <strong>{opt.key}.</strong> {opt.text}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <Textarea
                      aria-labelledby={`public-question-${q.index}`}
                      value={answers[q.index] ?? ""}
                      disabled={!!result}
                      onChange={(e) =>
                        setAnswers((prev) => ({ ...prev, [q.index]: e.target.value }))
                      }
                      placeholder="简答题：请写出你的答案与理由…"
                      rows={3}
                    />
                  )}

                  {grade &&
                    (() => {
                      const tone = JUDGEMENT_TONES[grade.judgement] ?? "neutral";
                      return (
                        <div
                          className={`mt-3 rounded-lg border p-3 text-sm ${JUDGEMENT_CLASS[tone]}`}
                        >
                          <p className="mb-1 font-medium">
                            判定：{grade.judgement}
                            {grade.reason_type && grade.reason_type !== "无" && (
                              <span className="ml-2 text-xs font-normal">
                                （{grade.reason_type}）
                              </span>
                            )}
                          </p>
                          {grade.basis && (
                            <p className="mb-1 text-xs leading-relaxed">
                              <strong>依据：</strong>
                              {grade.basis}
                            </p>
                          )}
                          {grade.correct_conclusion && (
                            <p className="text-xs leading-relaxed">
                              <strong>正确结论：</strong>
                              {grade.correct_conclusion}
                            </p>
                          )}
                        </div>
                      );
                    })()}
                </li>
              );
            })}
          </ol>

          {result ? (
            <div className="rounded-lg border border-primary-border bg-primary-subtle p-4">
              <p role="status" aria-live="polite" className="mb-1 text-lg font-semibold text-ink">
                得分：{result.score} / {result.total}
                <span className="ml-3 text-sm font-normal text-primary">
                  已判定 {result.judged} 题
                </span>
              </p>
              {result.next_action && (
                <p className="mb-2 text-sm text-secondary">{result.next_action}</p>
              )}
              <p className="text-xs text-secondary">
                {result.persisted > 0
                  ? `已写入错题本 ${result.persisted} 条`
                  : "无新增错题"}
              </p>
              {result.persist_error && (
                <p className="mt-1 text-xs text-danger">⚠️ 错题落库失败：{result.persist_error}</p>
              )}

              {result.score >= result.total && result.day < 25 && (
                <p className="mt-2 text-xs text-secondary">
                  ⏳ 系统已在后台预生成 Day {result.day + 1} 的课程内容，进入后通常无需等待；
                  若仍在生成，页面会实时显示进度。
                </p>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-2">
                {result.next_day ? (
                  <Button onClick={() => setConfirmNextDay(result.next_day as number)}>
                    满分通过 · 进入 Day {result.next_day} →
                  </Button>
                ) : (
                  <span className="text-xs text-secondary">
                    {result.score >= result.total
                      ? `已满分。Day ${result.day + 1} 的内容需要先生成并确认。`
                      : "未满分，按策略需先巩固本日内容。"}
                  </span>
                )}
                <Button
                  variant="secondary"
                  onClick={() => {
                    setLoading(true);
                    void loadQuiz(result.next_day ?? undefined);
                  }}
                >
                  {result.next_day ? `重做 Day ${result.day}` : "再测一次"}
                </Button>
              </div>

              {/* 满分通过但下一日没有内容：就地提供生成入口。
                  当 quiz.all_done 为真时，上方横幅已经渲染了同一个 Day 的面板，
                  此处跳过，避免出现两张相同的生成卡片。 */}
              {!result.next_day &&
                result.score >= result.total &&
                allowGeneratedDays &&
                !quiz?.all_done && (
                  <div className="mt-3">
                    <DayGenerationPanel
                      key={result.day + 1}
                      day={result.day + 1}
                      courseSlug={courseSlug}
                      onActivated={handleGeneratedActivated}
                    />
                  </div>
                )}
            </div>
          ) : (
            <div className="flex items-center gap-3">
              <Button
                loading={submitting}
                disabled={!allAnswered}
                onClick={handleSubmit}
                title={allAnswered ? "" : "请先作答全部题目"}
              >
                {submitting ? "判分中…" : "提交判分"}
              </Button>
              <span className="text-xs text-secondary">
                已作答 {answeredCount} / {quiz.questions.length}
              </span>
            </div>
          )}
        </>
      )}

      {/* 「进入下一天」确认弹框（CHG-030）：满分通过后须经确认才推进 */}
      <ConfirmModal
        open={confirmNextDay !== null}
        title={`🎉 恭喜满分通过 Day ${quiz?.day ?? ""}！`}
        confirmText={confirmNextDay !== null ? `进入 Day ${confirmNextDay}` : "确认"}
        cancelText="再看看今天的内容"
        onConfirm={handleConfirmNextDay}
        onCancel={() => setConfirmNextDay(null)}
      >
        <p>
          今天的课程已完成。Day {confirmNextDay} 的课程内容
          {result?.next_day ? "已就绪" : "正在后台生成"}，确认后将为你切换到新的一天。
        </p>
      </ConfirmModal>
    </Card>
  );
}
