"use client";

/**
 * 生成内容 AI 审查面板（三个目标共用：大纲 / 讲义 / Day N+1）。
 *
 * 目录名刻意叫 `generation-review` 而不是 `review`：
 * `components/review/*` 已被错题复盘占用。
 *
 * **结论仅建议**：不门控、不自动重新生成。界面必须让用户知道三件事——
 * ① 内容会发给哪家模型（未配置时连按钮都不渲染）；
 * ② 这是**另一家模型**的判断，不是标准答案；
 * ③ 它不执行代码，也看不到用户上传的资料原文。
 *
 * `collapseCorrectness=true` 时，「正确性疑问」默认折叠——审阅人往往就是考生本人，
 * 一展开就看到「第 2 题答案应为 C」会让「3 题全对才进入下一 Day」的门控失效
 * （对齐 `GeneratedDayReview` 默认折叠答案的做法）。
 *
 * 布局约定（AGENTS.md 第 6 条 / CHG-009）：本组件**不引入页面级滚动容器**，
 * 滚动一律交给宿主的 main。
 */

import { useState } from "react";

import { ApiError } from "@/services/http";
import {
  CATEGORY_LABEL,
  SEVERITY_LABEL,
  SEVERITY_ORDER,
  VERDICT_VIEW,
  type ReviewIssue,
  type StoredReview,
} from "@/types/generationReview";

/**
 * 把审查失败的原因转成用户可读文案。
 *
 * ★ 必须按业务 ``code`` 分支，不能把所有 409 都说成「内容已更新」——
 * 后端 409 有三种语义，用户要做的事也不同：
 * - ``content_changed``：审查期间内容被重写 → 重新审查；
 * - ``not_draft``：课程已确认，草稿大纲根本不能再审；
 * - ``not_ready``：讲义还在生成 / Day 还在生成 → 等就绪后再审。
 *
 * ``not_ready`` 直接透传后端文案（形如「讲义当前状态为 generating，
 * 只有已就绪的讲义可以审查」），比前端另拟一套更精确。
 */
export function reviewErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 503) return "未配置审查模型，暂不能执行 AI 审查";
    if (err.code === "content_changed") return "内容已更新，请重新审查";
    // not_draft / not_ready 都是「当前状态下不能审」，后端文案已写清原因
    return err.message;
  }
  if (err instanceof Error) return err.message;
  return "AI 审查失败，可重试";
}

/** 单条审查意见。 */
function IssueItem({ issue }: { issue: ReviewIssue }) {
  const tone =
    issue.severity === "high"
      ? "border-red-200 bg-red-50"
      : issue.severity === "medium"
        ? "border-amber-200 bg-amber-50"
        : "border-gray-200 bg-gray-50";
  return (
    <div className={`border rounded-lg px-3 py-2 ${tone}`}>
      <div className="flex flex-wrap items-center gap-2 mb-1 text-[11px]">
        <span className="font-medium text-gray-700">
          {SEVERITY_LABEL[issue.severity] ?? issue.severity}
        </span>
        <span className="px-1.5 py-0.5 rounded bg-white border border-gray-200 text-gray-500">
          {CATEGORY_LABEL[issue.category] ?? issue.category}
        </span>
        <span className="text-gray-500">{issue.target}</span>
      </div>
      <p className="text-xs text-gray-700 whitespace-pre-wrap">{issue.problem}</p>
      {issue.suggestion && (
        <p className="mt-1 text-xs text-gray-600 whitespace-pre-wrap">
          建议：{issue.suggestion}
        </p>
      )}
    </div>
  );
}

export default function GenerationReviewPanel({
  review,
  reviewedAt,
  model,
  configured,
  configuredModelName,
  onReview,
  loading,
  error,
  failHint,
  collapseCorrectness,
  onRevise,
  revising,
  reviseError,
}: {
  /** 已存的审查结论；从未审查时传 `{}` 或 null（后端空结论就是空对象） */
  review: StoredReview | null;
  reviewedAt: string;
  /** 上次执行审查的模型名（结论自带的那个，可能已与当前配置不同） */
  model: string;
  /** 本部署是否配置了独立审查模型。false 时不渲染按钮 */
  configured: boolean;
  /** 当前配置的审查模型名，用于「内容会发给谁」的知情提示 */
  configuredModelName: string;
  /** 触发（重新）审查；由宿主负责调用接口与刷新数据 */
  onReview: () => void | Promise<void>;
  loading: boolean;
  /** 审查失败提示（宿主用 reviewErrorMessage 转换后传入） */
  error: string | null;
  /** verdict=fail 时按目标类型给的动作建议（三类生成物的后续动作不同） */
  failHint?: string;
  /** 是否把「正确性疑问」默认折叠（讲义与 Day 审阅为 true） */
  collapseCorrectness: boolean;
  /** 按审查意见修订；由宿主负责调用对应修订接口与刷新数据。不传则不渲染修订入口 */
  onRevise?: () => void | Promise<void>;
  /** 是否正在修订（修订期间与审查期间一并禁用修订按钮） */
  revising?: boolean;
  /** 修订失败提示（宿主转换后传入；null/undefined 表示无错误） */
  reviseError?: string | null;
}) {
  const [showCorrectness, setShowCorrectness] = useState(false);

  // 未配置：按钮与 `.env` 路径都不出现，只留一行淡色说明。
  // 这样用户不会「点下去才发现不可用」。
  if (!configured) {
    return (
      <p className="text-xs text-gray-400">未配置审查模型，AI 审查不可用。</p>
    );
  }

  const issues = review?.issues ?? [];
  const sorted = [...issues].sort(
    (a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity],
  );
  const correctness = sorted.filter((i) => i.category === "correctness");
  const others = sorted.filter((i) => i.category !== "correctness");

  /**
   * 「审过没有」只能看**审查时刻**。
   *
   * ★ 不能用「``verdict`` 是否存在」判断：后端自带的 ``GenerationReview``
   * 模型有默认值（``verdict="warn"``），一旦某一层的序列化把空对象补齐，
   * 从未审查的内容就会被显示成「有可疑点 / 评分 0」——凭空的结论。
   * ``reviewed_at`` 只在真正写入结论时才非空，是可靠的唯一判据。
   */
  const reviewed = Boolean(reviewedAt);
  const verdict = reviewed ? review?.verdict : undefined;
  const verdictView = verdict ? VERDICT_VIEW[verdict] : undefined;

  /** 有可执行的修订入口：已审查且（fail 或存在 high 问题）才渲染修订按钮 */
  const canRevise =
    reviewed &&
    !!onRevise &&
    (verdict === "fail" || issues.some((i) => i.severity === "high"));

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-gray-800">🤖 AI 审查</span>
        {verdictView && (
          <>
            <span className={`text-[11px] px-1.5 py-0.5 rounded border ${verdictView.tone}`}>
              {verdictView.text}
            </span>
            <span className="text-[11px] text-gray-500">评分 {review?.score ?? 0}</span>
            <span className="text-[11px] text-gray-400">
              {model || configuredModelName}
              {reviewedAt ? ` · ${formatReviewedAt(reviewedAt)}` : ""}
            </span>
          </>
        )}
        <button
          onClick={() => void onReview()}
          disabled={loading}
          className="ml-auto text-xs px-3 py-1.5 rounded-lg border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50"
        >
          {loading ? "审查中…" : reviewed ? "重新审查" : "AI 审查"}
        </button>
        {canRevise && (
          <button
            onClick={() => void onRevise?.()}
            disabled={revising || loading}
            className="text-xs px-3 py-1.5 rounded-lg border border-amber-400 text-amber-700 hover:bg-amber-50 disabled:opacity-50"
            title="把当前内容与审查意见发回生成模型，只针对被指出的问题重写"
          >
            {revising ? "修订中…" : "按审查意见修订"}
          </button>
        )}
      </div>

      {!reviewed && (
        <p className="text-[11px] text-gray-500">
          将由 <span className="font-medium">{configuredModelName}</span> 审查当前内容
          ——会把内容（**含小测答案与解析**）发给该厂商。
          结论只是另一家模型的判断，不是标准答案；它不执行代码，也看不到你的原始资料。
        </p>
      )}

      {error && (
        <div className="text-xs bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2 flex items-start justify-between gap-2">
          <span>❌ {error}（可重试）</span>
        </div>
      )}

      {reviseError && (
        <div className="text-xs bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          <span>❌ {reviseError}（可重试）</span>
        </div>
      )}

      {reviewed && (
        <>
          <p className="text-xs text-gray-700 whitespace-pre-wrap">
            {review?.summary || "（无总评）"}
          </p>

          {verdict === "fail" && failHint && (
            <p className="text-xs text-red-600">{failHint}</p>
          )}

          {sorted.length === 0 ? (
            <p className="text-xs text-gray-500">未发现可定位的问题。</p>
          ) : (
            <div className="space-y-1.5">
              {others.map((issue, i) => (
                <IssueItem key={`o${i}`} issue={issue} />
              ))}

              {correctness.length > 0 &&
                (collapseCorrectness ? (
                  <div className="space-y-1.5">
                    <button
                      onClick={() => setShowCorrectness((v) => !v)}
                      className="text-xs px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-50"
                    >
                      {showCorrectness
                        ? "隐藏正确性疑问"
                        : `${correctness.length} 条正确性疑问（可能剧透答案，展开前请先自己作答）`}
                    </button>
                    {showCorrectness &&
                      correctness.map((issue, i) => (
                        <IssueItem key={`c${i}`} issue={issue} />
                      ))}
                  </div>
                ) : (
                  correctness.map((issue, i) => (
                    <IssueItem key={`c${i}`} issue={issue} />
                  ))
                ))}
            </div>
          )}

          {canRevise && (
            <p className="text-[11px] text-gray-500">
              「按审查意见修订」会把当前内容与问题清单发回**生成模型**重写（不是审查模型）；
              修订后本清单会被清空，请重新审查确认。
            </p>
          )}

          <p className="text-[11px] text-gray-400">
            结论仅供参考，不影响学习与小测门控；采纳与否由你决定。
          </p>
        </>
      )}
    </div>
  );
}

/**
 * 渲染审查时刻。
 *
 * ★ 后端写的是 ``datetime.utcnow().isoformat()``——**不带时区**的 ISO 串。
 * ``new Date("2026-09-16T10:00:00")`` 按 ECMAScript 语义会被当成**本地时间**，
 * 于是「审查时刻」会比真实时间早一个时区偏移（东八区差 8 小时）。
 * 这里显式补 ``Z`` 把它按 UTC 解析，只在串里确实没带时区时补。
 *
 * ⚠️ 项目其它时间戳（错题本的 created_at / updated_at）仍是直接 ``new Date()``，
 * 本项目尚无统一的时区处理约定；本处只保证审查时刻不误导。
 */
function formatReviewedAt(value: string): string {
  const hasTimezone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(value);
  const date = new Date(hasTimezone ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}
