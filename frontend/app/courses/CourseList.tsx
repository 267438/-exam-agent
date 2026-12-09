"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import CourseProgress from "@/components/learning/CourseProgress";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button, { buttonClasses } from "@/components/ui/Button";
import ConfirmModal from "@/components/ui/ConfirmModal";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import { deleteCourse, listCourses } from "@/services/customCourseService";
import type { CourseStatus, CustomCourseSummary } from "@/types/customCourse";

const STATES: { value: CourseStatus | "all"; label: string }[] = [
  { value: "all", label: "全部" }, { value: "active", label: "在学" },
  { value: "draft", label: "待确认" }, { value: "generating", label: "生成中" },
  { value: "completed", label: "已学完" }, { value: "failed", label: "生成失败" },
];
const TONES = { generating: "blue", failed: "red", draft: "amber", active: "blue", completed: "green" } as const;
const NEXT = { active: "继续学习", draft: "查看大纲", generating: "查看进度", failed: "进入课程重试", completed: "回看讲义" };
function courseState(course: CustomCourseSummary): CourseStatus {
  return course.status === "active" && course.total_days > 0 && course.passed_days >= course.total_days ? "completed" : course.status;
}

export default function CourseList() {
  const [items, setItems] = useState<CustomCourseSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<CourseStatus | "all">("all");
  const [pendingDelete, setPendingDelete] = useState<CustomCourseSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const cancelDelete = useCallback(() => { if (!deleting) setPendingDelete(null); }, [deleting]);
  const load = useCallback(async () => {
    try { setItems((await listCourses()).items); setError(null); }
    catch (err) { setError(err instanceof Error ? err.message : "加载失败"); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => {
    let cancelled = false;
    listCourses().then(res => { if (!cancelled) setItems(res.items); })
      .catch(err => { if (!cancelled) setError(err instanceof Error ? err.message : "加载失败"); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);
  const hasGenerating = items.some(course => course.status === "generating");
  useEffect(() => {
    if (!hasGenerating) return;
    let cancelled = false;
    const timer = setInterval(() => { void listCourses().then(res => { if (!cancelled) setItems(res.items); }).catch(() => {}); }, 2500);
    return () => { cancelled = true; clearInterval(timer); };
  }, [hasGenerating]);
  const handleDelete = async () => {
    if (!pendingDelete || deleting) return;
    setDeleting(true); setError(null);
    try { await deleteCourse(pendingDelete.id); setPendingDelete(null); await load(); }
    catch (err) { setError(err instanceof Error ? err.message : "删除失败"); }
    finally { setDeleting(false); }
  };
  const visible = items.filter(course => filter === "all" || courseState(course) === filter);
  return <div className="space-y-6">
    <PageHeader title="自建课" description="一个主题，一门按天推进的课。" actions={<><Button variant="ghost" size="sm" onClick={load} loading={loading}>刷新</Button><Link href="/courses/new" className={buttonClasses()}>＋ 新建课程</Link></>} />
    {error && <Banner tone="danger" onDismiss={() => setError(null)}>{error}</Banner>}
    {items.length > 0 && <div className="flex flex-wrap gap-2" aria-label="课程状态筛选">{STATES.map(state => {
      const count = state.value === "all" ? items.length : items.filter(course => courseState(course) === state.value).length;
      return <button key={state.value} type="button" aria-pressed={filter === state.value} onClick={() => setFilter(state.value)} className={`rounded-md border px-3 py-2 text-sm transition-colors ${filter === state.value ? "border-line bg-surface font-medium text-ink" : "border-transparent text-secondary hover:bg-hover"}`}>{state.label}<span className="ml-1.5 text-xs tabular-nums">{count}</span></button>;
    })}</div>}
    {loading && items.length === 0 && <div className="flex h-40 items-center justify-center gap-2 text-sm text-muted"><Spinner size="md" />加载课程…</div>}
    {!loading && !error && items.length === 0 && <div className="rounded-xl border border-line bg-surface px-6 py-14 text-center"><h2 className="font-kai text-2xl">从一个想学的主题开始</h2><p className="mt-3 text-sm text-secondary">先看大纲，再确认学习路线。</p><Link href="/courses/new" className={buttonClasses({ className: "mt-6" })}>创建第一门课程</Link></div>}
    {!loading && items.length > 0 && visible.length === 0 && <p className="py-12 text-center text-sm text-muted">这个分类还没有课程。可以切换到「全部」。</p>}
    <div className="grid gap-5 sm:grid-cols-2">{visible.map(course => {
      const state = courseState(course), title = course.title || course.topic;
      return <article key={course.id} className="group flex min-w-0 flex-col gap-5 rounded-xl border border-line bg-surface p-5 transition-[border-color,background-color,transform] hover:-translate-y-0.5 hover:border-primary hover:bg-hover sm:p-6">
        <div className="flex items-start gap-3"><span className={`font-kai grid h-12 w-10 shrink-0 place-items-center rounded-md text-xl ${state === "active" ? "bg-primary-subtle text-primary" : "bg-subtle text-secondary"}`} aria-hidden="true">{state === "draft" ? "稿" : state === "completed" ? "成" : state === "generating" ? "备" : "学"}</span><div className="min-w-0 flex-1"><Link href={`/courses/${course.id}`} className="block text-base font-semibold text-ink transition-colors hover:text-primary group-hover:text-primary">{title}</Link><p className="mt-2 line-clamp-2 text-xs leading-relaxed text-secondary">主题：{course.topic}</p></div><details className="course-menu"><summary aria-label={`管理课程「${title}」`}>···</summary><div><Button variant="danger-ghost" size="sm" className="w-full" onClick={event => { event.currentTarget.closest("details")?.removeAttribute("open"); setPendingDelete(course); }}>删除课程</Button></div></details></div>
        <div className="min-h-16"><div className="flex flex-wrap items-center justify-between gap-2 text-sm"><span className="text-secondary">{course.total_days > 0 ? `${state === "completed" ? "已通过" : "当前 Day"} ${state === "completed" ? course.passed_days : course.current_day} / ${course.total_days}` : "正在准备学习路线"}</span><Badge tone={TONES[state]}>{STATES.find(s => s.value === state)?.label}</Badge></div>{course.total_days > 0 && <><CourseProgress passed={course.passed_days} total={course.total_days} /><p className="text-xs text-muted">已通过 {course.passed_days} 天</p></>}{state === "generating" && <p className="mt-3 text-xs text-muted">通常 1–2 分钟，可以先学其他课。</p>}{state === "failed" && <p className="mt-3 text-xs text-muted">进入课程后查看原因并重试。</p>}</div>
        <div className="mt-auto flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4"><span className="text-xs text-secondary">{state === "draft" ? "确认后预生成第一讲" : state === "completed" ? "到期回忆仍会提醒" : state === "active" ? "答对 2 题进入下一天" : "返回后可查看进度"}</span><Link href={`/courses/${course.id}`} className="text-sm font-medium text-primary hover:underline">{NEXT[state]} <span aria-hidden="true" className="inline-block transition-transform group-hover:translate-x-0.5">→</span></Link></div>
      </article>;
    })}</div>
    <ConfirmModal open={pendingDelete != null} title={`删除「${pendingDelete?.title || pendingDelete?.topic || "课程"}」？`} confirmText="删除课程" cancelText="保留课程" confirmVariant="danger" loading={deleting} onConfirm={() => void handleDelete()} onCancel={cancelDelete}><p>会同时删除这门课的讲义、题目和学习记录。此操作无法撤销。</p>{error && <p className="mt-2 text-danger">{error}</p>}</ConfirmModal>
  </div>;
}
