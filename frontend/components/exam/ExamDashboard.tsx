"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Button, { buttonClasses } from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Banner from "@/components/ui/Banner";
import Badge from "@/components/ui/Badge";
import StudyTabs from "@/components/learning/StudyTabs";
import { useRegisterBand } from "@/components/layout/PageBand";
import { getExamCatalog, getExamProgress, getExamToday } from "@/services/examService";
import type { ExamCatalog, ExamProgress, ExamToday } from "@/types/exam";
import ExamEnrollment from "./ExamEnrollment";
import ExamSkillMap from "./ExamSkillMap";
import ExamWeekPanel from "./ExamWeekPanel";

const STATUS: Record<string, string> = { pending: "待开始", in_progress: "进行中", paused: "已暂停", completed: "已完成", cancelled: "已重新分配" };
export default function ExamDashboard() {
  const [data, setData] = useState<{ catalog: ExamCatalog; today: ExamToday; progress: ExamProgress } | null>(null);
  const [tab, setTab] = useState("今日训练");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [adjustReason, setAdjustReason] = useState<"time" | "recover" | "next_week">("next_week");
  const load = useCallback(async () => {
    try {
      const [catalog, today, progress] = await Promise.all([getExamCatalog(), getExamToday(), getExamProgress()]);
      setData({ catalog, today, progress }); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "专项加载失败"); } finally { setLoading(false); }
  }, []);
  useEffect(() => {
    let cancelled = false;
    Promise.all([getExamCatalog(), getExamToday(), getExamProgress()])
      .then(([catalog, today, progress]) => { if (!cancelled) { setData({ catalog, today, progress }); setError(""); } })
      .catch(e => { if (!cancelled) setError(e instanceof Error ? e.message : "专项加载失败"); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);
  useRegisterBand({ title: data?.today.plan ? `今天，练习${data.today.plan.week_snapshot.focus.title}` : "从一个专项开始", subtitle: "河南省考 · 资料分析专项（试用）" });
  const adjust = (reason: typeof adjustReason) => { setAdjustReason(reason); setTab("本周安排"); };
  if (loading) return <Banner>正在读取专项安排…</Banner>;
  if (!data) return <Banner tone="danger">{error}<Button variant="secondary" onClick={() => void load()}>重试</Button></Banner>;
  const { catalog, today, progress } = data;
  if (!today.plan) return <ExamEnrollment catalog={catalog} progress={progress} onConfirmed={load} />;
  const plan = today.plan;
  const first = today.tasks.find(t => t.status !== "completed" && t.status !== "cancelled");
  return <div className="space-y-6">
    <nav aria-label="专项参考资料" className="flex flex-wrap gap-x-4 gap-y-2 text-sm"><Link className="text-primary underline" href="/exam/guide">报考流程与选岗方法</Link><Link className="text-primary underline" href="/exam/resources">花生十三资料导航</Link></nav>
    <StudyTabs label="专项页面" value={tab} onChange={setTab} items={["今日训练", "本周安排", "能力地图", "学习记录"].map(value => ({ value, label: value, panelId: `exam-${value}` }))} />
    {error && <Banner tone="danger">{error}<Button variant="secondary" onClick={() => void load()}>重新读取</Button></Banner>}
    {today.suggest_retest && <Banner>距离上次学习已至少7天，可以先做3题起点检查，再确认轻量恢复安排。<Button variant="secondary" onClick={() => adjust("recover")}>查看恢复选项</Button></Banner>}
    {tab === "今日训练" && <div id="exam-今日训练" role="tabpanel" aria-label="今日训练" className="grid gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(280px,1fr)]">
      <div className="space-y-5"><Card className="border-primary/20 bg-primary-subtle/30">
        <div className="flex items-start justify-between gap-4"><div className="min-w-0"><Badge tone="blue">今天目标</Badge><h2 className="mt-3 font-kai text-[28px] leading-snug sm:text-[34px]">{plan.week_snapshot.focus.outcome}</h2></div><div className="shrink-0 text-right"><span className="font-kai text-[38px] leading-none tabular-nums">{today.budget}</span><p className="mt-1 text-xs text-muted">分钟预算</p></div></div>
        <p className="mt-3 text-sm text-secondary">{first?.reason ?? "今天已没有待完成任务，保留休息余量。"}</p>
        <p className="my-5 text-sm text-secondary">{today.as_of} · {today.tasks.length} 项任务 · {plan.week_snapshot.focus.title}</p>
        {today.expired ? <Button onClick={() => adjust("next_week")}>预览下周安排</Button> : first ? <Link href={`/exam/tasks/${first.id}`} className={buttonClasses({ className: "min-h-11" })}>{first.status === "pending" ? "开始今日训练" : "继续当前任务"}</Link> : <Banner>今天任务完成；能力是否稳定，还需要隔天新题验证。</Banner>}
        <div className="mt-3 flex flex-wrap gap-2"><Button variant="secondary" onClick={() => adjust("time")}>今天时间变少了</Button>{(today.overdue_count ?? 0) > 0 && <Button variant="ghost" onClick={() => adjust("recover")}>漏学后恢复安排</Button>}</div>
      </Card>
      <Card title="按这个顺序完成"><ol className="space-y-4">{today.tasks.map((t, i) => <li key={t.id} className="flex gap-3 border-b border-line pb-4 last:border-b-0 last:pb-0"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary-subtle text-primary">{t.status === "completed" ? "✓" : i + 1}</span><div className="min-w-0 flex-1"><div className="flex flex-wrap items-baseline justify-between gap-2"><Link className="font-semibold hover:text-primary" href={`/exam/tasks/${t.id}`}>{t.title}</Link><span className="text-xs text-secondary">{STATUS[t.status]} · {t.estimated_minutes} 分钟</span></div><p className="mt-1 text-xs leading-relaxed text-muted">{t.reason}</p>{t.original_due_date && <p className="mt-1 text-xs text-muted">原到期日 {t.original_due_date}</p>}</div></li>)}</ol>{today.tasks.length === 0 && <p className="text-sm text-secondary">今天没有安排。可休息，或显式预览恢复计划。</p>}</Card>
      {plan.week_snapshot.shortage && <Banner>本周核验题有限，已减少任务；重复练习另计，不自动生成补题。</Banner>}
      <Banner>任务完成与能力验证分别记录。专项预算不包含其他课程。</Banner></div>
      <div className="space-y-5"><ExamSkillMap catalog={catalog} progress={progress} compact actions={<Button variant="ghost" onClick={() => setTab("能力地图")}>查看全部</Button>} /><Card title="已保存的计划"><p className="text-sm">{plan.week_start} — {plan.week_end}</p><p className="mt-1 text-xs text-muted">版本 {plan.revision} · {plan.target_snapshot.year ? `${plan.target_snapshot.year} 年河南省考` : "考试年份未确认"} · {plan.target_snapshot.position}</p><Button variant="ghost" onClick={() => setTab("本周安排")}>查看本周安排</Button></Card></div>
    </div>}
    {tab === "本周安排" && <section id="exam-本周安排" role="tabpanel" aria-label="本周安排"><ExamWeekPanel key={`${plan.id}:${plan.revision}:${adjustReason}`} plan={plan} progress={progress} initialReason={adjustReason} onChanged={load} /></section>}
    {tab === "能力地图" && <section id="exam-能力地图" role="tabpanel" aria-label="能力地图" className="space-y-5"><ExamSkillMap catalog={catalog} progress={progress} /><Banner>{progress.notice}</Banner></section>}
    {tab === "学习记录" && <section id="exam-学习记录" role="tabpanel" aria-label="学习记录"><Card title="最近30次作答"><ul className="space-y-3">{progress.recent_attempts.map(a => <li key={a.id} className="border-b border-line pb-3 text-sm"><Link className="font-semibold text-primary" href={`/exam/tasks/${a.task_id}`}>{catalog.skills.find(s => s.id === a.skill_id)?.title ?? a.skill_id}</Link><p className="mt-1">{a.submitted_at.slice(0, 16).replace("T", " ")} · {a.evaluation_status === "disputed" ? "暂停计分" : a.correct === null ? "已跳过" : a.correct ? "答对" : "答错"} · {a.hint_level ? "辅助作答" : a.repeat ? "重复作答" : "独立首答"} · 错因：{a.error_reason}</p></li>)}</ul>{progress.recent_attempts.length === 0 && <p className="text-secondary">还没有提交的作答记录。</p>}</Card></section>}
  </div>;
}
