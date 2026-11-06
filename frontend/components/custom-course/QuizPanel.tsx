"use client";

/**
 * 小测面板：取题 → 单选作答 → 提交判分 → 展示逐题对错与解析。
 *
 * ★ 与平台课的区别：通过标准是 **2/3**（不是满分），文案写「答对 2 题即可进入下一天，未答对 2 题留在今天」。
 *
 * 视觉（CHG-032）：对错/通过配色收敛到 token；按钮走 Button 原语。
 */

import { useEffect, useState } from "react";

import { QuizGateLocked } from "@/components/learning/ReadingGate";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import ConfirmModal from "@/components/ui/ConfirmModal";
import Spinner from "@/components/ui/Spinner";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { knowledgePointMark } from "@/lib/knowledgePointMark";
import { getQuiz, submitQuiz } from "@/services/customCourseService";
import { QuizSubmitResult, QuizView } from "@/types/customCourse";

export default function QuizPanel({
  courseId,
  day,
  onSubmitted,
  onPassed,
  maxUnlockedDay,
  gateMap,
  onGateSkip,
}: {
  courseId: number;
  day: number;
  /** 判分成功后回调（刷新看板进度） */
  onSubmitted?: () => void;
  /** 通过且在弹框中确认「进入下一天」后回调，参数为新的 current_day */
  onPassed?: (nextDay: number) => void;
  /** 已通过的最大天数：day <= maxUnlockedDay 为复习重测，不设阅读门禁 */
  maxUnlockedDay?: number;
  /** 阅读门禁状态表（CHG-030，按 Day 索引，由讲义面板上报） */
  gateMap?: Record<number, ReadingGateState>;
  /**
   * 门禁跳过（CHG-047）：由锁定占位的「我已读完」按钮触发，
   * 交给看板统一执行「写盘 + 乐观解锁」。
   */
  onGateSkip?: (day: number) => void;
}) {
  const [quiz, setQuiz] = useState<QuizView | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizSubmitResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** 「进入下一天」确认弹框的目标天；null = 未打开（CHG-030） */
  const [confirmNextDay, setConfirmNextDay] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    getQuiz(courseId, day)
      .then((data) => {
        if (!cancelled) setQuiz(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setQuiz(null);
          setError(err instanceof Error ? err.message : "获取小测失败");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [courseId, day]);

  const answeredCount = Object.values(answers).filter((v) => v.trim()).length;
  const allAnswered =
    !!quiz && quiz.questions.length > 0 && answeredCount === quiz.questions.length;

  // ==================== 阅读门禁（CHG-030）====================
  // 只有「尚未通过的当前学习天」受门禁约束；已通过的天复习重测直接可答。
  const quizGated = !!quiz && day > (maxUnlockedDay ?? 0);
  const quizGate = gateMap?.[day];
  const quizLocked = quizGated && !quizGate?.unlocked && !result;

  const handleSubmit = async () => {
    if (!quiz) return;
    setSubmitting(true);
    setError(null);
    try {
      const payload = quiz.questions.map((q) => ({
        question_index: q.index,
        answer: answers[q.index] ?? "",
      }));
      const res = await submitQuiz(courseId, day, payload);
      setResult(res);
      onSubmitted?.();
      // 通过后不直接跳天：先弹确认框，用户点确认才进入下一天（CHG-030）。
      // 后端已在本请求里后台预生成下一天讲义，确认时通常已就绪。
      if (res.passed && res.current_day > day) {
        setConfirmNextDay(res.current_day);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败");
    } finally {
      setSubmitting(false);
    }
  };

  /** 弹框确认后进入下一天 */
  const handleConfirmNextDay = () => {
    if (confirmNextDay === null) return;
    const target = confirmNextDay;
    setConfirmNextDay(null);
    onPassed?.(target);
  };

  return (
    <Card title="小测" className="reader-panel">
      {/* 静态信息收敛为标题下一行 meta 文本，不与标题抢层级 */}
      <p className="mb-3 text-xs text-muted">答对 2 题即可进入下一天，未答对 2 题留在今天</p>

      {error && (
        <Banner tone="danger" className="mb-3">
          {error}
        </Banner>
      )}

      {loading && (
        <p className="flex items-center gap-2 py-4 text-sm text-muted">
          <Spinner size="md" />
          加载中…
        </p>
      )}

      {!loading && !quiz && !error && (
        <p className="py-4 text-sm text-muted">本日暂不可作答。</p>
      )}

      {/* 阅读门禁未满足：题目区整体替换为锁定占位（CHG-030；CHG-047 加入跳过按钮） */}
      {!loading && quiz && quiz.questions.length > 0 && quizLocked && (
        <QuizGateLocked
          day={day}
          gate={quizGate}
          onSkip={onGateSkip ? () => onGateSkip(day) : undefined}
        />
      )}

      {!loading && quiz && quiz.questions.length > 0 && !quizLocked && (
        <>
          <ol className="mb-4 space-y-4">
            {quiz.questions.map((q) => {
              const grade = result?.items.find((it) => it.question_index === q.index);
              const point = knowledgePointMark(q.knowledge_point, q.index);
              return (
                <li key={q.index} className="rounded-lg border border-line p-3">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <Badge tone="neutral" className="font-mono">
                      第 {q.index} 题
                    </Badge>
                    <Badge tone="neutral">{point.label}</Badge>
                    {point.name && (
                      <span className="text-xs text-secondary">{point.name}</span>
                    )}
                  </div>
                  <p id={`custom-question-${q.index}`} className="mb-3 text-[15px] leading-7 whitespace-pre-wrap text-ink">
                    {q.question}
                  </p>

                  <div className="space-y-2" role="radiogroup" aria-labelledby={`custom-question-${q.index}`}>
                    {q.options.map((opt) => {
                      const chosen = answers[q.index] === opt.key;
                      const isCorrect = grade && grade.answer === opt.key;
                      const isWrongChoice =
                        grade && chosen && !grade.correct && grade.answer !== opt.key;
                      return (
                        <label
                          key={opt.key}
                          className={`flex items-start gap-2 rounded-lg border-2 px-3 py-2.5 text-sm transition-colors ${
                            isCorrect
                              ? "border-success bg-success-subtle"
                              : isWrongChoice
                                ? "border-danger bg-danger-subtle"
                                : chosen
                                  ? "border-primary bg-primary-subtle"
                                  : "border-line bg-surface hover:bg-subtle"
                          } ${result ? "cursor-default" : "cursor-pointer"}`}
                        >
                          <input
                            type="radio"
                            name={`cq-${q.index}`}
                            checked={chosen}
                            disabled={!!result}
                            onChange={() =>
                              setAnswers((prev) => ({ ...prev, [q.index]: opt.key }))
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

                  {grade && (
                    <div
                      className={`mt-3 rounded-lg border p-3 text-xs ${
                        grade.correct
                          ? "border-success-border bg-success-subtle text-success-strong"
                          : "border-danger-border bg-danger-subtle text-danger-strong"
                      }`}
                    >
                      <p className="mb-1 font-medium">
                        判定：{grade.correct ? "正确" : "错误"}（正确答案 {grade.answer}）
                      </p>
                      {grade.explanation && <p className="leading-relaxed">{grade.explanation}</p>}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>

          {result ? (
            <div
              className={`rounded-lg border p-4 ${
                result.passed
                  ? "border-success-border bg-success-subtle"
                  : "border-warning-border bg-warning-subtle"
              }`}
            >
              <p
                role="status"
                aria-live="polite"
                className={`mb-1 text-lg font-semibold ${
                  result.passed ? "text-success-strong" : "text-warning-strong"
                }`}
              >
                得分：{result.score} / {result.total}
                <span className="ml-3 text-sm font-normal">
                  {result.passed ? "✅ 已通过，可进入下一天" : "再答对一点就能通过"}
                </span>
              </p>
              {result.passed ? (
                <div className="space-y-1 text-xs text-success-strong">
                  <p>
                    当前进度：Day {result.current_day}
                    {result.current_day > day && "（已解锁下一天）"}
                  </p>
                  {result.current_day > day && (
                    <>
                      <p>⏳ Day {result.current_day} 的讲义已在后台预生成，进入后通常无需等待。</p>
                      <Button
                        size="sm"
                        className="mt-1"
                        onClick={() => setConfirmNextDay(result.current_day)}
                      >
                        进入 Day {result.current_day} →
                      </Button>
                    </>
                  )}
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="text-xs text-warning-strong">
                    未通过，留在今天。再测时，做错的题若还有备用会换成新题，做对的题保持不动。
                  </p>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      setResult(null);
                      setAnswers({});
                      setError(null);
                      setLoading(true);
                      getQuiz(courseId, day)
                        .then((data) => setQuiz(data))
                        .catch((err) => {
                          setQuiz(null);
                          setError(err instanceof Error ? err.message : "获取小测失败");
                        })
                        .finally(() => setLoading(false));
                    }}
                  >
                    再测一次
                  </Button>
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
                {submitting ? "判分中…" : "提交"}
              </Button>
              <span className="text-xs text-secondary">
                已作答 {answeredCount} / {quiz.questions.length}
              </span>
            </div>
          )}
        </>
      )}

      {/* 「进入下一天」确认弹框（CHG-030）：通过后须经确认才推进 */}
      <ConfirmModal
        open={confirmNextDay !== null}
        title={`🎉 恭喜通过 Day ${day}！`}
        confirmText={confirmNextDay !== null ? `进入 Day ${confirmNextDay}` : "确认"}
        cancelText="再看看今天的内容"
        onConfirm={handleConfirmNextDay}
        onCancel={() => setConfirmNextDay(null)}
      >
        <p>
          今天的课程已完成。Day {confirmNextDay} 的讲义已在后台预生成，
          确认后将为你切换到新的一天。
        </p>
      </ConfirmModal>
    </Card>
  );
}
