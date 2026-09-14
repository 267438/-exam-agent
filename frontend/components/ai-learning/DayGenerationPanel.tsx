"use client";

/**
 * 下一日内容生成面板。
 *
 * 出现位置：小测面板提示「已通过全部已生成的课程」时，以及学习内容面板
 * 遇到「该天内容尚未就绪」时。它负责展示 Day N+1 的生成状态、
 * 按需触发生成、轮询进度、审阅内容并确认生效。
 *
 * **为什么需要轮询**：项目没有后台任务设施，生成是「同步阻塞 + DB 状态机」
 * （见 services/ai_learning_service.ensure_day_content）。长请求期间前端拿不到进度，
 * 只能靠轮询 `/day-content/status` 感知状态变化；请求被浏览器中断时，
 * 轮询也是恢复现场的唯一途径。
 *
 * **质量把关**：生成内容由 LLM 产出，服务端只做了结构与格式的强校验
 * （题目数量、选项键、答案域、正文不得泄漏答案等），**不保证技术正确性**。
 * 因此内容必须经人工确认才会物化为可学内容。
 *
 * 布局约定（AGENTS.md 第 6 条 / CHG-009）：本组件**不引入页面级滚动容器**。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import GeneratedDayReview from "@/components/ai-learning/GeneratedDayReview";
import {
  approveGeneratedDay,
  generateDayContent,
  getGeneratedDay,
  getGenerationStatus,
  rejectGeneratedDay,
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

/** 状态对应的提示文案与配色 */
const STATUS_VIEW: Record<GenerationStatus, { text: string; tone: string }> = {
  missing: { text: "尚未生成", tone: "bg-gray-50 border-gray-200 text-gray-600" },
  generating: { text: "正在生成…", tone: "bg-blue-50 border-blue-200 text-blue-700" },
  pending_review: {
    text: "已生成，待你确认后生效",
    tone: "bg-amber-50 border-amber-200 text-amber-700",
  },
  active: { text: "已生效，可以开始学习", tone: "bg-green-50 border-green-200 text-green-700" },
  failed: { text: "生成失败", tone: "bg-red-50 border-red-200 text-red-600" },
  rejected: { text: "已弃用（不会自动重新生成）", tone: "bg-gray-50 border-gray-200 text-gray-500" },
};

export default function DayGenerationPanel({
  day,
  onActivated,
}: {
  /** 目标天数（通常是已通过的最后一天 + 1） */
  day: number;
  /** 内容生效后的回调，用于让外层刷新学习内容 / 进度 */
  onActivated?: () => void;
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
      const data = await getGenerationStatus(day);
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
  }, [day]);

  // 切换 Day 时重置全部本地状态
  useEffect(() => {
    setStatus("missing");
    setErrorMessage("");
    setActionError(null);
    setTimedOut(false);
    setReview(null);
    setReviewOpen(false);
    setHasRecord(false);
    void refreshStatus();
  }, [day, refreshStatus]);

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
  }, [status, refreshStatus]);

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
      const res = await generateDayContent(day);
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

  const handleToggleReview = () =>
    run(async () => {
      if (reviewOpen) {
        setReviewOpen(false);
        return;
      }
      const data = await getGeneratedDay(day);
      if (!aliveRef.current) return;
      setReview(data);
      setReviewOpen(true);
      setHasRecord(true);
    });

  const view = STATUS_VIEW[status];
  const canGenerate = !busy && status !== "generating";

  return (
    <div className="border border-gray-200 rounded-lg p-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-gray-800">Day {day} 课程内容</span>
        <span className={`text-[11px] px-1.5 py-0.5 rounded border ${view.tone}`}>
          {view.text}
        </span>
        {status === "generating" && (
          <span className="text-[11px] text-gray-400">
            {timedOut ? "等待超时，可重试" : "生成中可能耗时数十秒"}
          </span>
        )}
      </div>

      {/* 未生成 / 失败 / 已弃用：给出触发入口 */}
      {(status === "missing" || status === "failed" || status === "rejected") && (
        <p className="text-xs text-gray-500">
          {status === "missing" &&
            `平台笔记尚未覆盖 Day ${day}。可按需生成一份，生成后需你确认才会生效。`}
          {status === "failed" && (errorMessage || "生成过程出错，可重试。")}
          {status === "rejected" && "该天内容已被你弃用；如需重新生成，点右侧按钮。"}
        </p>
      )}

      {/* 待审：明确提示内容尚未生效 */}
      {status === "pending_review" && (
        <p className="text-xs text-amber-700">
          内容已生成但<strong>尚未生效</strong>——确认之前，学习内容与小测都读不到它。
          建议先展开审阅，核对技术细节后再确认。重新生成会丢弃当前待审内容。
        </p>
      )}
      {status === "active" && (
        <p className="text-xs text-green-700">
          Day {day} 的内容已生效，可在上方「学习内容」与「小测」中正常使用。
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {canGenerate && (
          <button
            onClick={handleGenerate}
            className="text-xs px-3 py-1.5 rounded-lg bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50"
            disabled={busy}
            title={
              status === "pending_review"
                ? "重新生成会丢弃当前待审内容"
                : undefined
            }
          >
            {status === "missing" ? `生成 Day ${day}` : `重新生成 Day ${day}`}
          </button>
        )}

        {status === "pending_review" && (
          <>
            <button
              onClick={handleToggleReview}
              disabled={busy}
              className="text-xs px-3 py-1.5 rounded-lg border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50"
            >
              {reviewOpen ? "收起内容" : "查看内容"}
            </button>
            <button
              onClick={handleApprove}
              disabled={busy}
              className="text-xs px-3 py-1.5 rounded-lg bg-green-600 text-white hover:bg-green-700 disabled:opacity-50"
            >
              确认生效
            </button>
            <button
              onClick={handleReject}
              disabled={busy}
              className="text-xs px-3 py-1.5 rounded-lg border border-gray-300 text-gray-500 hover:bg-gray-50 disabled:opacity-50"
            >
              弃用
            </button>
          </>
        )}

        {/* 已生效：仍可回看生成内容（平台课程天没有生成记录,不显示该入口） */}
        {status === "active" && hasRecord && (
          <button
            onClick={handleToggleReview}
            disabled={busy}
            className="text-xs px-3 py-1.5 rounded-lg border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50"
          >
            {reviewOpen ? "收起内容" : "查看生成内容"}
          </button>
        )}

        {busy && <span className="text-xs text-gray-400">处理中…</span>}
      </div>

      {actionError && (
        <div className="text-xs bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2 flex items-start justify-between gap-2">
          <span>❌ {actionError}</span>
          <button onClick={() => setActionError(null)} className="shrink-0">
            ×
          </button>
        </div>
      )}

      {reviewOpen && review && (
        <div className="pt-2 border-t border-gray-100">
          <p className="text-[11px] text-gray-500 mb-2">
            ⚠️ 以下内容由大模型生成，已通过格式校验但**未经人工核对技术正确性**，
            请自行判断后再确认生效。
          </p>
          <GeneratedDayReview data={review} />
        </div>
      )}
    </div>
  );
}
