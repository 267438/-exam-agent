/**
 * 首页「今日待办」类型定义（CHG-037）。
 * 字段名与后端 FastAPI 响应保持一致（snake_case）。
 */

import type { GenerationStatus } from "@/types/aiLearning";
import type { CourseStatus } from "@/types/customCourse";

/**
 * 自定义课讲义状态。
 *
 * `not_generated` 是后端在「查无讲义行」时给出的哨兵值，
 * 与平台课 `GenerationStatus` 的 `not_generated` 字面量刻意一致，可共用一套文案。
 */
export type LessonStatus = "not_generated" | "generating" | "ready" | "failed";

/** 待办类型；href 与展示文案由前端按此映射（后端不感知前端路由） */
export type TodoKind =
  | "exam_session"
  | "review_due"
  | "learn_day"
  | "course_lesson"
  | "wrong_due"
  | "recall_due";

/** 到期复习汇总 */
export interface TodayReview {
  /** 到期未复习的知识卡张数 */
  count: number;
  /** 最长逾期天数，0 表示今天到期 */
  max_overdue_days: number;
  /** 其中属于薄弱点的张数 */
  weak_count: number;
}

/** 平台课（大模型学习）今日事实 */
export interface TodayPlatform {
  current_day: number;
  max_unlocked_day: number;
  total_days: number;
  /** 是否已全部学完（max_unlocked_day >= total_days） */
  completed: boolean;
  /** 仅 completed=false 时有值 */
  generation_status: GenerationStatus | "";
}

/** 单门自定义课程的今日事实 */
export interface TodayCourse {
  course_id: number;
  title: string;
  status: CourseStatus;
  current_day: number;
  total_days: number;
  passed_days: number;
  completed: boolean;
  /** 仅 status=active 且未完成时有值 */
  lesson_status: LessonStatus | "";
}

/** 已开始的公开课（含已学完）。未打开过的目录课不出现。 */
export interface TodayPublicCourse {
  course_slug: string;
  title: string;
  current_day: number;
  max_unlocked_day: number;
  total_days: number;
  completed: boolean;
  status: string;
  touched_at: string;
}

/** 一条今日待办（不含 href：前端路由由前端决定） */
export interface TodayTodoItem {
  plan_id?: number | null;
  estimated_minutes?: number | null;
  kind: TodoKind;
  /** 排序权重，越小越靠前（后端已排序） */
  priority: number;
  /** review_due / wrong_due / recall_due：到期条数 */
  count?: number | null;
  max_overdue_days: number;
  weak_count: number;
  /** learn_day / course_lesson：目标天数 */
  day?: number | null;
  total_days?: number | null;
  /** course_lesson / recall_due：课程 ID */
  course_id?: number | null;
  course_title: string;
  course_slug?: string;
  /** learn_day → generation_status；course_lesson → lesson_status */
  status: string;
  /** learn_day / course_lesson：当天讲义主题；空表示未知，前端回退课程名 */
  lesson_title?: string;
  /** 一句话摘要（公开课=练习目标标题，自建课=大纲首条目标）；空表示未知 */
  lesson_summary?: string;
  /** 当天小测题量；0 表示未知或讲义未就绪 */
  quiz_question_count?: number;
}

/** 今日待办聚合响应 */
export interface TodayResponse {
  /** 服务端本地日期 YYYY-MM-DD */
  as_of: string;
  platform: TodayPlatform;
  reviews: TodayReview;
  courses: TodayCourse[];
  public_courses?: TodayPublicCourse[];
  todos: TodayTodoItem[];
}
