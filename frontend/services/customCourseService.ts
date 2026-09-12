/**
 * 自定义课程服务：封装 /api/custom-courses/* 调用。
 *
 * 浏览器不直连 FastAPI，全部走同源 BFF 代理 `/api/proxy/custom-courses/*`。
 */

import { ApiError, requestJson, requestStream } from "./http";
import {
  CourseCreateRequest,
  CourseLesson,
  CustomCourseDetail,
  CustomCourseSummary,
  QuizSubmitResult,
  QuizView,
} from "@/types/customCourse";

/** 讲义生成可能耗时 10–40s，单独放宽超时到 90s。 */
const LESSON_TIMEOUT_MS = 90_000;
/** 409「正在生成」时每 2s 轮询一次，最多 30 次（约 60s）。 */
const GENERATING_POLL_INTERVAL_MS = 2_000;
const GENERATING_MAX_POLLS = 30;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** 创建课程并生成大纲 */
export async function createCourse(
  body: CourseCreateRequest,
): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>("custom-courses", {
    method: "POST",
    body,
    fallbackMessage: "创建课程失败",
    timeoutMs: LESSON_TIMEOUT_MS,
  });
}

/** 当前用户的课程列表 */
export async function listCourses(): Promise<{
  items: CustomCourseSummary[];
  total: number;
}> {
  return requestJson<{ items: CustomCourseSummary[]; total: number }>(
    "custom-courses",
    { fallbackMessage: "获取课程列表失败" },
  );
}

/** 课程详情 */
export async function getCourse(id: number): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>(`custom-courses/${id}`, {
    fallbackMessage: "获取课程失败",
  });
}

/** 重新生成大纲（仅草稿） */
export async function regenerateOutline(id: number): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>(`custom-courses/${id}/regenerate-outline`, {
    method: "POST",
    fallbackMessage: "重新生成大纲失败",
    timeoutMs: LESSON_TIMEOUT_MS,
  });
}

/** 确认开课 */
export async function confirmCourse(id: number): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>(`custom-courses/${id}/confirm`, {
    method: "POST",
    fallbackMessage: "确认课程失败",
  });
}

/** 删除课程（后端返回 204） */
export async function deleteCourse(id: number): Promise<void> {
  await requestJson<void>(`custom-courses/${id}`, {
    method: "DELETE",
    fallbackMessage: "删除课程失败",
  });
}

/**
 * 取某天讲义：同步生成可能 10–40s；
 * 后端返回 409 `code="generating"` 时轮询等待，最多约 60s。
 */
export async function getLesson(id: number, day: number): Promise<CourseLesson> {
  const path = `custom-courses/${id}/lessons/${day}`;
  for (let attempt = 0; attempt < GENERATING_MAX_POLLS; attempt += 1) {
    try {
      return await requestJson<CourseLesson>(path, {
        fallbackMessage: "获取讲义失败",
        timeoutMs: LESSON_TIMEOUT_MS,
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && err.code === "generating") {
        if (attempt === GENERATING_MAX_POLLS - 1) break;
        await sleep(GENERATING_POLL_INTERVAL_MS);
        continue;
      }
      throw err;
    }
  }
  throw new Error("讲义仍在生成，请稍后刷新");
}

/** 取某天小测题目（无答案） */
export async function getQuiz(id: number, day: number): Promise<QuizView> {
  return requestJson<QuizView>(`custom-courses/${id}/quiz/${day}`, {
    fallbackMessage: "获取小测失败",
  });
}

/** 提交小测作答并判分 */
export async function submitQuiz(
  id: number,
  day: number,
  answers: { question_index: number; answer: string }[],
): Promise<QuizSubmitResult> {
  return requestJson<QuizSubmitResult>(`custom-courses/${id}/quiz/${day}/submit`, {
    method: "POST",
    body: { answers },
    fallbackMessage: "提交小测失败",
  });
}

/** 本课问答（SSE 流式）：事件格式与 ai-learning 一致 */
export async function askCourse(id: number, question: string): Promise<Response> {
  return requestStream(`custom-courses/${id}/ask`, { question }, "提问失败");
}
