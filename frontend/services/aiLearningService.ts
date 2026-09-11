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
  LearningLesson,
  LearningProgress,
  MaterialItem,
  MaterialListResponse,
  QuizResponse,
  QuizSubmitResponse,
} from "@/types/aiLearning";
import { requestJson } from "./http";

/** 获取学习进度总览（含 25 天路线与门控上限） */
export async function getLearningProgress(): Promise<LearningProgress> {
  return requestJson<LearningProgress>("ai-learning/progress", {
    fallbackMessage: "获取学习进度失败",
  });
}

/** 获取到期复习项（薄弱点优先、逾期越久越靠前） */
export async function getDueReviews(): Promise<DueReviewResponse> {
  return requestJson<DueReviewResponse>("ai-learning/review/due", {
    fallbackMessage: "获取到期复习失败",
  });
}

/** 标记某张知识卡复习完成，返回推进后的间隔 */
export async function completeReview(
  chunkId: number,
): Promise<CompleteReviewResponse> {
  return requestJson<CompleteReviewResponse>(
    `ai-learning/review/${chunkId}/complete`,
    { method: "POST", fallbackMessage: "标记复习完成失败" },
  );
}

/** 取某天的学习内容。不传 day 时后端取「当前应学习的 Day」 */
export async function getLesson(day?: number): Promise<LearningLesson> {
  return requestJson<LearningLesson>("ai-learning/lesson", {
    params: { day },
    fallbackMessage: "获取学习内容失败",
  });
}

/** 取小测题目。不传 day 时后端按「当前应练习的 Day」自动选天 */
export async function getQuiz(day?: number): Promise<QuizResponse> {
  return requestJson<QuizResponse>("ai-learning/quiz", {
    params: { day },
    fallbackMessage: "获取小测失败",
  });
}

/** 提交小测作答，后端对照知识点原文判分并落库 */
export async function submitQuiz(
  day: number,
  answers: { question_index: number; answer: string }[],
): Promise<QuizSubmitResponse> {
  return requestJson<QuizSubmitResponse>("ai-learning/quiz/submit", {
    method: "POST",
    body: { day, answers },
    fallbackMessage: "提交小测失败",
  });
}

/** 检索增强问答（非流式） */
export async function askLearning(
  question: string,
  topK?: number,
): Promise<AskResponse> {
  return requestJson<AskResponse>("ai-learning/ask", {
    method: "POST",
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
