/**
 * 自定义课程类型定义。
 * 字段名与后端 FastAPI 响应保持一致（snake_case）。
 */

import type { StoredReview } from "@/types/generationReview";

/** 课程状态 */
export type CourseStatus = "generating" | "failed" | "draft" | "active" | "completed";

/** 单天状态（由后端推导，不落库） */
export type DayStatus = "done" | "unlocked" | "locked";

/** 大纲中的一天 */
export interface OutlineDay {
  day: number;
  title: string;
  objectives: string[];
  estimated_minutes: number;
  /** 本天依据的资料块锚点；llm 模式或老课为空 */
  material_refs?: string[];
}

/** 锁定后的大纲 */
export interface CourseOutline {
  title: string;
  total_days: number;
  days: OutlineDay[];
  assumptions: string[];
  follow_up_question: string;
}

/** 详情页单天条目（大纲 + 推导状态 + 成绩） */
export interface CourseDetailDay extends OutlineDay {
  status: DayStatus;
  quiz_score: number | null;
  quiz_total: number | null;
}

/** 课程列表项 */
export interface CustomCourseSummary {
  id: number;
  title: string;
  topic: string;
  status: CourseStatus;
  total_days: number;
  passed_days: number;
  max_unlocked_day: number;
  current_day: number;
  created_at: string;
}

/** 课程详情 */
export interface CustomCourseDetail {
  id: number;
  title: string;
  topic: string;
  level: string;
  source_mode: "llm" | "materials";
  status: CourseStatus;
  target_days: number | null;
  daily_minutes: number | null;
  /** 创建时选填：课程描述（空串表示未提供） */
  description: string;
  /** 创建时选填：自我身份 / 背景（空串表示未提供） */
  learner_identity: string;
  outline: CourseOutline;
  assumptions: string[];
  follow_up_question: string;
  materials_count: number;
  created_at: string;
  confirmed_at: string;
  /** 大纲的 AI 审查结论（CHG-026）。从未审查时后端返回 `{}` */
  outline_ai_review: StoredReview;
  outline_ai_reviewed_at: string;
  outline_ai_review_model: string;
  /** 大纲生成失败原因（status=failed 时有值） */
  error_message: string;
  /** 是否已配置独立审查模型（读后端 settings）。false 时不渲染审查按钮 */
  ai_review_available: boolean;
  /** 审查模型名，用于「内容会发给谁」的知情提示 */
  ai_review_model_name: string;
  /** 推导字段 */
  max_unlocked_day: number;
  current_day: number;
  total_days: number;
  passed_days: number;
  days: CourseDetailDay[];
}

/** 上一天仍未掌握的错题摘要。不含答案。自建课只展示 question。 */
export interface PriorMiss {
  question: string;
  knowledge_point: string;
}

/** 一道小测题（无答案） */
export interface CourseQuizQuestion {
  index: number;
  question: string;
  options: { key: string; text: string }[];
  /** 对应当天知识点名称；没有时为空，前端仍按题号显示「知识点 N」 */
  knowledge_point?: string;
}

/**
 * 讲义（quiz 无答案）。
 *
 * ★ 这里**不含** `ai_review`：学习视图的契约是「quiz 无答案」，
 * 而审查意见可能直接点出答案。审查结论走独立的
 * `GET .../lessons/{day}/ai-review`（质检面板专用）。
 */
export interface CourseLesson {
  course_id: number;
  day: number;
  day_title: string;
  status: "generating" | "ready" | "failed";
  lesson_markdown: string;
  knowledge_points: string[];
  quiz: CourseQuizQuestion[];
  /** 上一天没稳住的题干。没有时为空数组 */
  prior_misses?: PriorMiss[];
  /** 生成失败原因（status=failed 时有值） */
  error_message: string;
  /** 只带配置投影：本部署能不能审 */
  ai_review_available: boolean;
  ai_review_model_name: string;
}

/** 取题响应 */
export interface QuizView {
  course_id: number;
  day: number;
  total: number;
  questions: CourseQuizQuestion[];
}

/** 单题判分结果 */
export interface QuizSubmitItem {
  question_index: number;
  correct: boolean;
  answer: string;
  explanation: string;
}

/** 判分响应 */
export interface QuizSubmitResult {
  course_id: number;
  day: number;
  score: number;
  total: number;
  passed: boolean;
  items: QuizSubmitItem[];
  current_day: number;
  max_unlocked_day: number;
}

/** 检索命中的本课来源 */
export interface CustomCourseSource {
  chunk_id: number;
  day: number | null;
  title: string;
  section_type: string;
  score: number;
  truncated: boolean;
}

/** 自建课已到期的已掌握点（题干 + 正确答案快照） */
export interface CourseRecallItem {
  id: number;
  course_id: number;
  day: number;
  question_index: number;
  question: string;
  answer: string;
  due_date: string;
  interval_days: number;
  status: "pending" | "done";
}

/** 本课到期召回列表 */
export interface CourseRecallList {
  course_id: number;
  items: CourseRecallItem[];
}

// ==================== 请求体 ====================

export interface MaterialInput {
  name: string;
  text: string;
}

export interface CourseCreateRequest {
  topic: string;
  level?: string;
  target_days?: number;
  daily_minutes?: number;
  /** 选填：课程描述，最多 500 字 */
  description?: string;
  /** 选填：自我身份 / 背景，最多 500 字 */
  learner_identity?: string;
  materials?: MaterialInput[];
}
