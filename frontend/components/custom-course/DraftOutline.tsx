"use client";

/**
 * 草稿大纲预览：只读展示 + 确认开课 / 重新生成。
 *
 * 第一期不支持手改大纲；不满意则整体重新生成。
 */

import { useState } from "react";

import GenerationReviewPanel, {
  reviewErrorMessage,
} from "@/components/generation-review/GenerationReviewPanel";
import {
  confirmCourse,
  regenerateOutline,
  reviewOutline,
  reviseOutline,
} from "@/services/customCourseService";
import { CustomCourseDetail } from "@/types/customCourse";

export default function DraftOutline({
  detail,
  onChanged,
}: {
  detail: CustomCourseDetail;
  onChanged: () => void | Promise<void>;
}) {
  const [busy, setBusy] = useState<"confirm" | "regen" | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** AI 审查（CHG-026）：与上面的 busy 分开，避免审查把「确认开课」按钮一起禁掉 */
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  /** 按审查意见修订：与审查同样独立于 busy，避免修订把「确认开课」按钮一起禁掉 */
  const [reviseBusy, setReviseBusy] = useState(false);
  const [reviseError, setReviseError] = useState<string | null>(null);

  const handleConfirm = async () => {
    setBusy("confirm");
    setError(null);
    try {
      await confirmCourse(detail.id);
      await onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "确认失败");
    } finally {
      setBusy(null);
    }
  };

  const handleRegen = async () => {
    setBusy("regen");
    setError(null);
    try {
      await regenerateOutline(detail.id);
      await onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "重新生成失败");
    } finally {
      setBusy(null);
    }
  };

  /**
   * AI 审查草稿大纲。
   *
   * 审查完成后必须重新拉详情：结论是写在课程行上的，本地没有可合并的副本；
   * 重新生成大纲会把结论清空，刷新后清单自然消失。
   */
  const handleReview = async () => {
    setReviewBusy(true);
    setReviewError(null);
    try {
      await reviewOutline(detail.id);
      await onChanged();
    } catch (err) {
      setReviewError(reviewErrorMessage(err));
    } finally {
      setReviewBusy(false);
    }
  };

  /**
   * 按审查意见修订大纲（CHG-027）。
   *
   * 成功后旧审查清单清空，必须重拉详情：与审查同理，结论与修订产物都落在
   * 后端，本地没有可合并的副本；重拉后清单自然消失、大纲呈现为修订后的版本。
   */
  const handleRevise = async () => {
    setReviseBusy(true);
    setReviseError(null);
    try {
      await reviseOutline(detail.id);
      await onChanged();
    } catch (err) {
      setReviseError(reviewErrorMessage(err));
    } finally {
      setReviseBusy(false);
    }
  };

  return (
    <section className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <h2 className="text-lg font-semibold text-gray-800">📋 大纲预览</h2>
          <p className="text-xs text-gray-500 mt-1">
            确认后开始学习，资料与大纲将被冻结。第一期不支持修改，可重新生成。
          </p>
        </div>
        <div className="flex gap-2 shrink-0">
          <button
            onClick={handleRegen}
            disabled={!!busy}
            className="px-3 py-1.5 text-sm border border-gray-300 text-gray-600 rounded-lg hover:bg-gray-50 disabled:opacity-50"
          >
            {busy === "regen" ? "生成中…" : "重新生成"}
          </button>
          <button
            onClick={handleConfirm}
            disabled={!!busy}
            className="px-4 py-1.5 text-sm bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
          >
            {busy === "confirm" ? "确认中…" : "确认开课"}
          </button>
        </div>
      </div>

      {error && (
        <div className="mb-3 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          ❌ {error}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 mb-4 pb-3 border-b border-gray-100 text-xs text-gray-500">
        <span>课程名：{detail.title}</span>
        <span>共 {detail.outline.total_days} 天</span>
        <span>难度：{detail.level}</span>
        <span>资料来源：{detail.source_mode === "materials" ? "有资料" : "纯模型生成"}</span>
      </div>

      {/* AI 审查（CHG-026）：只出建议，不门控「确认开课」。
          大纲不含小测答案，因此正确性条目无需折叠。 */}
      <div className="mb-4 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2.5">
        <GenerationReviewPanel
          review={detail.outline_ai_review}
          reviewedAt={detail.outline_ai_reviewed_at}
          model={detail.outline_ai_review_model}
          configured={detail.ai_review_available}
          configuredModelName={detail.ai_review_model_name}
          onReview={handleReview}
          loading={reviewBusy}
          error={reviewError}
          onRevise={handleRevise}
          revising={reviseBusy}
          reviseError={reviseError}
          failHint="可直接按审查意见修订，或重新生成大纲后再确认开课。"
          collapseCorrectness={false}
        />
      </div>

      {/* 创建时填写的个性化信息——回显是为了让用户核对大纲的依据，便于修正后重新生成 */}
      {(detail.description || detail.learner_identity) && (
        <div className="mb-4 bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 text-xs text-gray-600 space-y-1">
          {detail.description && (
            <p>
              <span className="text-gray-400">课程描述：</span>
              {detail.description}
            </p>
          )}
          {detail.learner_identity && (
            <p>
              <span className="text-gray-400">自我身份：</span>
              {detail.learner_identity}
            </p>
          )}
        </div>
      )}

      <div className="space-y-2">
        {detail.outline.days.map((d) => (
          <div key={d.day} className="border border-gray-200 rounded-lg px-3 py-2.5">
            <div className="flex items-baseline gap-2">
              <span className="shrink-0 text-xs font-mono text-gray-400">Day {d.day}</span>
              <span className="text-sm font-medium text-gray-800">{d.title}</span>
              <span className="ml-auto shrink-0 text-xs text-gray-400">
                约 {d.estimated_minutes} 分钟
              </span>
            </div>
            {d.objectives.length > 0 && (
              <ul className="mt-1 ml-10 list-disc text-xs text-gray-600 space-y-0.5">
                {d.objectives.map((o, i) => (
                  <li key={i}>{o}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>

      {detail.assumptions.length > 0 && (
        <div className="mt-4 text-xs bg-amber-50 border border-amber-200 text-amber-800 rounded-lg px-3 py-2">
          <p className="font-medium mb-1">模型假设</p>
          <ul className="list-disc ml-4 space-y-0.5">
            {detail.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      {detail.follow_up_question && (
        <p className="mt-3 text-xs text-gray-500">
          💡 想更精准？{detail.follow_up_question}
        </p>
      )}
    </section>
  );
}
