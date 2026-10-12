"use client";
import { useEffect, useRef, useState } from "react";
import Button from "@/components/ui/Button";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Textarea from "@/components/ui/Textarea";
import MarkdownView from "@/components/ai-learning/MarkdownView";
import { examKey, reflectExamAttempt, submitExamAttempt } from "@/services/examService";
import { examDraftKey, readExamDraft, removeExamDraft, saveExamDraft } from "@/lib/examDrafts";
import type { ExamAttemptInput, ExamQuestion, ExamTask } from "@/types/exam";

export default function ExamQuestionForm({ task, question, userId, onTask, onNext, last }: { task: ExamTask; question: ExamQuestion; userId: string; onTask: (t: ExamTask) => void; onNext: () => void; last: boolean }) {
  const [draft, setDraft] = useState<ExamAttemptInput>({ submission_id: "", question_id: question.id, answer: null, skipped: false, reasoning: "", confidence: null, elapsed_seconds: null, timing_valid: true, error_reason: "待确认" });
  const [seconds, setSeconds] = useState(0);
  const [restored, setRestored] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retrying, setRetrying] = useState(false);
  const pending = useRef<ExamAttemptInput | null>(null);
  const timing = useRef(true);
  const key = examDraftKey(userId, task.id, question.id, question.version);
  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      const saved = readExamDraft(key);
      if (!cancelled) {
        if (saved && !question.feedback) { setDraft(saved); setRestored(true); timing.current = false; }
        else setDraft(d => ({ ...d, submission_id: examKey() }));
      }
    });
    return () => { cancelled = true; };
  }, [key, question.feedback]);
  useEffect(() => {
    if (task.status !== "in_progress" || question.feedback) return;
    const interval = window.setInterval(() => setSeconds(s => s + 1), 1000);
    const invalid = () => { timing.current = false; };
    window.addEventListener("blur", invalid);
    document.addEventListener("visibilitychange", invalid);
    return () => { window.clearInterval(interval); window.removeEventListener("blur", invalid); document.removeEventListener("visibilitychange", invalid); };
  }, [task.status, question.feedback]);
  const change = (part: Partial<ExamAttemptInput>) => {
    const next = { ...draft, ...part, submission_id: draft.submission_id || examKey() };
    setDraft(next); saveExamDraft(key, next);
  };
  const disabled = busy || retrying || task.status !== "in_progress" || !question.available || Boolean(question.feedback);
  const submit = async (skipped: boolean) => {
    setBusy(true); setError("");
    const body = pending.current ?? { ...draft, submission_id: draft.submission_id || examKey(), skipped, answer: skipped ? null : draft.answer, elapsed_seconds: seconds, timing_valid: timing.current && !restored };
    pending.current = body;
    saveExamDraft(key, body);
    try {
      const result = await submitExamAttempt(task.id, body);
      removeExamDraft(key); pending.current = null; setRetrying(false); onTask(result.task);
    } catch (e) { setRetrying(true); setError(e instanceof Error ? e.message : "未确认保存，答案草稿已保留"); }
    finally { setBusy(false); }
  };
  const feedback = question.feedback;
  return <div className="space-y-5">
    <div className="flex flex-wrap gap-2"><Badge tone="blue">{question.skill_id === "reading" ? "读表与单位" : question.skill_id === "growth" ? "增长关系" : "基期反求"}</Badge><Badge>{question.hint_level ? "辅助作答" : "独立作答"}</Badge><Badge>原创题</Badge><span className="ml-auto text-xs text-muted">本题 {Math.floor(seconds / 60).toString().padStart(2, "0")}:{(seconds % 60).toString().padStart(2, "0")}</span></div>
    <h2 className="whitespace-pre-wrap text-xl leading-relaxed font-semibold">{question.stem}</h2>
    {!question.available && <Banner>本题已停用或审核版本变化，暂停计分。可显式跳过后重新安排。</Banner>}
    <fieldset className="space-y-3" disabled={disabled}><legend className="sr-only">选择答案</legend>{question.options.map(option => <label key={option.key} className={`flex cursor-pointer items-start gap-3 rounded-lg border p-4 ${((feedback?.user_answer ?? draft.answer) === option.key) ? "border-primary bg-primary-subtle" : "border-line"}`}><input className="mt-1" type="radio" name={`answer-${question.id}`} value={option.key} checked={(feedback?.user_answer ?? draft.answer) === option.key} onChange={() => change({ answer: option.key })} /><span>{option.key}　{option.text}</span></label>)}</fieldset>
    <label className="block text-sm font-medium">写下列式（可选）<Textarea className="mt-2" rows={3} maxLength={2000} disabled={disabled} placeholder="先写出你的关系式…" value={feedback?.reasoning ?? draft.reasoning} onChange={e => change({ reasoning: e.target.value })} /></label>
    {!feedback && <>
      <fieldset disabled={disabled}><legend className="mb-2 text-sm">作答信心（可选）</legend><div className="flex gap-3">{["确定", "不太确定", "猜测"].map(c => <label key={c} className="text-sm"><input type="radio" name={`confidence-${question.id}`} checked={draft.confidence === c} onChange={() => change({ confidence: c })} /> {c}</label>)}</div></fieldset>
      {question.revealed && <Banner>已揭晓：{question.revealed.answer}。{question.revealed.analysis} 本次记为辅助练习。</Banner>}
      {error && <Banner tone="danger">{error}。请重试上次提交或重新读取已保存状态。</Banner>}
      <div className="sticky bottom-0 flex flex-wrap gap-3 border-t border-line bg-surface py-3">
        <Button loading={busy} disabled={!retrying && (!draft.answer || task.status !== "in_progress")} onClick={() => void submit(false)}>{retrying ? "重试上次提交" : "提交答案"}</Button>
        <Button variant="secondary" disabled={busy || retrying || task.status !== "in_progress"} onClick={() => void submit(true)}>暂时跳过</Button>
      </div>
      <p className="text-xs text-muted">{restored ? "草稿已恢复；本次耗时不计入速度统计。" : "未提交内容仅保存在当前浏览器会话；提交后可跨设备恢复。"}</p>
      <Button variant="ghost" size="sm" onClick={() => void navigator.clipboard.writeText(`${question.stem}\n${draft.answer ?? ""}\n${draft.reasoning}`).catch(() => setError("复制失败，请手动选择列式文本"))}>复制本题与草稿</Button>
    </>}
    {feedback && <div className="space-y-4">
      <Banner tone={feedback.correct === true ? "success" : feedback.correct === false ? "danger" : "neutral"}>{feedback.evaluation_status === "disputed" ? "本题暂停计分" : feedback.correct === null ? "已跳过；不判为知识点错误" : feedback.correct ? "答对了" : "这题答错了"} · 作答已保存{feedback.assisted ? " · 辅助作答" : ""}{feedback.repeat ? " · 重复练习，不计新题迁移" : ""}</Banner>
      <p className="font-semibold">参考答案：{feedback.answer}</p><MarkdownView content={feedback.analysis} />
      <p className="text-sm text-secondary">错因：{feedback.error_reason}{feedback.error_reason_source === "user" ? "（你确认的）" : "（尚待确认）"}</p>
      {feedback.correct === false && <label className="block text-sm">看过反馈后，你观察到的原因：<select aria-label="确认错因" disabled={busy} className="mt-2 block w-full rounded-md border border-line-strong bg-surface p-2" value={feedback.error_reason} onChange={e => { const reason = e.target.value; setBusy(true); void reflectExamAttempt(task.id, question.id, reason).then(onTask).catch(err => setError(err instanceof Error ? err.message : "错因未保存")).finally(() => setBusy(false)); }}>{["待确认", "知识缺口", "方法问题", "审题失误", "时间问题", "计算失误"].map(s => <option key={s}>{s}</option>)}</select></label>}
      {error && <Banner tone="danger">{error}</Banner>}
      {feedback.archive_pending && <Banner>成绩已保存，普通错题归档待补。<Button variant="secondary" loading={busy} onClick={() => { setBusy(true); void submitExamAttempt(task.id, { ...draft, submission_id: feedback.submission_id, answer: feedback.user_answer, skipped: false }).then(result => onTask(result.task)).catch(err => setError(err instanceof Error ? err.message : "归档未完成")).finally(() => setBusy(false)); }}>补齐错题归档</Button></Banner>}
      {!last && <Button onClick={onNext}>查看下一题</Button>}
    </div>}
  </div>;
}
