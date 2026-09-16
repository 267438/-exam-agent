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
import ConfirmModal from "@/components/ConfirmModal";
import { QuizGateLocked } from "@/components/learning/ReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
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
  gateMap,
  onEnterNextDay,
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
  /** 在确认弹框中点「进入下一天」后的回调（让看板把讲义也切过去） */
  onEnterNextDay?: (day: number) => void;
}) {
  const [quiz, setQuiz] = useState<QuizResponse | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<QuizSubmitResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** 「进入下一天」确认弹框的目标天；null = 未打开（CHG-030） */
  const [confirmNextDay, setConfirmNextDay] = useState<number | null>(null);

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
    void loadQuiz(target);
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
      {/* 头部：标题 + 唯一的功能控件（Day 切换）；静态信息收敛为标题下一行 meta 文本 */}
      <div className="flex items-baseline justify-between">
        <h2 className="text-lg font-semibold text-gray-800">📝 小测</h2>
        {quiz && dayOptions.length > 1 && (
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
      </div>
      <p className="mt-0.5 mb-3 flex items-center gap-2 text-xs text-gray-400">
        {quiz && (
          <>
            <span>
              Day {quiz.day} · {quiz.questions.length} 题
            </span>
            {!quiz.all_done && (
              <span className="text-[11px] px-1.5 py-0.5 rounded bg-blue-50 text-blue-600 border border-blue-200">
                当前学习日
              </span>
            )}
          </>
        )}
      </p>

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

      {/* 阅读门禁未满足：题目区整体替换为锁定占位（CHG-030） */}
      {!loading && quiz && quiz.questions.length > 0 && quizLocked && (
        <QuizGateLocked day={quiz.day} gate={quizGate} />
      )}

      {!loading && quiz && quiz.questions.length > 0 && !quizLocked && (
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
                  <p className="text-[15px] leading-7 text-gray-900 whitespace-pre-wrap mb-3">
                    {q.content}
                  </p>

                  {q.has_options ? (
                    <div className="space-y-2">
                      {q.options.map((opt) => {
                        const chosen = answers[q.index] === opt.key;
                        return (
                          <label
                            key={opt.key}
                            className={`flex items-start gap-2 text-sm rounded-lg px-3 py-2.5 cursor-pointer border-2 transition-colors ${
                              chosen
                                ? "border-blue-600 bg-blue-50/60"
                                : "border-gray-200 bg-white hover:bg-gray-50"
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
                              className="mt-0.5 h-4 w-4 accent-blue-600"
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
                {result.score >= result.total && result.day < 25 && (
                <p className="text-xs text-blue-600 mb-2">
                  ⏳ 系统已在后台预生成 Day {result.day + 1} 的课程内容，进入后通常无需等待；
                  若仍在生成，页面会实时显示进度。
                </p>
              )}
              {result.next_day ? (
                  <button
                    onClick={() => setConfirmNextDay(result.next_day as number)}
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
                className="px-5 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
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
    </section>
  );
}
