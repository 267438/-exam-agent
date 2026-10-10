"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Card from "@/components/ui/Card";
import Button from "@/components/ui/Button";
import Banner from "@/components/ui/Banner";
import { adjustExamPlan, examKey, startExamDiagnostic } from "@/services/examService";
import type { ExamAdjustment, ExamPlan, ExamProgress } from "@/types/exam";

export default function ExamWeekPanel({ plan, progress, onChanged, initialReason = "next_week" }: { plan: ExamPlan; progress: ExamProgress; onChanged: () => Promise<void>; initialReason?: "time" | "recover" | "next_week" }) {
  const router = useRouter();
  const [reason, setReason] = useState(initialReason);
  const [minutes, setMinutes] = useState(plan.target_snapshot.daily_minutes);
  const [preview, setPreview] = useState<ExamAdjustment | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const key = useRef("");
  const checkKey = useRef("");
  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : "调整失败"); } finally { setBusy(false); }
  };
  const focus = progress.skills.find(s => s.id === plan.week_snapshot.focus.id);
  const required = progress.tasks.filter(t => t.status !== "cancelled");
  return <div className="space-y-6">
    <div className="grid gap-3 sm:grid-cols-3">
      <Card title="任务完成"><p className="text-2xl font-semibold">{required.filter(t => t.status === "completed").length} / {required.length}</p><p className="mt-1 text-xs text-muted">取消 {progress.tasks.length - required.length} 项另计；完成不等于掌握</p></Card>
      <Card title="当前技能独立首答"><p className="text-2xl font-semibold">{focus?.independent_correct ?? 0} / {focus?.independent_total ?? 0}</p><p className="mt-1 text-xs text-muted">提示与重复题另计</p></Card>
      <Card title="隔天新题"><p className="text-2xl font-semibold">{focus?.delayed_correct ?? 0} / {focus?.delayed_total ?? 0}</p><p className="mt-1 text-xs text-muted">至少间隔24小时，近迁移</p></Card>
    </div>
    <Card title="本周只解决一个核心方法">
      <h3 className="font-semibold">{plan.week_snapshot.focus.title}</h3>
      <p className="mt-2 text-sm text-secondary">{plan.week_start} 至 {plan.week_end} · 计划版本 {plan.revision}</p>
      <ul className="mt-4 space-y-2">{progress.tasks.map(t => <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-2 text-sm"><span>{t.scheduled_date} · {t.title} · {t.estimated_minutes} 分钟</span>{t.status === "cancelled" ? <span className="text-muted">已减量 / 重新分配</span> : <Link className="text-primary underline" href={`/exam/tasks/${t.id}`}>{t.status === "completed" ? "查看记录" : "查看任务"}</Link>}</li>)}</ul>
    </Card>
    <Card title="预览调整，再确认生效">
      <p className="text-sm text-secondary">{focus?.needs_foundation ? `两组独立首答均低于60%，当前 ${focus.independent_correct}/${focus.independent_total}；建议把10分钟新学转为基础练习。` : "样本不足或表现尚稳定，保持先修顺序；新核验题不足时减少任务。"}</p>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        <label className="text-sm">调整范围<select className="mt-1 block rounded-md border border-line-strong bg-surface px-3 py-2" value={reason} onChange={e => { setReason(e.target.value as typeof reason); setPreview(null); }}><option value="time">今天时间变少了</option><option value="recover">漏学后轻量恢复</option><option value="next_week">确认下周安排</option></select></label>
        <label className="text-sm">专项时间<select className="mt-1 block rounded-md border border-line-strong bg-surface px-3 py-2" value={minutes} onChange={e => { setMinutes(Number(e.target.value)); setPreview(null); }}>{[20, 40, 60, 90, 120].map(m => <option key={m} value={m}>{m} 分钟</option>)}</select></label>
        <Button variant="secondary" loading={busy} onClick={() => void run(async () => { const result = await adjustExamPlan(plan.id, { mode: "preview", reason, daily_minutes: minutes, expected_revision: plan.revision }); if ("basis" in result) { key.current = examKey(); setPreview(result); } })}>预览变化</Button>
      </div>
      {error && <Banner tone="danger" className="mt-4">{error}</Banner>}
      {reason === "recover" && <div className="mt-4 space-y-2"><p className="text-sm text-secondary">中断较久时，可先用3题检查起点；占用5分钟并替代当天未开始的回忆，不额外叠加预算。</p><Button variant="secondary" disabled={busy} onClick={() => void run(async () => { checkKey.current ||= examKey(); const task = await startExamDiagnostic(checkKey.current, 3); router.push(`/exam/tasks/${task.id}`); })}>可选：做3题起点检查</Button></div>}
      {preview && <div className="mt-5 space-y-4 rounded-lg border border-line bg-subtle p-4">
        <p className="font-medium">{preview.notice}</p>
        <p className="text-sm">原预算：{Array.isArray(preview.before) ? preview.before.join(" / ") : preview.before} → 新预算：{Array.isArray(preview.after) ? preview.after.join(" / ") : preview.after} 分钟</p>
        {preview.kept && <p className="text-sm">保留：{[...preview.kept.map(t => `${t.title} ${t.estimated_minutes}分钟`), ...(preview.replacement_tasks ?? []).map(t => `${t.title} ${t.estimated_minutes}分钟`)].join("、") || "无未完成任务"}</p>}
        {preview.postponed && <p className="text-sm text-secondary">减量 / 替换：{preview.postponed.map(t => t.title).join("、") || "无"}</p>}
        {preview.week && <p className="text-sm">{preview.week.week_start} 至 {preview.week.week_end} · 重点：{preview.week.focus.title} · {preview.week.tasks.length} 项任务</p>}
        <div className="flex gap-3"><Button loading={busy} onClick={() => void run(async () => { key.current ||= examKey(); await adjustExamPlan(plan.id, { mode: "confirm", reason, daily_minutes: minutes, expected_revision: plan.revision, basis: preview.basis, idempotency_key: key.current }); setPreview(null); await onChanged(); })}>确认这次调整</Button><Button variant="ghost" disabled={busy} onClick={() => setPreview(null)}>保留原安排</Button></div>
      </div>}
      {plan.change_history.length > 0 && <details className="mt-5 text-sm"><summary className="cursor-pointer">查看计划调整记录</summary><ul className="mt-2 space-y-2">{plan.change_history.map((h, i) => <li key={i}>{h.at.slice(0, 16).replace("T", " ")} · {h.reason === "time" ? "当天减量" : h.reason === "recover" ? "轻量恢复" : "下周确认"}</li>)}</ul></details>}
    </Card>
  </div>;
}
