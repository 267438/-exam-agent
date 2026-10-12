/**
 * 自定义课程服务：封装 /api/custom-courses/* 调用。
 *
 * 浏览器不直连 FastAPI，全部走同源 BFF 代理 `/api/proxy/custom-courses/*`。
 */

import { ApiError, requestJson, requestStream } from "./http";
import {
  CourseCreateRequest,
  CourseLesson,
  CourseRecallItem,
  CourseRecallList,
  CustomCourseDetail,
  CustomCourseSummary,
  QuizSubmitResult,
  QuizView,
} from "@/types/customCourse";
import {
  GenerationReviewResponse,
  LessonAiReviewResponse,
} from "@/types/generationReview";

/**
 * AI 审查的超时上限（毫秒）。
 *
 * ★ 必须与后端审查时钟**配套**：
 * `generation_review_service.REVIEW_REQUEST_TIMEOUT.read` = 120s，
 * 单次审查最多调用 LLM 2 次（JSON 模式 + 降级文本）≈ 240s，
 * 因此留到 300s（与 BFF 的 `REVIEW_TIMEOUT_MS` 同值）。
 * 该值经 2026-09-16 实测标定（GLM-5.3-Flash 单次 p100 ≈ 60.5s）。
 *
 * ⚠️ `requestJson` **不传 timeoutMs 就永不超时**；审查方法必须显式传入，
 * 否则「超时后可重试」不会发生，界面会一直转圈到浏览器自己放弃。
 */
export const REVIEW_TIMEOUT_MS = 300_000;
/** 与后端 GENERATING_TIMEOUT_SECONDS=300 对齐：2.5s × 120 次 = 300s。 */
const GENERATING_POLL_INTERVAL_MS = 2_500;
const GENERATING_MAX_POLLS = 120;
/** 占位 POST 应秒回；给网络余量，不再按 LLM 时长留 90s。 */
const CLAIM_TIMEOUT_MS = 15_000;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** 创建课程占位（大纲在后台生成，立刻返回 generating） */
export async function createCourse(
  body: CourseCreateRequest,
): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>("custom-courses", {
    method: "POST",
    body,
    fallbackMessage: "创建课程失败",
    timeoutMs: CLAIM_TIMEOUT_MS,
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

/** 重新生成大纲（仅草稿 / 失败）：立刻返回 generating */
export async function regenerateOutline(id: number): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>(`custom-courses/${id}/regenerate-outline`, {
    method: "POST",
    fallbackMessage: "重新生成大纲失败",
    timeoutMs: CLAIM_TIMEOUT_MS,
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
 * 显式触发某天讲义生成（占位后立刻返回）。
 */
export async function generateLesson(id: number, day: number): Promise<CourseLesson> {
  return requestJson<CourseLesson>(`custom-courses/${id}/lessons/${day}/generate`, {
    method: "POST",
    fallbackMessage: "触发生成讲义失败",
    timeoutMs: CLAIM_TIMEOUT_MS,
  });
}

/**
 * 取某天讲义（只读）。尚未生成则先 POST generate，再轮询 409 generating。
 */
export async function getLesson(id: number, day: number): Promise<CourseLesson> {
  const path = `custom-courses/${id}/lessons/${day}`;
  let kicked = false;
  for (let attempt = 0; attempt < GENERATING_MAX_POLLS; attempt += 1) {
    try {
      return await requestJson<CourseLesson>(path, {
        fallbackMessage: "获取讲义失败",
      });
    } catch (err) {
      const generating =
        err instanceof ApiError && err.status === 409 && err.code === "generating";
      const missing =
        err instanceof ApiError && err.status === 404 && err.code === "not_generated";
      if (!generating && !missing) throw err;
      if (missing && !kicked) {
        kicked = true;
        try {
          const view = await generateLesson(id, day);
          if (view.status === "ready") return view;
        } catch (kickErr) {
          const stillBusy =
            kickErr instanceof ApiError &&
            kickErr.status === 409 &&
            kickErr.code === "generating";
          if (!stillBusy) throw kickErr;
        }
      }
      if (attempt === GENERATING_MAX_POLLS - 1) break;
      await sleep(GENERATING_POLL_INTERVAL_MS);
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

// ==================== 生成内容 AI 审查（CHG-026）====================
//
// 由**第二家模型**审查 LLM 生成物，结论仅建议：不门控、不自动重新生成。
// 未配置 `REVIEW_LLM_*` 时后端 503，且详情 GET 的 `ai_review_available=false`
// 会让界面直接不渲染按钮——正常情况下用户碰不到 503。

/** 审查草稿大纲（仅 draft 可审） */
export async function reviewOutline(
  id: number,
): Promise<GenerationReviewResponse> {
  return requestJson<GenerationReviewResponse>(
    `custom-courses/${id}/review-outline`,
    {
      method: "POST",
      fallbackMessage: "AI 审查失败",
      timeoutMs: REVIEW_TIMEOUT_MS,
    },
  );
}

/** 审查某天讲义与小测（讲义须已就绪） */
export async function reviewLesson(
  id: number,
  day: number,
): Promise<GenerationReviewResponse> {
  return requestJson<GenerationReviewResponse>(
    `custom-courses/${id}/lessons/${day}/review`,
    {
      method: "POST",
      fallbackMessage: "AI 审查失败",
      timeoutMs: REVIEW_TIMEOUT_MS,
    },
  );
}

/**
 * 只读某天讲义的审查结论（质检面板刷新用）。
 *
 * 不并入 `getLesson`：学习视图的契约是「quiz 无答案」，
 * 而审查意见可能直接点出答案。
 */
export async function getLessonAiReview(
  id: number,
  day: number,
): Promise<LessonAiReviewResponse> {
  return requestJson<LessonAiReviewResponse>(
    `custom-courses/${id}/lessons/${day}/ai-review`,
    { fallbackMessage: "获取审查结论失败" },
  );
}

/**
 * 修订调用的超时上限（毫秒）。
 *
 * 修订是**主模型的完整生成调用**（与「重新生成大纲 / 讲义」同级），
 * 必须与 BFF 的 `REVISE_TIMEOUT_MS`（app/api/proxy/[...path]/route.ts）同值；
 * 300s 覆盖 2×120s read + 重试 + 网络余量。
 */
const REVISE_TIMEOUT_MS = 300_000;

/** 按审查意见修订草稿大纲（仅 draft 且已审出问题；成功后旧结论清空） */
export async function reviseOutline(id: number): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>(`custom-courses/${id}/revise-outline`, {
    method: "POST",
    fallbackMessage: "按审查意见修订大纲失败",
    timeoutMs: REVISE_TIMEOUT_MS,
  });
}

/** 按审查意见修订某天讲义（须已就绪且已审出问题；成功后该天小测需重做） */
export async function reviseLesson(id: number, day: number): Promise<CourseLesson> {
  return requestJson<CourseLesson>(`custom-courses/${id}/lessons/${day}/revise`, {
    method: "POST",
    fallbackMessage: "按审查意见修订讲义失败",
    timeoutMs: REVISE_TIMEOUT_MS,
  });
}

/** 本课已到期的已掌握点。只读，不改到期日。 */
export async function listDueRecalls(id: number): Promise<CourseRecallList> {
  return requestJson<CourseRecallList>(`custom-courses/${id}/recalls`, {
    fallbackMessage: "获取已掌握的点失败",
  });
}

/** 记一笔：还记得则拉长间隔，没记住则明天再出现。 */
export async function completeRecall(
  id: number,
  recallId: number,
  remembered: boolean,
): Promise<CourseRecallItem> {
  return requestJson<CourseRecallItem>(
    `custom-courses/${id}/recalls/${recallId}/complete`,
    {
      method: "POST",
      body: { remembered },
      fallbackMessage: "记录复习结果失败",
    },
  );
}

/** 整单重生成某天讲义（须已就绪且为当前学习天；成功后该天小测需重做） */
export async function regenerateLesson(id: number, day: number): Promise<CourseLesson> {
  return requestJson<CourseLesson>(`custom-courses/${id}/lessons/${day}/regenerate`, {
    method: "POST",
    fallbackMessage: "重新生成讲义失败",
    timeoutMs: REVISE_TIMEOUT_MS,
  });
}
