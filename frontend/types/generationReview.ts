/**
 * 生成内容 AI 审查类型定义（CHG-026）。
 *
 * 字段名与后端 Pydantic 响应保持一致（snake_case）。
 *
 * ⚠️ 命名约定：``ai_review`` 是**第二家模型的审查结论**（对象），
 * 与 ``GeneratedDay.review``（**复习衔接块数组**）语义无关，切勿互相传递。
 */

/** 审查判定：可用 / 有小问题仍可用 / 有明显问题。 */
export type ReviewVerdict = "pass" | "warn" | "fail";

/** 问题严重度，前端按 high → low 排序。 */
export type ReviewSeverity = "high" | "medium" | "low";

/** 问题分类。``correctness``（正确性疑问）可能剧透答案，讲义质检区默认折叠。 */
export type ReviewCategory =
  | "correctness"
  | "coverage"
  | "progression"
  | "difficulty"
  | "consistency"
  | "clarity";

/** 一条审查意见。 */
export interface ReviewIssue {
  severity: ReviewSeverity;
  category: ReviewCategory;
  /** 定位信息，如「Day 3 / 第 2 题」 */
  target: string;
  problem: string;
  /** 修改建议，可为空（允许只指出问题） */
  suggestion: string;
}

/** 一次审查的结论。 */
export interface GenerationReview {
  verdict: ReviewVerdict;
  /** 0~100，**仅展示**、不参与任何判定 */
  score: number;
  summary: string;
  issues: ReviewIssue[];
}

/**
 * 详情接口里带的审查结论。
 *
 * 后端在「从未审查」时返回空对象 ``{}``（老行还可能是 null），
 * 因此这里是 ``Partial``；判断「有没有结论」一律看 ``verdict`` 是否存在。
 */
export type StoredReview = Partial<GenerationReview>;

/** 审查 POST 的统一响应体。 */
export interface GenerationReviewResponse {
  review: GenerationReview;
  reviewed_at: string;
  model: string;
}

/** 讲义审查的只读响应（质检面板刷新专用）。 */
export interface LessonAiReviewResponse {
  review: StoredReview;
  reviewed_at: string;
  model: string;
  /** 是否已配置审查模型（读后端 settings，与具体行无关） */
  ai_review_available: boolean;
  /** 审查模型名，用于按钮旁明示「内容会发给哪家模型」 */
  ai_review_model_name: string;
}

/** 严重度排序权重。 */
export const SEVERITY_ORDER: Record<ReviewSeverity, number> = {
  high: 0,
  medium: 1,
  low: 2,
};

/** 严重度标签（中文展示用）。 */
export const SEVERITY_LABEL: Record<ReviewSeverity, string> = {
  high: "严重",
  medium: "一般",
  low: "轻微",
};

/** 分类标签（中文展示用）。 */
export const CATEGORY_LABEL: Record<string, string> = {
  correctness: "正确性",
  coverage: "覆盖度",
  progression: "递进性",
  difficulty: "难度",
  consistency: "一致性",
  clarity: "表述",
};

/** 判定徽标文案与配色（类名取自 globals.css 的设计 token）。 */
export const VERDICT_VIEW: Record<ReviewVerdict, { text: string; tone: string }> = {
  pass: { text: "可用", tone: "bg-success-subtle border-success-border text-success-strong" },
  warn: { text: "有可疑点", tone: "bg-warning-subtle border-warning-border text-warning-strong" },
  fail: { text: "有明显问题", tone: "bg-danger-subtle border-danger-border text-danger-strong" },
};
