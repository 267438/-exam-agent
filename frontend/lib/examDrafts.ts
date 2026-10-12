/** 草稿仅存当前浏览器会话，按属主/任务/题版本隔离；24小时失效。 */
import type { ExamAttemptInput } from "@/types/exam";
const PREFIX = "exam-draft:";
export const examDraftKey = (uid: string, task: number, question: string, version: string) => `${PREFIX}${uid}:${task}:${question}:${version}`;
export function readExamDraft(key: string): ExamAttemptInput | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || "null");
    if (saved && Date.now() - saved.at < 86_400_000) return saved.data;
    sessionStorage.removeItem(key);
  } catch { /* 存储不可用仍可继续作答 */ }
  return null;
}
export function saveExamDraft(key: string, data: ExamAttemptInput) {
  try { sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), data })); } catch { /* 作答不依赖存储 */ }
}
export function removeExamDraft(key: string) {
  try { sessionStorage.removeItem(key); } catch { /* 无可清理草稿 */ }
}
export function clearExamDrafts() {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(PREFIX)) sessionStorage.removeItem(key);
  } catch { /* 未提供浏览器存储 */ }
}
