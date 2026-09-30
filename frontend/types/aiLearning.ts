/**
 * 大模型学习相关类型定义。
 * 字段名与后端 FastAPI/Pydantic 响应保持一致（snake_case）。
 */

import type { StoredReview } from "@/types/generationReview";

/** 路线中的一天 */
export interface LearningDay {
  day: number;
  stage: string;
  topic: string;
  difficulty: string;
  /** done=已完成，unlocked=可学习，locked=未解锁 */
  status: "done" | "unlocked" | "locked";
  study_date: string;
  quiz_score: number | null;
  quiz_total: number | null;
  learned_count: number;
  practice_available?: boolean;
  practice_submitted?: boolean;
}

/** 学习进度总览 */
export interface LearningProgress {
  current_day: number;
  /** 已通过的最大天数（0 表示还没通过任何一天） */
  max_unlocked_day: number;
  total_days: number;
  course_slug?: string;
  course_title?: string;
  allow_generated_days?: boolean;
  last_study_date: string;
  days_since_last: number | null;
  learned_count: number;
  weak_points: string[];
  progress_notes: string[];
  review_due: number;
  review_total: number;
  days: LearningDay[];
}

/** 检索命中的知识卡来源 */
export interface AskSource {
  chunk_id: number;
  day: number;
  title: string;
  section_type: string;
  sub_types: string[];
  score: number;
  is_weak: boolean;
  truncated: boolean;
  citation: string;
}

/** 检索增强问答响应 */
export interface AskResponse {
  answer: string;
  sources: AskSource[];
  /** 注入的知识块字符数（数据外发面度量） */
  knowledge_chars: number;
  retrieval_empty: boolean;
}

/** 学习内容中的一个块（按笔记文档顺序：复习 → 知识点 → 练习目标 → 策略） */
export interface LessonSection {
  chunk_id: number;
  /** review / knowledge / exercise / strategy */
  section_type: string;
  /** 中文标签，由后端给出 */
  section_label: string;
  /** knowledge 的子锚点：concept / scenario / interview / tool */
  sub_types: string[];
  title: string;
  /** Markdown 正文 */
  content: string;
  char_count: number;
}

/** 上一天仍未掌握的错题摘要。不含答案。 */
export interface PriorMiss {
  /** 题干，最多 80 字 */
  question: string;
  /** 公开课为知识点标题；自建课为空串 */
  knowledge_point: string;
}

/** 某一天的学习内容 */
export interface LearningLesson {
  day: number;
  topic: string;
  stage: string;
  difficulty: string;
  /** done / unlocked / locked */
  status: string;
  /** 上一个有内容的天，无则 null */
  prev_day: number | null;
  /** 下一个有内容的天，无则 null */
  next_day: number | null;
  total_chars: number;
  knowledge_count: number;
  sections: LessonSection[];
  /** 上一天没稳住的题干。没有时为空数组 */
  prior_misses: PriorMiss[];
  /**
   * 该天的按需生成状态。
   * 非 active 时 sections 必为空，应由生成/审阅面板接管展示。
   */
  generation_status: GenerationStatus;
  project_contract?: ProjectContract | null;
  practice_evidence?: PracticeEvidence | null;
}

export interface ProjectContract {
  version: number;
  project: string;
  artifact: string;
  objectives: string[];
  checks: string[];
  sources: string[];
  transfer_task?: string;
  checkpoint?: string;
  extensions?: string[];
}

export interface PracticeEvidence {
  command: string;
  result: string;
  checked_items: number[];
  submitted_at: string;
  contract_version: number;
}

export type RecallOutcome = "remembered" | "partial" | "forgot";

/** 一道小测题 */
export interface QuizQuestion {
  chunk_id: number;
  index: number;
  content: string;
  options: { key: string; text: string }[];
  has_options: boolean;
  /** 对应当天知识点标题；没有时为空，前端仍按题号显示「知识点 N」 */
  knowledge_point?: string;
}

/** 取题响应 */
export interface QuizResponse {
  day: number;
  questions: QuizQuestion[];
  answer_exposed: boolean;
  note: string;
  /** 是否已通过全部已生成的课程（此后无新题目可练） */
  all_done: boolean;
  /** 该天的按需生成状态 */
  generation_status: GenerationStatus;
}

/** 单题判分结果 */
export interface QuizGradeItem {
  question_index: number;
  /** 正确 / 部分正确 / 错误 / 无法判定 */
  judgement: string;
  basis: string;
  reason_type: string;
  correct_conclusion: string;
}

/** 判分响应 */
export interface QuizSubmitResponse {
  day: number;
  score: number;
  total: number;
  judged: number;
  items: QuizGradeItem[];
  next_action: string;
  /** 写入错题本的条数 */
  persisted: number;
  persist_error?: string;
  /** 满分通过后可进入的下一 Day；未通过或内容未生成时为 null */
  next_day: number | null;
}

/** 一条到期复习项 */
export interface ReviewItem {
  chunk_id: number;
  review_id: number;
  day: number;
  title: string;
  section_type: string;
  is_weak: boolean;
  due_date: string;
  overdue_days: number;
  interval_days: number;
  review_count: number;
  course_slug?: string;
  cue: string;
  reference: string;
}

/** 到期复习列表 */
export interface DueReviewResponse {
  as_of: string;
  count: number;
  max_overdue_days: number;
  items: ReviewItem[];
}

/** 完成复习响应 */
export interface CompleteReviewResponse {
  chunk_id: number;
  day: number;
  title: string;
  next_due_date: string;
  interval_days: number;
  review_count: number;
}

// ==================== 用户私有资料（CHG-010）====================

/** 一条私有资料卡 */
export interface MaterialItem {
  chunk_id: number;
  day: number;
  title: string;
  section_type: string;
  content: string;
  tags: string[];
  char_count: number;
  created_at: string;
}

/** 私有资料列表响应 */
export interface MaterialListResponse {
  count: number;
  items: MaterialItem[];
}

// ==================== 按需生成下一日课程 ====================

/**
 * 某天的按需生成状态。
 *
 * - `missing`        尚未生成
 * - `generating`     正在生成（前端应轮询）
 * - `pending_review` 已生成，待人工审核（**此时内容不可学、不可出题**）
 * - `active`         已生效，内容可学可出题
 * - `failed`         生成失败，可重试
 * - `rejected`       已弃用，不会自动重生
 */
export type GenerationStatus =
  | "missing"
  | "generating"
  | "pending_review"
  | "active"
  | "failed"
  | "rejected";

/** 生成状态查询响应（前端轮询用） */
export interface GenerationStatusResponse {
  day: number;
  status: GenerationStatus;
  /** status=failed 时的失败原因 */
  error_message: string;
  updated_at: string;
}

/** 生成内容里的普通块（复习衔接 / 动手练习 / 学习策略） */
export interface GeneratedBlock {
  title: string;
  content: string;
}

/** 生成内容里的知识点块 */
export interface GeneratedKnowledge {
  title: string;
  content: string;
  sub_types: string[];
  tags: string[];
}

/**
 * 生成内容里的小测题。
 *
 * 含 `answer` 与 `explanation`，仅返回给本人审阅；
 * 题库原文不含答案（与平台课程行为一致）。
 */
export interface GeneratedQuizItem {
  question: string;
  options: { key: string; text: string }[];
  answer: string;
  explanation: string;
}

/**
 * 某天生成内容的完整审阅视图（含答案与解析，仅本人可见）。
 *
 * ⚠️ `review` 与 `ai_review` 是两件事：
 * - `review`    —— **复习衔接块数组**（生成内容的一部分）；
 * - `ai_review` —— **第二家模型**给出的审查结论（CHG-026，对象）。
 * 把 `data.review` 传给审查面板就是 bug。
 */
export interface GeneratedDay {
  day: number;
  status: GenerationStatus;
  topic: string;
  stage: string;
  difficulty: string;
  error_message: string;
  updated_at: string;
  review: GeneratedBlock[];
  knowledge: GeneratedKnowledge[];
  exercise: GeneratedBlock[];
  strategy: GeneratedBlock[];
  quiz: GeneratedQuizItem[];
  /** AI 审查结论（仅建议）。从未审查时后端返回 `{}` */
  ai_review: StoredReview;
  ai_reviewed_at: string;
  ai_review_model: string;
  /** 是否已配置独立审查模型（读后端 settings） */
  ai_review_available: boolean;
  /** 审查模型名，用于「内容会发给谁」的知情提示 */
  ai_review_model_name: string;
}

/** 生成 / 审核动作的响应（approve / reject / generate 共用） */
export interface GenerationActionResponse {
  day: number;
  status: GenerationStatus;
  /** approve 时实际物化（替换）的 chunk 条数 */
  materialized_chunks: number;
}
