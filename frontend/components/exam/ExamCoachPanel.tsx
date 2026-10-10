"use client";
import { useEffect, useState } from "react";
import Card from "@/components/ui/Card";
import Button from "@/components/ui/Button";
import Banner from "@/components/ui/Banner";
import Textarea from "@/components/ui/Textarea";
import MarkdownView from "@/components/ai-learning/MarkdownView";
import { askExamCoach, getExamHint } from "@/services/examService";
import type { ExamQuestion, ExamTask } from "@/types/exam";

export default function ExamCoachPanel({ task, question, onTask }: { task: ExamTask; question: ExamQuestion; onTask: (t: ExamTask) => void }) {
  const [message, setMessage] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(min-width: 1024px)");
    const update = () => setExpanded(media.matches);
    void Promise.resolve().then(update);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  const disabled = busy || task.status !== "in_progress" || !question.available || Boolean(question.feedback);
  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : "解释失败，固定解析仍可继续"); } finally { setBusy(false); }
  };
  return <details className="rounded-lg border border-line bg-surface p-4" open={expanded} onToggle={e => setExpanded(e.currentTarget.open)}>
    <summary className="cursor-pointer text-lg font-semibold">卡住时再来这里 · 提示 / 教练</summary>
    <div className="mt-4 space-y-4">
      <p className="text-xs text-muted">提示后的作答单独记录为辅助练习。</p>
      {[1, 2].map(level => <Button className="w-full justify-start" key={level} variant="secondary" disabled={disabled} onClick={() => void run(async () => onTask(await getExamHint(task.id, question.id, level)))}>固定提示 {level} · {level === 1 ? "找比较关系" : "检查方法"}</Button>)}
      {question.hint && <Banner>{question.hint}</Banner>}
      <Button variant="ghost" disabled={disabled} onClick={() => void run(async () => onTask(await getExamHint(task.id, question.id, 3)))}>直接揭晓答案（记为辅助作答）</Button>
      <Card title="问 AI 教练">
        <Textarea aria-label="向AI教练提问" maxLength={1000} rows={3} placeholder="说说你卡在哪一步…" value={message} onChange={e => setMessage(e.target.value)} />
        <p className="my-2 text-xs text-muted">使用 token 额度；费用以厂商账单为准。失败后不自动重发。</p>
        <Button variant="secondary" loading={busy} disabled={disabled || !message.trim()} onClick={() => void run(async () => { const result = await askExamCoach(task.id, question.id, message); setReply(result.reply); onTask({ ...task, questions: task.questions.map(q => q.id === question.id ? { ...q, hint_level: Math.max(1, q.hint_level) } : q) }); })}>发送当前题问题</Button>
        {reply && <div className="mt-3"><p className="mb-2 text-xs text-muted">AI解释 · 不修改答案或计划</p><MarkdownView content={reply} /></div>}
      </Card>
      {error && <Banner tone="danger">{error}</Banner>}
      <details className="text-sm"><summary className="cursor-pointer">题目来源与版本</summary><p className="mt-2">{question.source.label}</p><p className="text-xs text-muted">{question.id} · v{question.version}</p></details>
    </div>
  </details>;
}
