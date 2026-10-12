/**
 * 大模型学习服务：封装 /api/ai-learning/* 接口调用 —— CHG-010 改为同源 BFF 代理。
 *
 * 浏览器不再直连 FastAPI：所有请求走 `/api/proxy/ai-learning/*`，
 * 由 Next Route Handler 读 httpOnly Cookie 并附 Bearer 令牌转发。
 */

import {
  AskResponse,
  CompleteReviewResponse,
  DueReviewResponse,
  GeneratedDay,
  GenerationActionResponse,
  GenerationStatusResponse,
  LearningLesson,
  LearningProgress,
  PracticeEvidence,
  RecallOutcome,
  MaterialItem,
  MaterialListResponse,
  QuizResponse,
  QuizSubmitResponse,
} from "@/types/aiLearning";
import { GenerationReviewResponse } from "@/types/generationReview";
import { requestJson } from "./http";

const DEFAULT_SLUG = "agent-learning";

function slugParams(
  courseSlug?: string,
  extra?: Record<string, string | number | undefined | null>,
): Record<string, string | number | undefined | null> {
  return { course_slug: courseSlug || DEFAULT_SLUG, ...extra };
}

/**
 * 生成接口的超时上限（毫秒）。
 *
 * 生成是「先占位再后台跑」，POST 应立刻返回 generating；
 * 进度靠轮询 `/day-content/status`。占位请求给 15s 网络余量即可。
 */
const GENERATE_TIMEOUT_MS = 15_000;
/** 按审查意见修订仍同步阻塞，与 BFF REVISE_TIMEOUT_MS 同值。 */
const REVISE_GENERATE_TIMEOUT_MS = 300_000;

/**
 * AI 审查的超时上限（毫秒）。
 *
 * ★ 与后端审查时钟配套（另一套时钟，**不是**生成那套）：
 * `REVIEW_REQUEST_TIMEOUT.read` = 120s × 最多 2 次 LLM 调用 ≈ 240s，留到 300s。
 * 必须与 `customCourseService.REVIEW_TIMEOUT_MS`、BFF 的同名常量**同值**。
 * 该值经 2026-09-16 实测标定（GLM-5.3-Flash 单次 p100 ≈ 60.5s，原 150s 不够用）。
 *
 * ⚠️ `requestJson` 不传 `timeoutMs` 就永不超时，审查方法必须显式传入。
 */
export const REVIEW_TIMEOUT_MS = 300_000;

/** 既定公开课目录项 */
export interface PublicCourseItem {
  slug: string;
  title: string;
  total_days: number;
  allow_generated_days: boolean;
  source: string;
}

/** 获取既定公开课目录 */
export async function listPublicCourses(): Promise<PublicCourseItem[]> {
  return requestJson<PublicCourseItem[]>("ai-learning/courses", {
    fallbackMessage: "获取公开课目录失败",
  });
}

/** 获取学习进度总览（含路线与门控上限） */
export async function getLearningProgress(
  courseSlug?: string,
): Promise<LearningProgress> {
  return requestJson<LearningProgress>("ai-learning/progress", {
    params: slugParams(courseSlug),
    fallbackMessage: "获取学习进度失败",
  });
}

/** 获取到期复习项（薄弱点优先、逾期越久越靠前） */
export async function getDueReviews(courseSlug?: string): Promise<DueReviewResponse> {
  return requestJson<DueReviewResponse>("ai-learning/review/due", {
    params: slugParams(courseSlug),
    fallbackMessage: "获取到期复习失败",
  });
}

/** 标记某张知识卡复习完成，返回推进后的间隔 */
export async function completeReview(
  chunkId: number,
  outcome: RecallOutcome,
  recall: string,
  courseSlug?: string,
): Promise<CompleteReviewResponse> {
  return requestJson<CompleteReviewResponse>(
    `ai-learning/review/${chunkId}/complete`,
    {
      method: "POST", params: slugParams(courseSlug), body: { outcome, recall },
      fallbackMessage: "提交回忆结果失败",
    },
  );
}

export async function submitPractice(
  day: number,
  evidence: Pick<PracticeEvidence, "command" | "result" | "checked_items">,
  courseSlug: string,
): Promise<PracticeEvidence> {
  return requestJson<PracticeEvidence>(`ai-learning/practice/${day}`, {
    method: "POST", params: slugParams(courseSlug), body: evidence,
    fallbackMessage: "保存实战自评失败",
  });
}

/** 取某天的学习内容。不传 day 时后端取「当前应学习的 Day」 */
export async function getLesson(day?: number, courseSlug?: string): Promise<LearningLesson> {
  return requestJson<LearningLesson>("ai-learning/lesson", {
    params: slugParams(courseSlug, { day }),
    fallbackMessage: "获取学习内容失败",
  });
}

/** 取小测题目。不传 day 时后端按「当前应练习的 Day」自动选天 */
export async function getQuiz(day?: number, courseSlug?: string): Promise<QuizResponse> {
  return requestJson<QuizResponse>("ai-learning/quiz", {
    params: slugParams(courseSlug, { day }),
    fallbackMessage: "获取小测失败",
  });
}

/** 提交小测作答，后端对照知识点原文判分并落库 */
export async function submitQuiz(
  day: number,
  answers: { question_index: number; answer: string }[],
  courseSlug?: string,
): Promise<QuizSubmitResponse> {
  return requestJson<QuizSubmitResponse>("ai-learning/quiz/submit", {
    method: "POST",
    params: slugParams(courseSlug),
    body: { day, answers },
    fallbackMessage: "提交小测失败",
  });
}

/** 检索增强问答（非流式） */
export async function askLearning(
  question: string,
  topK?: number,
  courseSlug?: string,
): Promise<AskResponse> {
  return requestJson<AskResponse>("ai-learning/ask", {
    method: "POST",
    params: slugParams(courseSlug),
    body: { question, top_k: topK ?? null },
    fallbackMessage: "提问失败",
  });
}

// ==================== 用户私有资料（CHG-010）====================

/** 列出当前用户的私有资料卡 */
export async function listMaterials(): Promise<MaterialListResponse> {
  return requestJson<MaterialListResponse>("ai-learning/materials", {
    fallbackMessage: "获取私有资料失败",
  });
}

/** 新增一条私有资料卡（所有权由服务端强制赋值） */
export async function createMaterial(payload: {
  title: string;
  content: string;
  day?: number;
  section_type?: string;
  tags?: string[];
}): Promise<MaterialItem> {
  return requestJson<MaterialItem>("ai-learning/materials", {
    method: "POST",
    body: payload,
    fallbackMessage: "新增私有资料失败",
  });
}

/** 删除当前用户自己的私有资料卡 */
export async function deleteMaterial(chunkId: number): Promise<void> {
  await requestJson<void>(`ai-learning/materials/${chunkId}`, {
    method: "DELETE",
    fallbackMessage: "删除私有资料失败",
  });
}

// ==================== 按需生成下一日课程 ====================

/**
 * 查询某天的生成状态（**只读**，不触发生成）。
 *
 * 供生成面板轮询：`generating` 时每 2~3 秒调用一次。
 */
export async function getGenerationStatus(
  day: number,
  courseSlug?: string,
): Promise<GenerationStatusResponse> {
  return requestJson<GenerationStatusResponse>("ai-learning/day-content/status", {
    params: slugParams(courseSlug, { day }),
    fallbackMessage: "查询生成状态失败",
  });
}

/** 查看本人某天生成内容的全文（含小测答案与解析，供审阅） */
export async function getGeneratedDay(day: number, courseSlug?: string): Promise<GeneratedDay> {
  return requestJson<GeneratedDay>(`ai-learning/day-content/${day}`, {
    params: slugParams(courseSlug),
    fallbackMessage: "获取生成内容失败",
  });
}

/**
 * 显式触发生成某天内容（首生成与「重新生成」共用此接口）。
 *
 * 已有待审或已生效内容时后端会先撤下旧内容再生成。
 * 该请求立刻返回 `generating`，LLM 在后台跑；用 `getGenerationStatus` 轮询。
 */
export async function generateDayContent(
  day: number,
  courseSlug?: string,
): Promise<GenerationActionResponse> {
  return requestJson<GenerationActionResponse>(
    `ai-learning/day-content/${day}/generate`,
    {
      method: "POST",
      params: slugParams(courseSlug),
      fallbackMessage: "生成课程内容失败",
      timeoutMs: GENERATE_TIMEOUT_MS,
    },
  );
}

/** 审核通过：物化为可学内容（幂等，重复调用不会产生重复卡片） */
export async function approveGeneratedDay(
  day: number,
): Promise<GenerationActionResponse> {
  return requestJson<GenerationActionResponse>(
    `ai-learning/day-content/${day}/approve`,
    { method: "POST", fallbackMessage: "确认生效失败" },
  );
}

/** 弃用生成内容（同时撤下已物化的卡片），此后不再自动重生 */
export async function rejectGeneratedDay(
  day: number,
): Promise<GenerationActionResponse> {
  return requestJson<GenerationActionResponse>(
    `ai-learning/day-content/${day}/reject`,
    { method: "POST", fallbackMessage: "弃用失败" },
  );
}

/**
 * 让**第二家模型**审查某天生成的内容与小测（CHG-026）。
 *
 * 仅 `pending_review`（确认生效前）与 `active`（已生效复查）可审。
 * 结论仅建议：不门控、不影响「确认生效」、不自动重新生成。
 * 审查期间若点了「重新生成」，后端会以 409（`content_changed`）拒绝写入。
 */
export async function reviewDayContent(
  day: number,
): Promise<GenerationReviewResponse> {
  return requestJson<GenerationReviewResponse>(
    `ai-learning/day-content/${day}/review`,
    {
      method: "POST",
      fallbackMessage: "AI 审查失败",
      timeoutMs: REVIEW_TIMEOUT_MS,
    },
  );
}

/**
 * 按审查意见修订某天生成内容（主模型重写；仅 pending_review / active 且已审出问题）。
 *
 * 修订仍是同步生成级调用，走 300s 超时（与 BFF `REVISE_TIMEOUT_MS` 同值）。
 * 成功后旧审查结论清空、内容回到待审（active 修订会先撤下已物化内容）。
 */
export async function reviseDayContent(
  day: number,
): Promise<GenerationActionResponse> {
  return requestJson<GenerationActionResponse>(
    `ai-learning/day-content/${day}/revise`,
    {
      method: "POST",
      fallbackMessage: "按审查意见修订失败",
      timeoutMs: REVISE_GENERATE_TIMEOUT_MS,
    },
  );
}
