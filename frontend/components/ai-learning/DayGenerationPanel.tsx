"use client";

/**
 * 下一日内容生成面板。
 *
 * 出现位置：小测面板提示「已通过全部已生成的课程」时，以及学习内容面板
 * 遇到「该天内容尚未就绪」时。它负责展示 Day N+1 的生成状态、
 * 按需触发生成、轮询进度、审阅内容并确认生效。
 *
 * **为什么需要轮询**：生成请求先落 `generating` 占位并立刻返回，LLM 在后台跑。
 * 长任务期间靠轮询 `/day-content/status` 感知状态变化；请求被浏览器中断时，
 * 轮询也是恢复现场的唯一途径。
 *
 * **质量把关**：生成内容由 LLM 产出，服务端只做了结构与格式的强校验
 * （题目数量、选项键、答案域、正文不得泄漏答案等），**不保证技术正确性**。
 * 因此内容必须经人工确认才会物化为可学内容。
 *
 * 布局约定（AGENTS.md 第 6 条 / CHG-009）：本组件**不引入页面级滚动容器**。
 *
 * 视觉（CHG-032）：状态徽标走 Badge 语义色调；按钮走 Button 原语——
 * 「确认生效」是主 CTA（实心主色），「重新生成」按 CHG-031 降权为 secondary，
 * 「弃用」用 danger-ghost。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import GeneratedDayReview from "@/components/ai-learning/GeneratedDayReview";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import ConfirmModal from "@/components/ui/ConfirmModal";
import Spinner from "@/components/ui/Spinner";
import GenerationReviewPanel, {
  reviewErrorMessage,
} from "@/components/generation-review/GenerationReviewPanel";
import { useElapsedSeconds } from "@/hooks/useElapsedSeconds";
import { formatElapsed } from "@/lib/formatElapsed";
import {
  approveGeneratedDay,
  generateDayContent,
  getGeneratedDay,
  getGenerationStatus,
  rejectGeneratedDay,
  reviewDayContent,
  reviseDayContent,
} from "@/services/aiLearningService";
import { GeneratedDay, GenerationStatus } from "@/types/aiLearning";

/** 轮询间隔（毫秒） */
const POLL_INTERVAL_MS = 2_500;

/**
 * 轮询放弃阈值（毫秒）。
 *
 * ★ 必须与后端「``generating`` 视为崩溃可接管」的阈值对齐
 * （`GENERATING_TIMEOUT_SECONDS = 300`）。该值本身又必须大于一次生成的最长耗时
 * （LLM read 超时 120s × (1 + 重试 1) ≈ 240s），否则「还在正常跑」的生成会被
 * 另一次请求接管，导致同一天被重复调用 LLM、两次写入互相覆盖。
 */
const POLL_TIMEOUT_MS = 300_000;

/** 状态对应的提示文案与徽标色调（状态语义 → Badge tone） */
const STATUS_VIEW: Record<GenerationStatus, { text: string; tone: "neutral" | "blue" | "amber" | "green" | "red" }> = {
  missing: { text: "尚未生成", tone: "neutral" },
  generating: { text: "正在生成…", tone: "blue" },
  pending_review: { text: "已生成，待你确认后生效", tone: "amber" },
  active: { text: "已生效，可以开始学习", tone: "green" },
  failed: { text: "生成失败", tone: "red" },
  rejected: { text: "已弃用（不会自动重新生成）", tone: "neutral" },
};

export default function DayGenerationPanel({
  day,
  onActivated,
  courseSlug = "agent-learning",
}: {
  /** 目标天数（通常是已通过的最后一天 + 1） */
  day: number;
  /** 内容生效后的回调，用于让外层刷新学习内容 / 进度 */
  onActivated?: () => void;
  courseSlug?: string;
}) {
  const [status, setStatus] = useState<GenerationStatus>("missing");
  const [errorMessage, setErrorMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [timedOut, setTimedOut] = useState(false);
  const [review, setReview] = useState<GeneratedDay | null>(null);
  const [reviewOpen, setReviewOpen] = useState(false);
  /** 是否存在生成记录。平台课程天（如 Day 1）只有内容、没有生成记录,不能展开审阅。 */
  const [hasRecord, setHasRecord] = useState(false);
  /** AI 审查（CHG-026）：与上面的 busy 分开，避免审查把「确认生效」也一起禁掉 */
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  /** 按审查意见修订（CHG-027）：同样独立于 busy，避免修订把「确认生效」一起禁掉 */
  const [reviseBusy, setReviseBusy] = useState(false);
  const [reviseError, setReviseError] = useState<string | null>(null);
  /** 「重新生成」二次确认弹框（待审状态下重新生成会丢弃当前内容） */
  const [confirmRegen, setConfirmRegen] = useState(false);
  /** 轮询超时后点「刷新状态」时自增，用来重启 interval */
  const [pollNonce, setPollNonce] = useState(0);
  const elapsedSec = useElapsedSeconds(status === "generating");

  /** 组件卸载后丢弃迟到的响应，避免 setState on unmounted */
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  /** 只读查询状态（绝不触发生成） */
  const refreshStatus = useCallback(async (): Promise<GenerationStatus | null> => {
    try {
      const data = await getGenerationStatus(day, courseSlug);
      if (!aliveRef.current) return null;
      setStatus(data.status);
      setErrorMessage(data.error_message);
      // status 接口只在存在生成记录时返回 updated_at
      setHasRecord(Boolean(data.updated_at));
      return data.status;
    } catch (err) {
      if (!aliveRef.current) return null;
      setActionError(err instanceof Error ? err.message : "查询生成状态失败");
      return null;
    }
  }, [day, courseSlug]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await getGenerationStatus(day, courseSlug);
        if (cancelled) return;
        setStatus(data.status);
        setErrorMessage(data.error_message);
        setHasRecord(Boolean(data.updated_at));
      } catch (err) {
        if (!cancelled) {
          setActionError(err instanceof Error ? err.message : "查询生成状态失败");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [day, courseSlug]);

  // generating 期间轮询，直到状态变化或超时
  useEffect(() => {
    if (status !== "generating") return;
    const startedAt = Date.now();
    const timer = setInterval(() => {
      if (Date.now() - startedAt > POLL_TIMEOUT_MS) {
        setTimedOut(true);
        clearInterval(timer);
        return;
      }
      void refreshStatus();
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [status, refreshStatus, pollNonce]);

  /** 统一的动作包装：管理 busy / 错误提示 */
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setActionError(null);
    try {
      await fn();
    } catch (err) {
      if (aliveRef.current) {
        setActionError(err instanceof Error ? err.message : "操作失败");
      }
    } finally {
      if (aliveRef.current) setBusy(false);
    }
  };

  const handleGenerate = () =>
    run(async () => {
      setTimedOut(false);
      const res = await generateDayContent(day, courseSlug);
      if (aliveRef.current) setStatus(res.status);
    });

  const handleApprove = () =>
    run(async () => {
      const res = await approveGeneratedDay(day);
      if (!aliveRef.current) return;
      setStatus(res.status);
      setReview(null);
      setReviewOpen(false);
      onActivated?.();
    });

  const handleReject = () =>
    run(async () => {
      const res = await rejectGeneratedDay(day);
      if (!aliveRef.current) return;
      setStatus(res.status);
      setReview(null);
      setReviewOpen(false);
      onActivated?.();
    });

  /**
   * AI 审查当前待审内容（CHG-026）。
   *
   * 刻意**不走** `run()`：审查失败只应影响审查区块，不该把整面板的
   * actionError 一起点亮（那会让人以为生成流程出了问题）。
   * 成功后就地合并结论——审阅数据已经在手上，无需整页重拉。
   */
  const handleAiReview = async () => {
    setReviewBusy(true);
    setReviewError(null);
    try {
      const res = await reviewDayContent(day);
      if (!aliveRef.current) return;
      setReview((prev) =>
        prev
          ? {
              ...prev,
              ai_review: res.review,
              ai_reviewed_at: res.reviewed_at,
              ai_review_model: res.model,
            }
          : prev,
      );
    } catch (err) {
      if (aliveRef.current) setReviewError(reviewErrorMessage(err));
    } finally {
      if (aliveRef.current) setReviewBusy(false);
    }
  };

  /**
   * 按审查意见修订当前待审内容（CHG-027）。
   *
   * 与 handleAiReview 一样刻意**不走** `run()`：修订失败只应影响审查区块，
   * 不该把整面板的 actionError 一起点亮。修订是生成级调用（同 handleGenerate），
   * 同步阻塞直到后端写完，返回即代表完成——因此刷新路径与 handleGenerate
   * 相同：用响应里的 status 更新状态（成功后回到 pending_review）。
   *
   * 成功后旧审查结论清空、内容被重写，本地 review 副本已过期，必须丢弃
   * 并收起审阅区；重开后会重新拉取最新内容。
   */
  const handleRevise = async () => {
    setReviseBusy(true);
    setReviseError(null);
    try {
      const res = await reviseDayContent(day);
      if (!aliveRef.current) return;
      setStatus(res.status);
      setReview(null);
      setReviewOpen(false);
    } catch (err) {
      if (aliveRef.current) setReviseError(reviewErrorMessage(err));
    } finally {
      if (aliveRef.current) setReviseBusy(false);
    }
  };

  const handleToggleReview = () =>
    run(async () => {
      if (reviewOpen) {
        setReviewOpen(false);
        return;
      }
      const data = await getGeneratedDay(day, courseSlug);
      if (!aliveRef.current) return;
      setReview(data);
      setReviewOpen(true);
      setHasRecord(true);
    });

  const view = STATUS_VIEW[status];
  const canGenerate = status !== "generating";

  return (
    <div className="space-y-2 rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-ink">Day {day} 课程内容</span>
        <Badge tone={view.tone}>{view.text}</Badge>
        {status === "generating" && (
          <span className="text-xs text-muted">
            {timedOut
              ? "等待超时。后台可能仍在生成，可刷新状态。"
              : `已等待 ${formatElapsed(elapsedSec)}，通常需要 1～2 分钟。可以离开本页，回来后会自动恢复进度。`}
          </span>
        )}
      </div>

      {/* 未生成 / 失败 / 已弃用：给出触发入口 */}
      {(status === "missing" || status === "failed" || status === "rejected") && (
        <p className="text-xs text-secondary">
          {status === "missing" &&
            `平台笔记尚未覆盖 Day ${day}。可按需生成一份，生成后需你确认才会生效。`}
          {status === "failed" && (errorMessage || "生成过程出错，可重试。")}
          {status === "rejected" && "该天内容已被你弃用；如需重新生成，点右侧按钮。"}
        </p>
      )}

      {/* 待审：明确提示内容尚未生效 */}
      {status === "pending_review" && (
        <p className="text-xs text-warning-strong">
          内容已生成但<strong>尚未生效</strong>——确认之前，学习内容与小测都读不到它。
          建议先展开审阅，核对技术细节后再确认。重新生成会丢弃当前待审内容。
        </p>
      )}
      {status === "active" && (
        <p className="text-xs text-success-strong">
          Day {day} 的内容已生效，可在上方「学习内容」与「小测」中正常使用。
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {/* 待审状态下的「重新生成」是破坏性付费动作（丢弃当前待审内容），
            降权为 secondary 并要求二次确认；missing/failed/rejected 时它是
            唯一入口，仍保持实心主按钮（CHG-031）。 */}
        {canGenerate && status === "pending_review" && (
          <Button
            variant="secondary"
            size="sm"
            disabled={busy}
            onClick={() => setConfirmRegen(true)}
            title="重新生成会丢弃当前待审内容"
          >
            重新生成 Day {day}
          </Button>
        )}
        {canGenerate && status !== "pending_review" && (
          <Button size="sm" loading={busy} onClick={handleGenerate}>
            {status === "missing" ? `生成 Day ${day}` : `重新生成 Day ${day}`}
          </Button>
        )}

        {status === "pending_review" && (
          <>
            <Button variant="secondary" size="sm" disabled={busy} onClick={handleToggleReview}>
              {reviewOpen ? "收起内容" : "查看内容"}
            </Button>
            {/* 本面板的主 CTA：确认生效（绿色只留给状态反馈，不用作按钮） */}
            <Button size="sm" disabled={busy} onClick={handleApprove}>
              确认生效
            </Button>
            <Button variant="danger-ghost" size="sm" disabled={busy} onClick={handleReject}>
              弃用
            </Button>
          </>
        )}

        {/* 已生效：仍可回看生成内容（平台课程天没有生成记录,不显示该入口） */}
        {status === "active" && hasRecord && (
          <Button variant="secondary" size="sm" disabled={busy} onClick={handleToggleReview}>
            {reviewOpen ? "收起内容" : "查看生成内容"}
          </Button>
        )}

        {status === "generating" && timedOut && (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setTimedOut(false);
              setPollNonce((n) => n + 1);
              void refreshStatus();
            }}
          >
            刷新状态
          </Button>
        )}
        {busy && <Spinner size="sm" />}
      </div>

      {actionError && (
        <Banner tone="danger" onDismiss={() => setActionError(null)}>
          {actionError}
        </Banner>
      )}

      {reviewOpen && review && (
        <div className="space-y-3 border-t border-line pt-2">
          <p className="text-xs text-secondary">
            ⚠️ 以下内容由大模型生成，已通过格式校验但**未经人工核对技术正确性**，
            请自行判断后再确认生效。
          </p>

          {/* AI 审查（CHG-026）：位于人工审阅内容之上、确认生效之前。
              审阅页本身已能展开答案，但正确性条目仍默认折叠——
              避免和「折叠答案解析」的意图打架。 */}
          <div className="rounded-lg border border-line bg-subtle px-3 py-2.5">
            <GenerationReviewPanel
              review={review.ai_review}
              reviewedAt={review.ai_reviewed_at}
              model={review.ai_review_model}
              configured={review.ai_review_available}
              configuredModelName={review.ai_review_model_name}
              onReview={handleAiReview}
              loading={reviewBusy}
              error={reviewError}
              onRevise={handleRevise}
              revising={reviseBusy}
              reviseError={reviseError}
              failHint="可按审查意见修订，或重新生成后再确认生效。"
              collapseCorrectness
            />
          </div>

          <GeneratedDayReview data={review} />
        </div>
      )}

      {/* 「重新生成」二次确认：待审状态下该动作会丢弃当前内容并重新付费生成 */}
      <ConfirmModal
        open={confirmRegen}
        title={`重新生成 Day ${day}？`}
        confirmText="重新生成"
        cancelText="取消"
        confirmVariant="danger"
        onConfirm={() => {
          setConfirmRegen(false);
          void handleGenerate();
        }}
        onCancel={() => setConfirmRegen(false)}
      >
        <p>
          重新生成会<strong>丢弃当前待审内容</strong>，并重新调用大模型生成一份新内容。
          如只想针对现有内容微调，可先展开审阅，使用「按审查意见修订」。
        </p>
      </ConfirmModal>
    </div>
  );
}
