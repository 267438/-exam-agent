"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { ApiError } from "@/services/http";
import { listTheaterCases, startTheaterRun } from "@/services/theaterService";
import type { TheaterCaseCard, TheaterLobbyData } from "@/types/theater";

import { useTheaterMotion } from "./useTheaterMotion";

const STEPS = [
  { num: "01", title: "读现场", text: "从一段问题开始，信息逐步出现。" },
  { num: "02", title: "做判断", text: "每次选择，都有可追溯的后果。" },
  { num: "03", title: "留复盘", text: "留下你的依据，下次换条路再试。" },
];

export default function TheaterLobby() {
  const router = useRouter();
  const motion = useTheaterMotion();
  const [data, setData] = useState<TheaterLobbyData | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  function load() {
    setError("");
    listTheaterCases().then(setData).catch((reason: unknown) => {
      setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
    });
  }

  useEffect(() => {
    let cancelled = false;
    listTheaterCases()
      .then((value) => {
        if (!cancelled) setData(value);
      })
      .catch((reason: unknown) => {
        if (!cancelled) setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function enter(card: TheaterCaseCard) {
    if (card.active_run) {
      router.push(`/theater/runs/${card.active_run.id}`);
      return;
    }
    setStarting(true);
    setError("");
    try {
      const run = await startTheaterRun(card.slug);
      router.push(`/theater/runs/${run.id}`);
    } catch (reason: unknown) {
      setError(reason instanceof ApiError ? reason.message : "未保存。网络恢复后可以再进入。");
      setStarting(false);
    }
  }

  const featured = data?.cases?.[0];

  return (
    <div className="min-w-0">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">今天，接手这桩小事</h2>
        <div className="flex items-center gap-3">
          <button type="button" className="text-sm text-secondary underline-offset-4 hover:underline" aria-pressed={motion.paused} onClick={motion.toggle}>
            {motion.paused ? "开启动效" : "暂停动效"}
          </button>
          <Link href="/theater/history" className="text-sm text-primary">我的复盘</Link>
        </div>
      </div>

      {error && (
        <p role="alert" className="mb-4 rounded-xl border border-danger-border bg-danger-subtle px-4 py-3 text-sm text-danger-strong">
          {error}
          <button type="button" className="ml-3 underline" onClick={load}>重试</button>
        </p>
      )}

      {!data && !error && <p className="text-sm text-muted">正在读取剧场…</p>}

      {data?.notice && !featured && (
        <section className="rounded-xl border border-line bg-surface px-6 py-8">
          <h2 className="font-kai text-2xl">暂无已发布案例</h2>
          <p className="mt-2 text-sm text-secondary">公开课和自建课仍可以照常学习。新的情境会在人工校核后出现在这里。</p>
        </section>
      )}

      {featured && (
        <article className="grid items-stretch gap-6 rounded-[14px] border border-line bg-surface p-6 sm:p-8 lg:grid-cols-[minmax(0,1fr)_280px]">
          <div className="min-w-0">
            <p className="text-xs tracking-widest text-muted">{featured.kicker}</p>
            <h2 className="mt-3 font-kai text-4xl leading-tight text-ink">{featured.title}</h2>
            <p className="mt-4 max-w-xl text-sm leading-7 text-secondary">{featured.summary}</p>
            <p className="mt-4 text-sm text-secondary">角色：{featured.role} · {featured.scenes.length} 幕 · 约 {featured.minutes} 分钟</p>
            <ol className="mt-4 flex flex-wrap gap-2">
              {featured.scenes.map((scene, index) => (
                <li key={scene.id} className="rounded-full border border-line bg-subtle px-3 py-1 text-xs text-secondary">
                  {index + 1}. {scene.name}
                </li>
              ))}
            </ol>
            <div className="mt-6">
              {featured.unavailable_reason === "withdrawn" ? (
                <p className="text-sm text-secondary">这个案例已停用。已经开始的记录仍可以打开。</p>
              ) : featured.available || featured.active_run ? (
                <Button type="button" disabled={starting} onClick={() => void enter(featured)}>
                  {featured.active_run ? `继续调查 · 第 ${featured.active_run.scene_index} 幕` : "进入案件"}
                </Button>
              ) : (
                <Link href={featured.prerequisite.href} className="inline-flex rounded-md bg-primary px-4 py-2 text-sm font-medium text-white">
                  先去学习
                </Link>
              )}
            </div>
            <p className="mt-3 text-sm text-muted">
              前置：{featured.prerequisite.label}
              {featured.prerequisite.met ? " · 已达到" : ` · 需要通过《${featured.prerequisite.course_title}》第 ${featured.prerequisite.required_day} 天小测`}
            </p>
          </div>
          <div className="theater-float relative hidden min-h-64 lg:block" aria-hidden="true">
            <div className="absolute top-6 right-4 h-52 w-44 rotate-3 rounded-xl border border-line bg-subtle" />
            <div className="absolute top-3 right-8 h-52 w-44 -rotate-2 rounded-xl border border-line bg-page" />
            <div className="absolute top-0 right-12 flex h-56 w-48 flex-col rounded-xl border border-line-strong bg-surface p-4 shadow-sm">
              <p className="text-[11px] tracking-widest text-muted">CASE FILE / 001</p>
              <p className="mt-4 font-kai text-xl leading-snug">有引用的答案。没解决的问题。</p>
              <p className="mt-4 text-xs leading-5 text-muted">周五 · 16:40<br />附件：一段回答 / 一条引用</p>
              <span className="mt-auto self-end rounded-full border border-primary-border px-2 py-0.5 text-[11px] text-primary">待你查证</span>
            </div>
          </div>
        </article>
      )}

      <ol className="mt-6 grid gap-3 sm:grid-cols-3">
        {STEPS.map((step) => (
          <li key={step.num} className="rounded-xl border border-line bg-surface px-4 py-4">
            <p className="font-mono text-xs text-primary">{step.num}</p>
            <h3 className="mt-1 text-sm font-semibold">{step.title}</h3>
            <p className="mt-1 text-sm text-secondary">{step.text}</p>
          </li>
        ))}
      </ol>

      {!!data?.upcoming.length && (
        <section className="mt-8">
          <h2 className="text-lg font-semibold">下一批故事，正在酝酿</h2>
          <ul className="mt-3 grid gap-3 sm:grid-cols-2">
            {data.upcoming.map((item) => (
              <li key={item.title} className="rounded-xl border border-dashed border-line bg-surface px-4 py-4 text-secondary">
                <p className="font-medium text-ink">{item.title}</p>
                <p className="mt-1 text-sm">{item.note}，还不能开始。</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
