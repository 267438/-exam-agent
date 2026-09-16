"use client";

/**
 * 小测面板：取题 → 单选作答 → 提交判分 → 展示逐题对错与解析。
 *
 * ★ 与平台课的区别：通过标准是 **2/3**（不是满分），文案写「答对 2 题即可进入下一天」。
 */

import { useEffect, useState } from "react";

import ConfirmModal from "@/components/ConfirmModal";
import { QuizGateLocked } from "@/components/learning/ReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { getQuiz, submitQuiz } from "@/services/customCourseService";
import { QuizSubmitResult, QuizView } from "@/types/customCourse";

export default function QuizPanel({
  courseId,
  day,
  onSubmitted,
  onPassed,
  maxUnlockedDay,
  gateMap,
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
}) {
  const [quiz, setQuiz] = useState<QuizView | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizSubmitResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** 「进入下一天」确认弹框的目标天；null = 未打开（CHG-030） */
  const [confirmNextDay, setConfirmNextDay] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setResult(null);
    setAnswers({});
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
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <h2 className="text-lg font-semibold text-gray-800">📝 小测</h2>
      {/* 静态信息收敛为标题下一行 meta 文本，不与标题抢层级 */}
      <p className="mt-0.5 mb-3 text-xs text-gray-400">答对 2 题即可进入下一天</p>

      {error && (
        <div className="mb-3 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          ❌ {error}
        </div>
      )}

      {loading && <p className="text-sm text-gray-400 py-4">加载中…</p>}

      {!loading && !quiz && !error && (
        <p className="text-sm text-gray-400 py-4">本日暂不可作答。</p>
      )}

      {/* 阅读门禁未满足：题目区整体替换为锁定占位（CHG-030） */}
      {!loading && quiz && quiz.questions.length > 0 && quizLocked && (
        <QuizGateLocked day={day} gate={quizGate} />
      )}

      {!loading && quiz && quiz.questions.length > 0 && !quizLocked && (
        <>
          <ol className="space-y-4 mb-4">
            {quiz.questions.map((q) => {
              const grade = result?.items.find((it) => it.question_index === q.index);
              return (
                <li key={q.index} className="border border-gray-200 rounded-lg p-3">
                  <span className="inline-block text-xs font-mono px-1.5 py-0.5 rounded bg-gray-100 text-gray-600 mb-2">
                    第 {q.index} 题
                  </span>
                  <p className="text-[15px] leading-7 text-gray-900 whitespace-pre-wrap mb-3">{q.question}</p>

                  <div className="space-y-2">
                    {q.options.map((opt) => {
                      const chosen = answers[q.index] === opt.key;
                      const isCorrect = grade && grade.answer === opt.key;
                      const isWrongChoice =
                        grade && chosen && !grade.correct && grade.answer !== opt.key;
                      return (
                        <label
                          key={opt.key}
                          className={`flex items-start gap-2 text-sm rounded-lg px-3 py-2.5 border-2 transition-colors ${
                            isCorrect
                              ? "bg-green-50 border-green-500"
                              : isWrongChoice
                                ? "bg-red-50 border-red-400"
                                : chosen
                                  ? "bg-blue-50/60 border-blue-600"
                                  : "bg-white border-gray-200 hover:bg-gray-50"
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
                            className="mt-0.5 h-4 w-4 accent-blue-600"
                          />
                          <span className="text-gray-800">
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
                          ? "bg-green-50 border-green-200 text-green-800"
                          : "bg-red-50 border-red-200 text-red-800"
                      }`}
                    >
                      <p className="font-medium mb-1">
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
                  ? "bg-green-50 border-green-200"
                  : "bg-amber-50 border-amber-200"
              }`}
            >
              <p
                className={`text-lg font-semibold mb-1 ${
                  result.passed ? "text-green-800" : "text-amber-800"
                }`}
              >
                得分：{result.score} / {result.total}
                <span className="ml-3 text-sm font-normal">
                  {result.passed ? "✅ 已通过，可进入下一天" : "再答对一点就能通过"}
                </span>
              </p>
              {result.passed ? (
                <div className="text-xs text-green-700 space-y-1">
                  <p>
                    当前进度：Day {result.current_day}
                    {result.current_day > day && "（已解锁下一天）"}
                  </p>
                  {result.current_day > day && (
                    <>
                      <p>⏳ Day {result.current_day} 的讲义已在后台预生成，进入后通常无需等待。</p>
                      <button
                        onClick={() => setConfirmNextDay(result.current_day)}
                        className="mt-1 px-3 py-1.5 text-xs bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors"
                      >
                        进入 Day {result.current_day} →
                      </button>
                    </>
                  )}
                </div>
              ) : (
                <p className="text-xs text-amber-700">
                  未通过，请重读讲义后再测（仍是同一套题）。
                </p>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-3">
              <button
                onClick={handleSubmit}
                disabled={submitting || !allAnswered}
                className="px-5 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                title={allAnswered ? "" : "请先作答全部题目"}
              >
                {submitting ? "判分中…" : "提交"}
              </button>
              <span className="text-xs text-gray-500">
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
    </section>
  );
}
