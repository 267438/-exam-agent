"use client";

/**
 * 草稿大纲预览：只读展示 + 开始学习 / 重新生成。
 *
 * 第一期不支持手改大纲；不满意则整体重新生成。
 *
 * 视觉（CHG-032）：换 Card / Button / Banner + token；
 * 「开始学习」是主 CTA（绿只留给状态反馈，不用作按钮），「重新生成」降权为 secondary。
 */

import { useState } from "react";

import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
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
import { formatMaterialRef } from "@/lib/materialRefs";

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
  const [reviewOpen, setReviewOpen] = useState(false);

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
    <Card
      title="📋 大纲预览"
      actions={
        <>
          <Button
            variant="secondary"
            size="sm"
            loading={busy === "regen"}
            disabled={!!busy}
            onClick={handleRegen}
          >
            {busy === "regen" ? "生成中…" : "重新生成"}
          </Button>
          <Button
            size="sm"
            loading={busy === "confirm"}
            disabled={!!busy}
            onClick={handleConfirm}
          >
            {busy === "confirm" ? "确认中…" : "开始学习"}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-xs text-secondary">
        看过大纲后点「开始学习」。资料与大纲将被冻结；第一期不支持逐条修改，不满意可重新生成。
      </p>

      {error && (
        <Banner tone="danger" className="mb-3">
          {error}
        </Banner>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-2 border-b border-line pb-3 text-xs text-secondary">
        <span>课程名：{detail.title}</span>
        <span>共 {detail.outline.total_days} 天</span>
        <span>难度：{detail.level}</span>
        <span>资料来源：{detail.source_mode === "materials" ? "有资料" : "纯模型生成"}</span>
      </div>

      <PlanAssumptions detail={detail} />

      {/* AI 审查默认收起：不挡「看大纲 → 开始学习」；结论仍只建议、不门控。 */}
      <div className="mb-4">
        <Button
          variant="ghost"
          size="sm"
          type="button"
          onClick={() => setReviewOpen((open) => !open)}
        >
          {reviewOpen
            ? "收起大纲质量检查"
            : detail.outline_ai_reviewed_at
              ? "查看大纲质量检查（已有结论）"
              : "需要检查大纲质量再开始"}
        </Button>
        {reviewOpen && (
          <div className="mt-2 rounded-lg border border-line bg-subtle px-3 py-2.5">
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
              failHint="可直接按审查意见修订，或重新生成大纲后再开始学习。"
              collapseCorrectness={false}
            />
          </div>
        )}
      </div>

      <div className="space-y-2">
        {detail.outline.days.map((d) => (
          <div key={d.day} className="rounded-lg border border-line px-3 py-2.5">
            <div className="flex items-baseline gap-2">
              <span className="shrink-0 font-mono text-xs text-muted">Day {d.day}</span>
              <span className="text-sm font-medium text-ink">{d.title}</span>
              <span className="ml-auto shrink-0 text-xs text-muted">
                约 {d.estimated_minutes} 分钟
              </span>
            </div>
            {d.objectives.length > 0 && (
              <ul className="mt-1 ml-10 list-disc space-y-0.5 text-xs text-secondary">
                {d.objectives.map((o, i) => (
                  <li key={i}>{o}</li>
                ))}
              </ul>
            )}
            {detail.source_mode === "materials" && (
              <p className="mt-1 ml-10 text-xs text-muted">
                {d.material_refs && d.material_refs.length > 0
                  ? `依据资料：${d.material_refs.map(formatMaterialRef).join("、")}`
                  : "未映射资料块（讲义将检索补充）"}
              </p>
            )}
          </div>
        ))}
      </div>

    </Card>
  );
}

function PlanAssumptions({ detail }: { detail: CustomCourseDetail }) {
  const minutes = detail.outline.days.map((d) => d.estimated_minutes);
  const minuteText =
    minutes.length === 0
      ? ""
      : minutes.every((m) => m === minutes[0])
        ? `每天约 ${minutes[0]} 分钟`
        : "每天不一定相同，见下方";
  const description = detail.description.trim();
  const identity = detail.learner_identity.trim();

  return (
    <div className="mb-4 space-y-2 rounded-lg border border-line bg-subtle px-3 py-2.5 text-xs text-secondary">
      <p>
        共 {detail.outline.total_days} 天
        {minuteText ? ` · ${minuteText}` : ""} · 难度：{detail.level}
      </p>
      {!description && !identity && (
        <p>未填写课程描述和身份，按通用初学者安排。</p>
      )}
      {description && (
        <p>
          <span className="text-muted">课程描述：</span>
          {description}
        </p>
      )}
      {identity && (
        <p>
          <span className="text-muted">自我身份：</span>
          {identity}
        </p>
      )}
      {detail.assumptions.length > 0 && (
        <div className="rounded-lg border border-warning-border bg-warning-subtle px-3 py-2 text-warning-strong">
          <p className="mb-1 font-medium">模型假设</p>
          <ul className="ml-4 list-disc space-y-0.5">
            {detail.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </div>
      )}
      {detail.follow_up_question && <p>💡 想更精准？{detail.follow_up_question}</p>}
    </div>
  );
}
