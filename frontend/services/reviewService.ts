/**
 * 错题本服务：封装 /api/review/* 接口调用 —— CHG-010 改为同源 BFF 代理。
 *
 * 注意：错题现在按用户隔离，后端对「他人的错题 ID」统一返回 404，
 * 因此这里把 404 的文案原样透出即可，前端无需额外处理。
 */

import {
  WrongQuestion,
  WrongQuestionCreate,
  WrongQuestionUpdate,
  WrongQuestionListResponse,
  WrongQuestionQuery,
} from "@/types/review";
import { requestJson } from "./http";

/** 获取错题列表（分页 + 筛选，仅当前用户） */
export async function getWrongQuestions(
  params: WrongQuestionQuery = {},
): Promise<WrongQuestionListResponse> {
  return requestJson<WrongQuestionListResponse>("review/questions", {
    params: {
      module: params.module,
      mastery_level: params.mastery_level,
      due: params.due,
      page: params.page,
      page_size: params.page_size,
    },
    fallbackMessage: "获取错题列表失败",
  });
}

/** 获取单条错题详情（仅限本人，他人返回 404） */
export async function getWrongQuestion(id: number): Promise<WrongQuestion> {
  return requestJson<WrongQuestion>(`review/questions/${id}`, {
    fallbackMessage: "获取错题详情失败",
  });
}

/** 创建错题记录（归属由服务端按会话强制写入） */
export async function createWrongQuestion(
  data: WrongQuestionCreate,
): Promise<WrongQuestion> {
  return requestJson<WrongQuestion>("review/questions", {
    method: "POST",
    body: data,
    fallbackMessage: "创建错题失败",
  });
}

/** 更新错题记录（仅限本人） */
export async function updateWrongQuestion(
  id: number,
  data: WrongQuestionUpdate,
): Promise<WrongQuestion> {
  return requestJson<WrongQuestion>(`review/questions/${id}`, {
    method: "PUT",
    body: data,
    fallbackMessage: "更新错题失败",
  });
}

/** 删除错题记录（仅限本人） */
export async function deleteWrongQuestion(id: number): Promise<void> {
  await requestJson<void>(`review/questions/${id}`, {
    method: "DELETE",
    fallbackMessage: "删除错题失败",
  });
}
