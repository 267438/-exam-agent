"use client";

/**
 * 小测面板：取题 → 单选作答 → 提交判分 → 展示逐题对错与解析。
 *
 * ★ 与平台课的区别：通过标准是 **2/3**（不是满分），文案写「答对 2 题即可进入下一天」。
 */

import { useEffect, useState } from "react";

import { getQuiz, submitQuiz } from "@/services/customCourseService";
import { QuizSubmitResult, QuizView } from "@/types/customCourse";

export default function QuizPanel({
  courseId,
  day,
  onSubmitted,
  onPassed,
}: {
  courseId: number;
  day: number;
  /** 判分成功后回调（刷新看板进度） */
  onSubmitted?: () => void;
  /** 通过且解锁下一天时回调，参数为新的 current_day */
  onPassed?: (nextDay: number) => void;
}) {
  const [quiz, setQuiz] = useState<QuizView | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizSubmitResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      if (res.passed && res.current_day > day) {
        onPassed?.(res.current_day);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-baseline justify-between mb-3">
        <h2 className="text-lg font-semibold text-gray-800">📝 小测</h2>
        <span className="text-xs text-gray-500">答对 2 题即可进入下一天</span>
      </div>

      {error && (
        <div className="mb-3 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          ❌ {error}
        </div>
      )}

      {loading && <p className="text-sm text-gray-400 py-4">加载中…</p>}

      {!loading && !quiz && !error && (
        <p className="text-sm text-gray-400 py-4">本日暂不可作答。</p>
      )}

      {!loading && quiz && quiz.questions.length > 0 && (
        <>
          <ol className="space-y-4 mb-4">
            {quiz.questions.map((q) => {
              const grade = result?.items.find((it) => it.question_index === q.index);
              return (
                <li key={q.index} className="border border-gray-200 rounded-lg p-3">
                  <span className="inline-block text-xs font-mono px-1.5 py-0.5 rounded bg-gray-100 text-gray-600 mb-2">
                    第 {q.index} 题
                  </span>
                  <p className="text-sm text-gray-800 whitespace-pre-wrap mb-3">{q.question}</p>

                  <div className="space-y-1.5">
                    {q.options.map((opt) => {
                      const chosen = answers[q.index] === opt.key;
                      const isCorrect = grade && grade.answer === opt.key;
                      const isWrongChoice =
                        grade && chosen && !grade.correct && grade.answer !== opt.key;
                      return (
                        <label
                          key={opt.key}
                          className={`flex items-start gap-2 text-sm rounded-lg px-3 py-2 border transition-colors ${
                            isCorrect
                              ? "bg-green-50 border-green-300"
                              : isWrongChoice
                                ? "bg-red-50 border-red-300"
                                : chosen
                                  ? "bg-blue-50 border-blue-300"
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
                            className="mt-0.5"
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
                <p className="text-xs text-green-700">
                  当前进度：Day {result.current_day}
                  {result.current_day > day && "（已解锁下一天，点击左侧导航继续）"}
                </p>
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
                className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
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
    </section>
  );
}
