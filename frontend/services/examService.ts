import { requestJson } from "./http";
import type { ExamAdjustment, ExamAttemptInput, ExamCatalog, ExamFeedback, ExamGuideDocument, ExamPlan, ExamPreview, ExamProgress, ExamTarget, ExamTask, ExamToday } from "@/types/exam";

export { examKey } from "@/lib/examKey";
export const getExamCatalog = () => requestJson<ExamCatalog>("exam/catalog");
export const getExamGuide = () => requestJson<ExamGuideDocument>("exam/guide");
export const getExamToday = () => requestJson<ExamToday>("exam/today");
export const getExamProgress = () => requestJson<ExamProgress>("exam/progress");
export const previewExamPlan = (target: ExamTarget) => requestJson<ExamPreview>("exam/plans/preview", { method: "POST", body: target });
export const confirmExamPlan = (target: ExamTarget, basis: string, key: string) => requestJson<ExamPlan>("exam/plans/confirm", { method: "POST", body: { target, basis, idempotency_key: key } });
export const startExamDiagnostic = (key: string, count: 3 | 12 = 12) => requestJson<ExamTask>("exam/diagnostics", { method: "POST", body: { idempotency_key: key, count } });
export const getExamTask = (id: number) => requestJson<ExamTask>(`exam/tasks/${id}`);
export const startExamTask = (id: number) => requestJson<ExamTask>(`exam/tasks/${id}/start`, { method: "POST" });
export const examTaskAction = (id: number, action: string, text = "") => requestJson<ExamTask>(`exam/tasks/${id}/actions`, { method: "POST", body: { action, text } });
export const getExamHint = (id: number, question_id: string, level: number) => requestJson<ExamTask>(`exam/tasks/${id}/hints`, { method: "POST", body: { question_id, level } });
export const submitExamAttempt = (id: number, body: ExamAttemptInput) => requestJson<{ feedback: ExamFeedback; task: ExamTask }>(`exam/tasks/${id}/attempts`, { method: "POST", body });
export const reflectExamAttempt = (id: number, question: string, reason: string) => requestJson<ExamTask>(`exam/tasks/${id}/attempts/${question}/reflection`, { method: "POST", body: { error_reason: reason } });
export const askExamCoach = (id: number, question_id: string, message: string) => requestJson<{ reply: string; label: string }>(`exam/tasks/${id}/coach`, { method: "POST", body: { question_id, message }, timeoutMs: 150_000 });
export const adjustExamPlan = (id: number, body: { mode: "preview" | "confirm"; reason: "time" | "recover" | "next_week"; daily_minutes: number; expected_revision: number; basis?: string; idempotency_key?: string }) => requestJson<ExamAdjustment | ExamPlan>(`exam/plans/${id}/adjust`, { method: "POST", body });
