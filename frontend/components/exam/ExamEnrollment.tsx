"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Button from "@/components/ui/Button";
import Banner from "@/components/ui/Banner";
import Card from "@/components/ui/Card";
import Input from "@/components/ui/Input";
import { confirmExamPlan, examKey, previewExamPlan, startExamDiagnostic } from "@/services/examService";
import type { ExamCatalog, ExamPreview, ExamProgress, ExamTarget } from "@/types/exam";
import ExamSkillMap from "./ExamSkillMap";

const SELECT = "w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-sm";
export default function ExamEnrollment({ catalog, progress, onConfirmed }: { catalog: ExamCatalog; progress: ExamProgress; onConfirmed: () => Promise<void> }) {
  const router = useRouter();
  const [target, setTarget] = useState<ExamTarget>({ exam: "河南省考", year: null, position: "未知", daily_minutes: 60, weekly_minutes: null, experience: "刚开始" });
  const [preview, setPreview] = useState<ExamPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const confirmation = useRef("");
  const diagnostic = useRef("");
  const update = (change: Partial<ExamTarget>) => { setTarget({ ...target, ...change }); setPreview(null); };
  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : "操作失败"); } finally { setBusy(false); }
  };
  const available = catalog.skills.some(s => s.available);
  return <div className="space-y-6">
    <p className="text-sm text-secondary">确认目标 → 短诊断 → 预览一周 → 确认开始。<Link className="ml-2 text-primary underline" href="/exam/guide">先看小白须知</Link><Link className="ml-4 text-primary underline" href="/exam/resources">花生十三资料导航</Link></p>
    {!available && <Banner>三节微课与原创题仍待人工核验。发布后可以开始诊断和训练；本页不会自动生成题目。</Banner>}
    {error && <Banner tone="danger">{error}</Banner>}
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(280px,1fr)]">
      <Card title={preview ? "确认这一周的安排" : "从一个专项开始"}>
        {!preview ? <div className="space-y-6">
          <fieldset className="space-y-3"><legend className="font-semibold">1. 考试目标</legend>
            <p className="text-sm">河南省考 · 资料分析专项（试用）</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="space-y-1 text-sm"><span>目标年度（可未知）</span><Input type="number" min={2026} max={2100} placeholder="暂未确定" value={target.year ?? ""} onChange={e => update({ year: e.target.value ? Number(e.target.value) : null })} /></label>
              <label className="space-y-1 text-sm"><span>职位层级（可稍后补充）</span><select className={SELECT} value={target.position} onChange={e => update({ position: e.target.value as ExamTarget["position"] })}><option>未知</option><option>市级以上</option><option>县级以下</option></select></label>
            </div>
            <p className="text-xs text-muted">考试日期尚未核验，先按周安排。</p>
          </fieldset>
          <fieldset><legend className="mb-3 font-semibold">2. 每天留给专项的时间</legend><div className="flex flex-wrap gap-2">{[20, 40, 60, 90].map(m => <Button key={m} variant={m === target.daily_minutes ? "primary" : "secondary"} onClick={() => update({ daily_minutes: m, weekly_minutes: null })}>{m} 分钟</Button>)}</div>
            <details className="mt-3 text-sm"><summary className="cursor-pointer text-secondary">逐日设置（可安排休息日）</summary><div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">{Array.from({ length: 7 }, (_, i) => <label key={i}>第 {i + 1} 天<Input aria-label={`第${i + 1}天分钟数`} type="number" min={0} max={120} step={5} value={target.weekly_minutes?.[i] ?? target.daily_minutes} onChange={e => { const values = [...(target.weekly_minutes ?? Array(7).fill(target.daily_minutes))]; values[i] = Number(e.target.value); update({ weekly_minutes: values }); }} /></label>)}</div><p className="mt-2 text-xs text-muted">0 表示休息，其他值为 20–120 分钟。只约束考公专项，请另核对其他课的负担。</p></details>
          </fieldset>
          <fieldset><legend className="mb-3 font-semibold">3. 学过资料分析吗？</legend><div className="flex gap-2">{(["刚开始", "学过一些"] as const).map(s => <Button key={s} variant={s === target.experience ? "primary" : "secondary"} onClick={() => update({ experience: s })}>{s}</Button>)}</div></fieldset>
          {progress.diagnostic_task && <Banner>诊断{progress.diagnostic_task.status === "completed" ? "已完成；结果已用于起点参考" : "未完成，可继续或先预览安排"}。<Link className="ml-2 underline" href={`/exam/tasks/${progress.diagnostic_task.id}`}>查看诊断</Link></Banner>}
          <div className="flex flex-wrap gap-3">
            <Button loading={busy} disabled={!available} onClick={() => void run(async () => { if (progress.diagnostic_task) { router.push(`/exam/tasks/${progress.diagnostic_task.id}`); return; } diagnostic.current ||= examKey(); const task = await startExamDiagnostic(diagnostic.current); router.push(`/exam/tasks/${task.id}`); })}>{progress.diagnostic_task ? "继续 / 查看诊断" : "开始短诊断"}</Button>
            <Button variant="secondary" disabled={busy || !available} onClick={() => void run(async () => { const data = await previewExamPlan(target); confirmation.current = examKey(); setPreview(data); })}>{progress.diagnostic_task ? "预览本周安排" : "跳过诊断，预览入门安排"}</Button>
          </div>
          <p className="text-xs text-muted">诊断约 15 分钟，可暂停续做；未测能力不会标为薄弱。确认计划后才加入首页待办。</p>
        </div> : <div className="space-y-4">
          <p className="text-sm">{preview.week_start} 至 {preview.week_end} · 每周只引入一个核心方法</p>
          <h3 className="text-xl font-semibold">本周重点：{preview.focus.title}</h3>
          <p className="text-sm text-secondary">{preview.focus.sample_insufficient ? "样本不足，先按先修顺序收集证据。" : "依据近期独立作答与延迟检验安排。"}</p>
          {preview.shortage && <Banner>{preview.notice}</Banner>}
          <ol className="space-y-3">{preview.weekly_minutes.map((minutes, i) => {
            const start = new Date(`${preview.week_start}T00:00:00+08:00`);
            const date = new Date(start.getTime() + i * 86_400_000).toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
            return <li key={i} className="border-b border-line pb-3"><p className="font-medium">第 {i + 1} 天 · 预算 {minutes} 分钟</p><p className="mt-1 text-sm text-secondary">{minutes === 0 ? "休息日" : date ? preview.tasks.filter(t => t.scheduled_date === date).map(t => `${t.title} ${t.estimated_minutes}分钟${t.repeat ? "（重复）" : ""}`).join(" · ") : "新题不足，可休息或回忆"}</p></li>;
          })}</ol>
          <div className="flex gap-3"><Button loading={busy} onClick={() => void run(async () => { confirmation.current ||= examKey(); await confirmExamPlan(preview.target, preview.basis, confirmation.current); await onConfirmed(); })}>确认开始学习</Button><Button variant="secondary" disabled={busy} onClick={() => setPreview(null)}>返回修改</Button></div>
        </div>}
      </Card>
      <ExamSkillMap catalog={catalog} progress={progress} />
    </div>
  </div>;
}
