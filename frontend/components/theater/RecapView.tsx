"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { ApiError } from "@/services/http";
import { abandonTheaterRun, getTheaterRecap, replayTheaterRun } from "@/services/theaterService";
import type { TheaterRecap } from "@/types/theater";

export default function RecapView({ runId }: { runId: string }) {
  const router = useRouter();
  const [recap, setRecap] = useState<TheaterRecap | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState("");
  const [activeRunId, setActiveRunId] = useState("");
  const [sending, setSending] = useState(false);

  function load() {
    setError("");
    setMissing(false);
    getTheaterRecap(runId).then(setRecap).catch((reason: unknown) => {
      if (reason instanceof ApiError && reason.code === "not_completed") {
        setMissing(true);
        return;
      }
      setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
    });
  }

  useEffect(() => {
    let cancelled = false;
    getTheaterRecap(runId)
      .then((value) => {
        if (!cancelled) setRecap(value);
      })
      .catch((reason: unknown) => {
        if (cancelled) return;
        if (reason instanceof ApiError && reason.code === "not_completed") setMissing(true);
        else setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
      });
    return () => {
      cancelled = true;
    };
  }, [runId]);

  async function replay() {
    setSending(true);
    setError("");
    setActiveRunId("");
    try {
      const next = await replayTheaterRun(runId);
      router.push(`/theater/runs/${next.id}`);
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.code === "active_exists") {
        setActiveRunId(reason.extra.active_run_id || "");
        setError(reason.message);
      } else {
        setError(reason instanceof ApiError ? reason.message : "未保存。网络恢复后可以再试。");
      }
      setSending(false);
    }
  }

  async function abandonActive() {
    if (!activeRunId) return;
    setSending(true);
    try {
      await abandonTheaterRun(activeRunId);
      setActiveRunId("");
      await replay();
    } catch (reason: unknown) {
      setError(reason instanceof ApiError ? reason.message : "没有放弃成功");
      setSending(false);
    }
  }

  if (missing) {
    return (
      <section className="rounded-xl border border-line bg-surface px-6 py-8">
        <h1 className="font-kai text-3xl">调查还没有结束。</h1>
        <p className="mt-3 text-sm text-secondary">完成最后一幕后，选择和交接会汇成案件复盘。</p>
        <Link href={`/theater/runs/${runId}`} className="mt-5 inline-flex rounded-md bg-primary px-4 py-2 text-sm font-medium text-white">继续调查</Link>
      </section>
    );
  }
  if (!recap) {
    return error ? <p role="alert" className="text-sm text-danger-strong">{error} <button type="button" className="underline" onClick={load}>重试</button></p> : <p className="text-sm text-muted">正在整理复盘…</p>;
  }

  return (
    <div className="min-w-0">
      <div className="mb-4 flex items-center justify-between gap-3">
        <p className="text-xs tracking-widest text-muted">案件复盘</p>
        <Link href="/theater" className="text-sm text-primary">返回剧场</Link>
      </div>
      <section className="rounded-[14px] border border-line bg-surface p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-sm text-muted">{recap.title}</p>
            <h1 className="mt-2 font-kai text-3xl leading-tight">{recap.headline}</h1>
            <p className="mt-3 text-sm text-secondary">{recap.summary}。{recap.next_step}</p>
          </div>
          <p className="rounded-full border border-primary-border px-3 py-2 text-center text-xs text-primary" aria-hidden="true">本次<br />已归档</p>
        </div>
        {recap.replay && <p className="mt-4 text-sm text-secondary">{recap.replay_note}</p>}
      </section>

      <section className="mt-4 rounded-[14px] border border-line bg-surface p-6">
        <h2 className="text-lg font-semibold">沿着你的判断，回看现场</h2>
        <ol className="mt-4 space-y-4">
          {recap.trail.map((item, index) => (
            <li key={item.scene_id} className="grid grid-cols-[auto_minmax(0,1fr)] gap-3 border-t border-line pt-4 first:border-t-0 first:pt-0">
              <span className="font-mono text-sm text-primary">{String(index + 1).padStart(2, "0")}</span>
              <div className="min-w-0 text-sm leading-7">
                <p className="font-medium">{item.name} · {item.choice_label}</p>
                <p className="text-secondary">看到的证据：{item.evidence_ids.join("、") || "沿用上一幕"}</p>
                <p>{item.consequence}</p>
                {item.reason && <p className="text-secondary">你的说明：{item.reason}</p>}
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section className="mt-4 rounded-[14px] border border-line bg-surface p-6">
        <h2 className="text-lg font-semibold">交接说明</h2>
        <p className="mt-2 text-sm leading-7 whitespace-pre-line">{recap.handoff || "（没有留下文字说明）"}</p>
        <p className="mt-3 text-xs text-muted">{recap.disclaimer}</p>
      </section>

      <details className="mt-4 rounded-[14px] border border-line bg-surface p-6">
        <summary className="cursor-pointer text-sm font-medium">{recap.reference.title}</summary>
        <ol className="mt-3 space-y-2 text-sm">
          {recap.reference.steps.map((step) => (
            <li key={step.name}><span className="font-medium">{step.name}：</span>{step.choice_label}。{step.note}</li>
          ))}
        </ol>
      </details>

      {error && <p role="alert" className="mt-4 text-sm text-danger-strong">{error}</p>}
      <div className="mt-5 flex flex-wrap gap-3">
        <Button type="button" disabled={sending} onClick={() => void replay()}>再试一条路线</Button>
        {activeRunId && (
          <>
            <Link href={`/theater/runs/${activeRunId}`} className="inline-flex items-center rounded-md border border-line-strong px-4 py-2 text-sm">继续当前调查</Link>
            <button type="button" className="text-sm text-danger" onClick={() => void abandonActive()}>放弃当前局后再试</button>
          </>
        )}
      </div>
    </div>
  );
}
