/**
 * 大屏展示页 `/showcase`（docs/specs/2026-09-23-showcase-design.md）。
 *
 * 一道会自己揭晓的题：提问 20 秒 → 揭晓 15 秒 → 换下一题，两门公开课交替。
 * 内容全部来自打包进前端的静态题库（lib/showcase/），本页**不请求任何 /api 接口**、
 * 不读 Cookie、不接触身份——公共屏幕上看不到任何用户数据。
 *
 * 画布固定 1920×1080，按视口等比缩放居中；4K 屏与 1080p 屏同一套布局。
 */

"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { SHOWCASE_ITEMS, type ShowcaseItem } from "@/lib/showcase/items";
import { SHOWCASE_PATHS, type ShowcasePath } from "@/lib/showcase/paths";

/* ---------------- 节奏与画布 ---------------- */

/** 提问阶段时长（毫秒） */
const ASK_MS = 20_000;
/** 揭晓阶段时长（毫秒） */
const REVEAL_MS = 15_000;
/** 揭晓过渡时长（毫秒），与 prefers-reduced-motion 的直切对应 */
const TRANSITION_MS = 600;

/** 画布设计尺寸；页面按 min(视口/画布) 等比缩放 */
const CANVAS_W = 1920;
const CANVAS_H = 1080;

/** 防烙印：每换一题，左栏内容在三个预设偏移之间轮换 */
const BURN_IN_OFFSETS = [
  { x: 0, y: 0 },
  { x: 24, y: -20 },
  { x: -24, y: 20 },
] as const;

/** 本地时间凌晨 4 点整页刷新，拿到新部署的题库 */
const DAILY_RELOAD_HOUR = 4;

/** 二维码目标。部署到真实域名后重新生成 public/showcase-qr.png 并改这里。 */
const QR_URL = "/register";

/* ---------------- 轮播顺序 ---------------- */

/**
 * 两门课各自打乱，再交错合并；全部播完前不重复。
 * 新一轮的第一题不等于上一轮最后一题（避免跨轮重复）。
 */
function buildQueue(previousLast?: ShowcaseItem): ShowcaseItem[] {
  const byCourse = new Map<string, ShowcaseItem[]>();
  for (const item of SHOWCASE_ITEMS) {
    const list = byCourse.get(item.courseSlug) ?? [];
    list.push(item);
    byCourse.set(item.courseSlug, list);
  }
  const shuffled = [...byCourse.values()].map((list) => {
    const copy = [...list];
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  });

  const queue: ShowcaseItem[] = [];
  let more = true;
  while (more) {
    more = false;
    for (const list of shuffled) {
      const next = list.shift();
      if (next) {
        queue.push(next);
        more = true;
      }
    }
  }
  // 新一轮首题与上一轮末题同题时，把首题与第二题交换
  if (
    previousLast &&
    queue.length > 1 &&
    queue[0] === previousLast
  ) {
    [queue[0], queue[1]] = [queue[1], queue[0]];
  }
  return queue;
}

/* ---------------- 右栏路线 ---------------- */

function CoursePath({ path, day }: { path: ShowcasePath; day: number }) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-baseline justify-between">
        <span className="text-[28px] font-semibold text-showcase-ink">{path.title}</span>
        <span className="text-[24px] text-showcase-slate">{path.totalLabel}</span>
      </div>

      <ol className="mt-8 flex-1 space-y-3">
        {path.days
          ? path.days.map((d) => {
              const current = d.day === day;
              return (
                <li
                  key={d.day}
                  className={
                    current
                      ? "flex items-baseline gap-4 font-semibold text-primary"
                      : "flex items-baseline gap-4 text-showcase-slate"
                  }
                >
                  <span className="w-8 shrink-0 text-right text-[22px] tabular-nums">
                    {d.day}
                  </span>
                  <span className="text-[24px]">{d.label}</span>
                </li>
              );
            })
          : path.stages?.map((s) => {
              const current = day >= s.fromDay && day <= s.toDay;
              return (
                <li
                  key={s.label}
                  className={
                    current
                      ? "flex items-baseline gap-4 font-semibold text-primary"
                      : "flex items-baseline gap-4 text-showcase-slate"
                  }
                >
                  <span className="text-[24px]">{s.label}</span>
                  {current && (
                    <span className="text-[22px] tabular-nums">第 {day} 天</span>
                  )}
                </li>
              );
            })}
      </ol>

      <div className="mt-8 flex items-end gap-6">
        {/* 二维码：离线生成（scripts/generate-showcase-qr.mjs）。部署换域名后重跑该脚本。 */}
        {/* eslint-disable-next-line @next/next/no-img-element -- 矢量二维码无需 next/image 优化 */}
        <img
          src="/showcase-qr.svg"
          alt={`扫码打开 ${QR_URL}`}
          width={168}
          height={168}
          className="shrink-0 rounded-md border-2 border-primary bg-white p-2"
        />
        <p className="pb-1 text-[24px] leading-9 text-showcase-ink">
          扫码，从
          <br />
          第 1 天学起
        </p>
      </div>
    </div>
  );
}

/* ---------------- 主组件 ---------------- */

export default function ShowcaseScreen() {
  const [queue, setQueue] = useState<ShowcaseItem[]>(() => buildQueue());
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(Math.round(ASK_MS / 1000));
  const [scale, setScale] = useState(1);

  const item = queue[index];
  const path = SHOWCASE_PATHS[item.courseSlug];
  const offset = BURN_IN_OFFSETS[index % BURN_IN_OFFSETS.length];

  /** 前进一个阶段：提问 → 揭晓 → 下一题（空格键也走这里） */
  const advance = useCallback(() => {
    setRevealed((wasRevealed) => {
      if (!wasRevealed) return true;
      // 揭晓 → 下一题：倒计时在状态更新里一并重置，不进 effect
      setSecondsLeft(Math.round(ASK_MS / 1000));
      setIndex((i) => {
        const next = i + 1;
        if (next < queue.length) return next;
        // 一轮播完：按上一轮末题重建队列，避免跨轮重复
        setQueue(buildQueue(queue[queue.length - 1]));
        return 0;
      });
      return false;
    });
  }, [queue]);

  /* 等比缩放：视口变化时重算 */
  useEffect(() => {
    const update = () =>
      setScale(Math.min(window.innerWidth / CANVAS_W, window.innerHeight / CANVAS_H));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);

  /* 提问倒计时 + 提问 → 揭晓 → 下一题的定时器（同一阶段，合并成一个 effect） */
  useEffect(() => {
    const tick = revealed
      ? undefined
      : setInterval(() => setSecondsLeft((s) => Math.max(0, s - 1)), 1000);
    const phaseMs = revealed ? REVEAL_MS : ASK_MS;
    const timer = setTimeout(advance, phaseMs);
    return () => {
      if (tick) clearInterval(tick);
      clearTimeout(timer);
    };
  }, [index, revealed, advance]);

  /* 每天凌晨 4 点整页刷新 */
  useEffect(() => {
    const now = new Date();
    const next = new Date(now);
    next.setHours(DAILY_RELOAD_HOUR, 0, 0, 0);
    if (next <= now) next.setDate(next.getDate() + 1);
    const timer = setTimeout(() => window.location.reload(), next.getTime() - now.getTime());
    return () => clearTimeout(timer);
  }, []);

  /* 操作员快捷键：空格跳到下一阶段（屏上不提示） */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code === "Space") {
        e.preventDefault();
        advance();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [advance]);

  const transition = useMemo(
    () =>
      `opacity ${TRANSITION_MS}ms ease, transform ${TRANSITION_MS}ms ease, font-size ${TRANSITION_MS}ms ease`,
    [],
  );

  return (
    <div className="flex h-screen w-screen items-center justify-center overflow-hidden bg-showcase-paper">
      <div
        className="relative shrink-0"
        style={{
          width: CANVAS_W,
          height: CANVAS_H,
          transform: `scale(${scale})`,
        }}
      >
        <div className="grid h-full grid-cols-[1240px_1px_1fr]">
          {/* 左栏：题目与讲解 */}
          <section
            className="relative flex flex-col px-[96px] pt-[120px]"
            style={{ transform: `translate(${offset.x}px, ${offset.y}px)` }}
          >
            <p className="text-[24px] text-showcase-slate">
              {path.title}，第 {item.day} 天
            </p>

            <h1
              className="font-semibold text-showcase-ink motion-reduce:transition-none"
              style={{
                marginTop: revealed ? 56 : 180,
                fontSize: revealed ? 40 : 84,
                lineHeight: revealed ? 1.3 : 1.25,
                maxWidth: "12em",
                transition,
              }}
            >
              {item.prompt}
            </h1>

            {!revealed && (
              <p className="mt-10 text-[24px] text-showcase-slate">
                {secondsLeft} 秒后揭晓
              </p>
            )}

            {revealed && (
              <div className="mt-12 flex gap-8 motion-reduce:transition-none">
                {/* 书页金竖线：全屏唯一的暖色，只在揭晓时出现 */}
                <span
                  aria-hidden
                  className="w-[6px] shrink-0 self-stretch rounded-full bg-showcase-page-edge"
                />
                <div>
                  <p className="max-w-[26em] text-[32px] leading-[1.6] text-showcase-ink">
                    {item.reveal}
                  </p>
                  <p className="mt-10 text-[24px] text-showcase-slate">
                    第 {item.day} 天还会讲：{item.alsoToday.join("、")}
                  </p>
                  <p className="mt-3 text-[24px] text-showcase-slate">在手机上接着学</p>
                </div>
              </div>
            )}
          </section>

          {/* 分隔线 */}
          <div aria-hidden className="my-[120px] bg-showcase-mist" />

          {/* 右栏：课程路线 + 二维码 */}
          <aside className="px-[64px] py-[120px]">
            <CoursePath path={path} day={item.day} />
          </aside>
        </div>
      </div>
    </div>
  );
}
