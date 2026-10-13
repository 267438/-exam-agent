"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiError } from "@/services/http";
import { listTheaterRuns } from "@/services/theaterService";
import type { TheaterRunSummary } from "@/types/theater";

export default function TheaterHistory() {
  const [runs, setRuns] = useState<TheaterRunSummary[] | null>(null);
  const [error, setError] = useState("");

  function load() {
    setError("");
    listTheaterRuns("completed").then((data) => setRuns(data.runs)).catch((reason: unknown) => {
      setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
    });
  }

  useEffect(() => {
    let cancelled = false;
    listTheaterRuns("completed")
      .then((data) => {
        if (!cancelled) setRuns(data.runs);
      })
      .catch((reason: unknown) => {
        if (!cancelled) setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) return <p role="alert" className="text-sm text-danger-strong">{error} <button type="button" className="underline" onClick={load}>重试</button></p>;
  if (!runs) return <p className="text-sm text-muted">正在读取复盘…</p>;
  if (!runs.length) {
    return (
      <section className="rounded-xl border border-line bg-surface px-6 py-8">
        <h2 className="font-kai text-2xl">还没有完成的复盘</h2>
        <p className="mt-2 text-sm text-secondary">走完一局之后，选择、证据和交接会留在这里。</p>
        <Link href="/theater" className="mt-4 inline-block text-sm text-primary">返回剧场</Link>
      </section>
    );
  }

  return (
    <ul className="space-y-3">
      {runs.map((run) => (
        <li key={run.id}>
          <Link href={`/theater/runs/${run.id}/recap`} className="block rounded-xl border border-line bg-surface px-4 py-4 hover:bg-hover">
            <p className="font-medium">{run.title}</p>
            <p className="mt-1 text-sm text-secondary">
              {run.replay ? "复玩 · " : ""}完成于 {run.completed_at?.replace("T", " ").slice(0, 16)}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}
