"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Button, { buttonClasses } from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Banner from "@/components/ui/Banner";
import Textarea from "@/components/ui/Textarea";
import MarkdownView from "@/components/ai-learning/MarkdownView";
import { examTaskAction, getExamTask, startExamTask } from "@/services/examService";
import type { ExamTask } from "@/types/exam";
import ExamCoachPanel from "./ExamCoachPanel";
import ExamQuestionForm from "./ExamQuestionForm";
import ExamResourceLinks from "./ExamResourceLinks";

export default function ExamTaskBoard({ taskId, userId }: { taskId: number; userId: string }) {
  const [task, setTask] = useState<ExamTask | null>(null);
  const [index, setIndex] = useState(0);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const data = await getExamTask(taskId);
      setTask(data); setText(data.recall_text || data.note);
      setIndex(Math.max(0, data.questions.findIndex(q => !q.feedback))); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "任务读取失败"); }
  }, [taskId]);
  useEffect(() => {
    let cancelled = false;
    getExamTask(taskId).then(data => {
      if (cancelled) return;
      setTask(data); setText(data.recall_text || data.note);
      setIndex(Math.max(0, data.questions.findIndex(q => !q.feedback))); setError("");
    }).catch(e => { if (!cancelled) setError(e instanceof Error ? e.message : "任务读取失败"); });
    return () => { cancelled = true; };
  }, [taskId]);
  const run = async (work: () => Promise<ExamTask>) => {
    setBusy(true); setError("");
    try { setTask(await work()); } catch (e) { setError(e instanceof Error ? e.message : "操作失败"); } finally { setBusy(false); }
  };
  if (!task) return <Banner tone={error ? "danger" : "neutral"}>{error || "正在读取任务…"}{error && <Button variant="secondary" onClick={() => void load()}>重试</Button>}</Banner>;
  const question = task.questions[index];
  const active = task.status === "in_progress";
  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3"><Link className="text-sm text-primary" href="/exam">← 返回今日训练</Link><Button variant="ghost" size="sm" onClick={() => void load()}>重新读取已保存状态</Button></div>
    <h1 className="font-kai text-3xl">{task.title}</h1><p className="text-sm text-secondary">预计 {task.estimated_minutes} 分钟 · {task.reason}</p>
    {error && <Banner tone="danger">{error}</Banner>}
    {(!task.plan_active || task.status === "cancelled") && <Banner>任务已重新分配。<Link className="ml-2 underline" href="/exam">查看当前安排</Link></Banner>}
    {task.status === "pending" && task.plan_active && <Card title="准备好再开始"><p className="mb-4 text-sm text-secondary">读取页面不会记录已学；开始后固定本次内容。</p><Button loading={busy} onClick={() => void run(() => startExamTask(task.id))}>开始这项任务</Button></Card>}
    {task.status === "paused" && <Banner>当前任务已暂停，已提交答案已保存。<Button variant="secondary" loading={busy} onClick={() => void run(() => examTaskAction(task.id, "resume"))}>恢复任务</Button></Banner>}
    {active && <div className="flex justify-end"><Button variant="ghost" loading={busy} onClick={() => void run(() => examTaskAction(task.id, "pause"))}>暂停任务</Button></div>}
    {task.recall_required && active && <Card title="先不看解析，用自己的话回忆"><p className="mb-3">这项方法的比较起点是什么？你会怎样定位或列式？</p><Textarea aria-label="回忆方法" rows={6} maxLength={2000} value={text} onChange={e => setText(e.target.value)} placeholder="写下你的方法，或选择暂时想不起来…" /><div className="mt-4 flex flex-wrap gap-3"><Button loading={busy} disabled={!text.trim()} onClick={() => void run(() => examTaskAction(task.id, "recall", text))}>保存回忆，进入新题</Button><Button variant="secondary" disabled={busy} onClick={() => void run(() => examTaskAction(task.id, "recall", "暂时想不起来"))}>暂时想不起来</Button></div></Card>}
    {task.shortage && <Banner>本次没有新的核验题，只记录原理回忆，迁移未测；不会自动生成题目。</Banner>}
    {task.lesson && (active || task.status === "completed") && <Card><MarkdownView content={task.lesson} /></Card>}
    {task.kind === "lesson" && task.lesson && (active || task.status === "completed") && <ExamResourceLinks skillId={task.skill_id} />}
    {question && (active || task.status === "completed") && <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
      <Card><nav aria-label="题号" className="mb-5 flex flex-wrap gap-2">{task.questions.map((q, i) => <Button key={q.id} size="sm" variant={i === index ? "primary" : "secondary"} onClick={() => setIndex(i)}>{i + 1}{q.feedback ? " ✓" : ""}</Button>)}</nav><p className="mb-4 text-xs text-muted">第 {index + 1} / {task.questions.length} 题</p><ExamQuestionForm key={question.id} task={task} question={question} userId={userId} onTask={setTask} last={index === task.questions.length - 1} onNext={() => setIndex(i => i + 1)} /></Card>
      <ExamCoachPanel key={question.id} task={task} question={question} onTask={setTask} />
    </div>}
    {active && !task.recall_required && task.questions.length === 0 && <Card title={task.kind === "summary" ? "记下今天最费力的一步" : "完成当前阅读"}><Textarea aria-label="学习总结" rows={3} maxLength={2000} value={text} onChange={e => setText(e.target.value)} placeholder="可写一句总结或错因；这不代表能力已掌握。" /><Button className="mt-4" loading={busy} onClick={() => void run(() => examTaskAction(task.id, "complete", text))}>确认完成当前任务</Button></Card>}
    {task.status === "completed" && <Card title="当前任务已完成"><p className="text-sm text-secondary">作答记录已保存。独立表现与隔天验证分别记录；阅读完成不增加答对证据。</p>{task.note && <p className="mt-2 text-sm">你的总结：{task.note}</p>}<Link className={buttonClasses({ className: "mt-4" })} href="/exam">{task.kind === "diagnostic" ? "查看起点并预览一周" : "返回今日训练，继续下一项"}</Link></Card>}
  </div>;
}
