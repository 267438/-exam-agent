export interface ExamTarget {
  exam: "河南省考";
  year: number | null;
  position: "未知" | "市级以上" | "县级以下";
  daily_minutes: number;
  weekly_minutes: number[] | null;
  experience: "刚开始" | "学过一些";
}
export interface ExamSkill {
  id: string; title: string; outcome: string; prerequisites: string[]; available?: boolean;
  state?: string; state_label?: string; independent_correct?: number; independent_total?: number;
  delayed_correct?: number; delayed_total?: number; assisted_total?: number; repeat_total?: number;
  sample_insufficient?: boolean; needs_foundation?: boolean; median_seconds?: number | null;
}
export interface ExamCatalog {
  title: string; content_version: string; available_questions: number; unpublished_count: number;
  skills: ExamSkill[]; future_skills: string[]; notice: string;
}
export interface ExamTaskSummary {
  id: number; plan_id: number | null; kind: string; title: string; skill_id: string;
  scheduled_date: string; original_due_date: string | null; estimated_minutes: number;
  reason: string; status: "pending" | "in_progress" | "paused" | "completed" | "cancelled";
}
export interface ExamPlan {
  id: number; revision: number; status: string; target_snapshot: ExamTarget; weekly_minutes: number[];
  week_start: string; week_end: string; content_version: string;
  week_snapshot: { focus: ExamSkill; shortage: boolean; tasks: PreviewTask[] };
  change_history: { at: string; reason: string; before: number | number[]; after: number | number[] }[];
}
export interface PreviewTask {
  kind: string; title: string; skill_id: string; scheduled_date: string; estimated_minutes: number;
  reason: string; question_count: number; repeat: boolean;
}
export interface ExamPreview {
  basis: string; target: ExamTarget; weekly_minutes: number[]; week_start: string; week_end: string;
  focus: ExamSkill; content_version: string; shortage: boolean; notice: string; tasks: PreviewTask[];
}
export interface ExamToday {
  status: "not_started" | "active"; as_of: string; plan: ExamPlan | null; tasks: ExamTaskSummary[];
  budget: number; expired: boolean; overdue_count?: number; pending_reviews?: number; suggest_retest?: boolean;
}
export interface ExamAttemptRecord {
  id: number; task_id: number; skill_id: string; purpose: string; correct: boolean | null;
  hint_level: number; repeat: boolean; evaluation_status: string; submitted_at: string; error_reason: string;
}
export interface ExamProgress {
  skills: ExamSkill[]; plan: ExamPlan | null; tasks: ExamTaskSummary[];
  recent_attempts: ExamAttemptRecord[]; diagnostic_task: ExamTaskSummary | null; notice: string;
}
export interface ExamFeedback {
  submission_id: string;
  answer: string; analysis: string; correct: boolean | null; user_answer: string | null;
  reasoning: string; evaluation_status: string; assisted: boolean; repeat: boolean;
  error_reason: string; error_reason_source: string; persisted: boolean; archive_pending: boolean;
}
export interface ExamQuestion {
  id: string; version: string; skill_id: string; stem: string;
  options: { key: string; text: string }[]; difficulty: string;
  source: { type: string; label: string }; available: boolean; hint_level: number;
  hint?: string; feedback?: ExamFeedback; revealed?: { answer: string; analysis: string };
}
export interface ExamTask extends ExamTaskSummary {
  questions: ExamQuestion[]; question_count: number; recall_required: boolean; recall_text: string;
  note: string; lesson: string; shortage: boolean; coach_available: boolean; plan_active: boolean;
}
export interface ExamAdjustment {
  basis: string; reason: string; before: number | number[]; after: number | number[]; notice: string;
  week?: ExamPreview; kept?: ExamTaskSummary[]; postponed?: ExamTaskSummary[];
  replacement_tasks?: { kind: string; title: string; estimated_minutes: number }[];
}
export interface ExamGuideFact {
  id: string; text: string; source_label: string; source_url: string; published_on: string;
}
export interface ExamGuideStep {
  title: string; text: string; fact_ids: string[];
}
export interface ExamGuideSection {
  id: string; title: string; paragraphs: string[]; bullets: string[];
  steps: ExamGuideStep[]; fact_ids: string[];
}
export interface ExamGuideDocument {
  exam: string; edition: string; title: string; official_home: string; disclaimer: string;
  available: boolean; notice: string; cycle_status: "current" | "past"; cycle_note: string;
  sections: ExamGuideSection[]; facts: ExamGuideFact[];
}
export interface ExamAttemptInput {
  submission_id: string; question_id: string; answer: string | null; skipped: boolean; reasoning: string;
  confidence: string | null; elapsed_seconds: number | null; timing_valid: boolean; error_reason: string;
}
