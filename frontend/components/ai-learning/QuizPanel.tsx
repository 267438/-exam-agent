"use client";

/**
 * 小测面板：取题 → 作答 → 提交判分 → 展示逐题判定与下一步建议。
 *
 * 注意：笔记原文不含标准答案，判分由后端对照该 Day 知识点原文执行，
 * 因此界面上不会出现"正确答案"，只有判定结果与依据。
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import DayGenerationPanel from "@/components/ai-learning/DayGenerationPanel";
import { buildDayOptions } from "@/components/ai-learning/dayOptions";
import { getQuiz, submitQuiz } from "@/services/aiLearningService";
import { QuizGradeItem, QuizResponse, QuizSubmitResponse } from "@/types/aiLearning";

/** 判定结果对应的配色 */
const JUDGEMENT_STYLE: Record<string, string> = {
  正确: "bg-green-50 border-green-200 text-green-800",
  部分正确: "bg-amber-50 border-amber-200 text-amber-800",
  错误: "bg-red-50 border-red-200 text-red-800",
  无法判定: "bg-gray-50 border-gray-200 text-gray-600",
};

export default function QuizPanel({
  onSubmitted,
  maxUnlockedDay,
}: {
  /** 提交判分成功后的回调，用于让看板刷新进度与小测成绩 */
  onSubmitted?: () => void;
  /** 门控上限，用于生成可切换的 Day 选项（不传则不显示切换器） */
  maxUnlockedDay?: number;
}) {
  const [quiz, setQuiz] = useState<QuizResponse | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizSubmitResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** 取题。不传 day 时由后端按「当前应练习的 Day」决定 */
  const loadQuiz = useCallback(async (day?: number) => {
    setLoading(true);
    setError(null);
    setResult(null);
    setAnswers({});
    try {
      setQuiz(await getQuiz(day));
    } catch (err) {
      setError(err instanceof Error ? err.message : "获取小测失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadQuiz();
  }, [loadQuiz]);

  /**
   * 生成内容生效后的回调：重新取题（此时新 Day 已有题目），
   * 并通知看板刷新进度——门控上限会随之一并前进。
   */
  const handleGeneratedActivated = useCallback(async () => {
    await loadQuiz();
    onSubmitted?.();
  }, [loadQuiz, onSubmitted]);

  const answeredCount = Object.values(answers).filter((v) => v.trim()).length;
  const allAnswered =
    !!quiz && quiz.questions.length > 0 && answeredCount === quiz.questions.length;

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
      setResult(await submitQuiz(quiz.day, payload));
      onSubmitted?.();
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
        {quiz && (
          <span className="flex items-center gap-2 text-sm text-gray-500">
            {dayOptions.length > 1 && (
              <select
                value={quiz.day}
                disabled={loading}
                onChange={(e) => loadQuiz(Number(e.target.value))}
                className="text-xs border border-gray-300 rounded px-1.5 py-0.5 text-gray-600 bg-white disabled:opacity-50"
                title="切换要练习的 Day"
              >
                {dayOptions.map((d) => (
                  <option key={d} value={d}>
                    Day {d}
                  </option>
                ))}
              </select>
            )}
            <span>{quiz.questions.length} 题</span>
            {!quiz.all_done && (
              <span className="text-xs px-1.5 py-0.5 rounded bg-blue-50 text-blue-600 border border-blue-200">
                当前学习日
              </span>
            )}
          </span>
        )}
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

      {/* 该天没有题目：区分「内容尚未就绪」与「该天本就无题」 */}
      {!loading &&
        quiz &&
        quiz.questions.length === 0 &&
        (quiz.generation_status === "active" ? (
          <p className="text-sm text-gray-400 py-4">
            该 Day 暂无小测题目。
            <button
              onClick={() => loadQuiz()}
              className="ml-2 text-blue-600 hover:underline"
            >
              重新取题
            </button>
          </p>
        ) : (
          <div className="mb-3">
            <DayGenerationPanel day={quiz.day} onActivated={handleGeneratedActivated} />
          </div>
        ))}

      {/* 已通过全部已生成的课程：转入「生成下一日」入口 */}
      {!loading && quiz?.all_done && quiz.day < 25 && (
        <div className="mb-3 space-y-2">
          <div className="text-sm bg-green-50 border border-green-200 text-green-700 rounded-lg px-3 py-2">
            🎉 你已通过全部已生成的课程（截至 Day {quiz.day}）。可先生成 Day{" "}
            {quiz.day + 1} 继续学习，或先处理「到期复习」。
          </div>
          <DayGenerationPanel day={quiz.day + 1} onActivated={handleGeneratedActivated} />
        </div>
      )}

      {/* 25 天全部通过 */}
      {!loading && quiz?.all_done && quiz.day >= 25 && (
        <div className="mb-3 text-sm bg-green-50 border border-green-200 text-green-700 rounded-lg px-3 py-2">
          🎉 25 天课程已全部通过，无需再生成新内容。
        </div>
      )}

      {!loading && quiz && quiz.questions.length > 0 && (
        <>
          {!quiz.all_done && (
            <p className="text-xs text-gray-500 mb-4">{quiz.note}</p>
          )}

          <ol className="space-y-4 mb-4">
            {quiz.questions.map((q) => {
              const grade: QuizGradeItem | undefined = result?.items.find(
                (it) => it.question_index === q.index,
              );
              return (
                <li key={q.chunk_id} className="border border-gray-200 rounded-lg p-3">
                  <div className="flex items-start gap-2 mb-2">
                    <span className="shrink-0 text-xs font-mono px-1.5 py-0.5 rounded bg-gray-100 text-gray-600">
                      第 {q.index} 题
                    </span>
                  </div>
                  <p className="text-sm text-gray-800 whitespace-pre-wrap mb-3">
                    {q.content}
                  </p>

                  {q.has_options ? (
                    <div className="space-y-1.5">
                      {q.options.map((opt) => {
                        const chosen = answers[q.index] === opt.key;
                        return (
                          <label
                            key={opt.key}
                            className={`flex items-start gap-2 text-sm rounded-lg px-3 py-2 cursor-pointer border transition-colors ${
                              chosen
                                ? "bg-blue-50 border-blue-300"
                                : "bg-white border-gray-200 hover:bg-gray-50"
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
                              className="mt-0.5"
                            />
                            <span className="text-gray-800">
                              <strong>{opt.key}.</strong> {opt.text}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <textarea
                      value={answers[q.index] ?? ""}
                      disabled={!!result}
                      onChange={(e) =>
                        setAnswers((prev) => ({ ...prev, [q.index]: e.target.value }))
                      }
                      placeholder="简答题：请写出你的答案与理由…"
                      rows={3}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-gray-50"
                    />
                  )}

                  {grade && (
                    <div
                      className={`mt-3 rounded-lg border p-3 text-sm ${
                        JUDGEMENT_STYLE[grade.judgement] ??
                        JUDGEMENT_STYLE["无法判定"]
                      }`}
                    >
                      <p className="font-medium mb-1">
                        判定：{grade.judgement}
                        {grade.reason_type && grade.reason_type !== "无" && (
                          <span className="ml-2 text-xs font-normal">
                            （{grade.reason_type}）
                          </span>
                        )}
                      </p>
                      {grade.basis && (
                        <p className="text-xs leading-relaxed mb-1">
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
                  )}
                </li>
              );
            })}
          </ol>

          {result ? (
            <div className="rounded-lg bg-blue-50 border border-blue-200 p-4">
              <p className="text-lg font-semibold text-blue-800 mb-1">
                得分：{result.score} / {result.total}
                <span className="ml-3 text-sm font-normal text-blue-600">
                  已判定 {result.judged} 题
                </span>
              </p>
              {result.next_action && (
                <p className="text-sm text-blue-700 mb-2">{result.next_action}</p>
              )}
              <p className="text-xs text-blue-600">
                {result.persisted > 0
                  ? `已写入错题本 ${result.persisted} 条`
                  : "无新增错题"}
              </p>
              {result.persist_error && (
                <p className="text-xs text-red-600 mt-1">
                  ⚠️ 错题落库失败：{result.persist_error}
                </p>
              )}
              <div className="mt-3 flex items-center gap-2">
                {result.next_day ? (
                  <button
                    onClick={() => loadQuiz(result.next_day as number)}
                    className="text-sm px-4 py-1.5 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors"
                  >
                    满分通过 · 进入 Day {result.next_day} →
                  </button>
                ) : (
                  <span className="text-xs text-blue-600">
                    {result.score >= result.total
                      ? `已满分。Day ${result.day + 1} 的内容需要先生成并确认。`
                      : "未满分，按策略需先巩固本日内容。"}
                  </span>
                )}
                <button
                  onClick={() => loadQuiz(result.next_day ?? undefined)}
                  className="text-sm px-3 py-1.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
                >
                  {result.next_day ? `重做 Day ${result.day}` : "再测一次"}
                </button>
              </div>

              {/* 满分通过但下一日没有内容：就地提供生成入口。
                  当 quiz.all_done 为真时，上方横幅已经渲染了同一个 Day 的面板，
                  此处跳过，避免出现两张相同的生成卡片。 */}
              {!result.next_day &&
                result.score >= result.total &&
                result.day < 25 &&
                !quiz?.all_done && (
                  <div className="mt-3">
                    <DayGenerationPanel
                      day={result.day + 1}
                      onActivated={handleGeneratedActivated}
                    />
                  </div>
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
                {submitting ? "判分中…" : "提交判分"}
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
