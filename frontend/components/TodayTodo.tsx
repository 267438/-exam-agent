"use client";

/**
 * 首页功课：卷首行动版，主讲与到期复习分栏，其他在学与专项接在后面。
 *
 * 后端排序的第一条继续学习是「今天这一讲」，其余继续学习收成列表，
 * 到期复习单独成卡。待办仍然只跳转：按钮文案跟着生成状态变，
 * 但不会在首页触发生成（ADR D26，AGENTS.md 第 15 条）。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { useRegisterBand } from "@/components/layout/PageBand";
import Badge from "@/components/ui/Badge";
import CourseProgress from "@/components/learning/CourseProgress";
import Banner from "@/components/ui/Banner";
import { buttonClasses } from "@/components/ui/Button";
import { getWrongQuestions } from "@/services/reviewService";
import { getToday } from "@/services/todayService";
import type { TodayResponse, TodayTodoItem } from "@/types/today";

type BadgeTone = "neutral" | "blue" | "green" | "red" | "amber";

const STATUS_BADGES: Record<string, { tone: BadgeTone; label: string }> = {
  active: { tone: "green", label: "可学习" },
  ready: { tone: "green", label: "可学习" },
  generating: { tone: "blue", label: "生成中" },
  pending_review: { tone: "amber", label: "待审核" },
  missing: { tone: "amber", label: "待生成" },
  not_generated: { tone: "amber", label: "待生成" },
  failed: { tone: "red", label: "生成失败" },
  rejected: { tone: "red", label: "已弃用" },
};

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

function formatAsOf(asOf: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(asOf);
  if (!match) return asOf;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return `${Number(match[2])} 月 ${Number(match[3])} 日 · 星期${WEEKDAYS[date.getDay()]}`;
}

function isLearn(item: TodayTodoItem): boolean {
  return item.kind === "learn_day" || item.kind === "course_lesson";
}

function sourceLabel(item: TodayTodoItem): string {
  return item.kind === "learn_day" ? "公开课" : "自建课";
}

function todoHref(item: TodayTodoItem): string {
  if (
    (item.kind === "course_lesson" || item.kind === "recall_due") &&
    item.course_id != null
  ) {
    return `/courses/${item.course_id}`;
  }
  if (item.kind === "wrong_due") return "/review?due=1";
  if ((item.kind === "learn_day" || item.kind === "review_due") && item.course_slug) {
    return `/public-courses/${item.course_slug}`;
  }
  if (item.kind === "review_due") return "/public-courses";
  return "/public-courses";
}

function passedDays(item: TodayTodoItem, data: TodayResponse): number {
  if (item.kind === "course_lesson" && item.course_id != null) {
    return data.courses.find((course) => course.course_id === item.course_id)?.passed_days ?? 0;
  }
  if (item.kind === "learn_day" && item.course_slug) {
    const course = data.public_courses?.find((row) => row.course_slug === item.course_slug);
    if (!course) return 0;
    if (course.completed) return course.total_days;
    return Math.max(0, course.max_unlocked_day);
  }
  return 0;
}

type HeroAction = { label: string; hint: string; primary: boolean };

function heroAction(item: TodayTodoItem): HeroAction {
  const day = item.day ?? 0;
  const total = item.total_days ?? 0;
  const next = day + 1;
  // 题量已知时给出具体题数（仅公开课；自建课过关线固定为答对 2 题）
  const quizTotal = item.quiz_question_count ?? 0;
  const unlock =
    total > 0 && day >= total
      ? "这是最后一天"
      : item.kind === "learn_day"
        ? quizTotal > 0
          ? `小测 ${quizTotal} 题全对解锁 Day ${next}`
          : `小测满分解锁 Day ${next}`
        : `小测答对 2 题解锁 Day ${next}`;
  switch (item.status) {
    case "not_generated":
    case "missing":
      return {
        label: `去生成 Day ${day}`,
        hint: "在课程里点「生成」后开始，约用掉 1 讲额度",
        primary: true,
      };
    case "generating":
      return { label: "查看生成进度", hint: "通常 1–2 分钟，可以先去复习", primary: false };
    case "failed":
      return { label: "进入课程重试", hint: "上次没有生成完，重试不影响已学进度", primary: true };
    case "pending_review":
      return { label: `去确认 Day ${day}`, hint: "这讲还在待审，确认后才能学", primary: true };
    case "rejected":
      return { label: "进入课程查看", hint: "这讲已弃用，可以在课程里重新生成", primary: false };
    default:
      return { label: `继续学习 Day ${day}`, hint: unlock, primary: true };
  }
}

function DayTiles({
  total,
  passed,
  current,
  hero,
}: {
  total: number;
  passed: number;
  current: number;
  hero?: boolean;
}) {
  if (total <= 0) return null;
  if (!hero && total > 14) return null;
  const label = `已过 ${passed} 天，当前 Day ${current}，共 ${total} 天`;
  return (
    <div className={hero ? "day-tiles is-hero" : "day-tiles is-mini"} role="img" aria-label={label}>
      {Array.from({ length: total }, (_, index) => {
        const day = index + 1;
        const state = day <= passed ? "is-done" : day === current ? "is-now" : "";
        return (
          <span key={day} className={`day-tile ${state}`} style={{ ["--i" as string]: day }}>
            {hero ? day : ""}
          </span>
        );
      })}
    </div>
  );
}

/**
 * 一条到期复习行：左侧大号数字、中间标题与说明、右侧显式行动按钮。
 *
 * 按钮比整行可点的箭头更明确「点进去做什么」，命中区域仍保持 min-h-11。
 */
function ReviewRow({
  count,
  title,
  meta,
  href,
  action,
}: {
  count: number;
  title: string;
  meta: string;
  href?: string;
  action: string;
}) {
  return (
    <div className="home-review-row grid grid-cols-[3rem_minmax(0,1fr)_auto] items-center gap-3 border-t border-line">
      <span className={`home-review-count ${count === 0 ? "text-muted" : "text-primary"}`}>
        {count}
      </span>
      <span className="min-w-0">
        <span className={`block break-words ${count === 0 ? "text-muted" : "font-medium text-ink"}`}>{title}</span>
        <span className="mt-1.5 block text-xs leading-relaxed text-muted">{meta}</span>
      </span>
      {href && count > 0 ? (
        <Link href={href} className={buttonClasses({ variant: "secondary", size: "sm", className: "min-h-11 shrink-0" })}>
          {action}
        </Link>
      ) : (
        <span />
      )}
    </div>
  );
}

/**
 * 零态复习行：没有到期内容时不渲染大号 0，避免「0」在视觉上抢焦点。
 */
function ReviewZeroRow({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="home-review-row border-t border-line">
      <span className="block font-medium text-ink">{title}</span>
      <span className="mt-1.5 block text-xs leading-relaxed text-muted">{meta}</span>
    </div>
  );
}

function DueReview({
  cardItems,
  wrong,
  recalls,
  wrongTotal,
  wrongTotalFailed,
  onRetry,
  headingId,
  emptyNote,
}: {
  cardItems: TodayTodoItem[];
  wrong: TodayTodoItem | undefined;
  recalls: TodayTodoItem[];
  wrongTotal: number | null;
  wrongTotalFailed: boolean;
  onRetry: () => void;
  headingId: string;
  emptyNote?: boolean;
}) {
  return (
    <section className="home-paper home-review" aria-labelledby={headingId}>
      <div className="flex items-baseline justify-between gap-3 border-b border-line pb-4">
        <h2 id={headingId} className="flex items-center gap-2 font-kai text-[25px] text-ink">
          <svg aria-hidden="true" className="text-primary" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M5 20C11 16 15 11 18 4M9 17C3 16 3 10 4 8c5 0 7 4 5 9ZM14 12c0-5 4-8 8-7-1 5-4 7-8 7ZM13 11C8 9 8 5 10 2c4 2 5 5 3 9Z" /></svg>
          该复习了
        </h2>
        <button type="button" className="-my-2 inline-flex min-h-11 min-w-14 items-center justify-center rounded-md px-2 text-xs text-secondary transition-colors hover:bg-hover hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40" onClick={onRetry}>
          刷新
        </button>
      </div>
      {emptyNote ? (
        <div className="home-review-empty"><p className="font-kai text-xl text-ink">今天没有到期的复习。</p><p className="mt-3 text-sm leading-relaxed text-secondary">安心学今天这一讲，等知识点到期再回来。</p></div>
      ) : (
        <div className="relative [&>*:first-child]:border-t-0">
          {cardItems.length === 0 ? (
            <ReviewZeroRow title="公开课知识卡" meta="今天暂无到期知识卡" />
          ) : (
            cardItems.map((item) => (
              <ReviewRow
                key={`cards:${item.course_slug ?? ""}`}
                count={item.count ?? 0}
                title="张知识卡到期"
                meta={
                  item.max_overdue_days > 0
                    ? `最长逾期 ${item.max_overdue_days} 天${item.weak_count > 0 ? `，其中 ${item.weak_count} 张是薄弱点` : ""}`
                    : item.weak_count > 0
                      ? `其中 ${item.weak_count} 张是薄弱点`
                      : item.course_title || "公开课 · 间隔复习"
                }
                href={todoHref(item)}
                action="复习知识卡"
              />
            ))
          )}
          {wrong && (wrong.count ?? 0) > 0 ? (
            <ReviewRow
              count={wrong.count ?? 0}
              title="道错题待复盘"
              meta="小测答错的题第二天回来"
              href="/review?due=1"
              action="去重练"
            />
          ) : (
            <ReviewZeroRow title="错题复盘" meta="今天暂无到期错题" />
          )}
          {recalls.length === 0 ? (
            <ReviewZeroRow title="自建课知识点" meta="今天暂无待回忆知识点" />
          ) : (
            recalls.map((item) => (
              <ReviewRow
                key={`recall:${item.course_id ?? ""}`}
                count={item.count ?? 0}
                title="个知识点待回忆"
                meta={item.course_title ? `${item.course_title} · 到期回忆` : "自建课答对的题 7 天后回来复查"}
                href={todoHref(item)}
                action="去回忆"
              />
            ))
          )}
        </div>
      )}
      <p className="relative mt-4 border-t border-line pt-4 text-xs leading-relaxed text-secondary">先回忆，再看答案。</p>
      <p className="relative mt-2 flex flex-wrap items-center text-xs text-secondary">
        <Link href="/review" className="inline-flex min-h-11 items-center rounded-sm text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40">
          错题本
        </Link>
        {wrongTotalFailed ? "条数暂不可用" : wrongTotal != null ? `里共 ${wrongTotal} 条错题` : "正在统计条数"}
      </p>
    </section>
  );
}

export default function TodayTodo() {
  const [data, setData] = useState<TodayResponse | null>(null);
  const [wrongTotal, setWrongTotal] = useState<number | null>(null);
  const [wrongTotalFailed, setWrongTotalFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const retry = useCallback(() => {
    setLoading(true);
    setError(false);
    setWrongTotalFailed(false);
    setReloadKey((value) => value + 1);
  }, []);

  useEffect(() => {
    let cancelled = false;
    getToday()
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    getWrongQuestions({ page: 1, page_size: 1 })
      .then((res) => {
        if (!cancelled) {
          setWrongTotal(res.total);
          setWrongTotalFailed(false);
        }
      })
      .catch(() => {
        if (!cancelled) setWrongTotalFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  useRegisterBand(
    data
      ? {
          tall: true,
          eyebrow: formatAsOf(data.as_of),
          title: "今日功课",
          subtitle: "从上次停下的地方，接着学。",
        }
      : error
        ? { tall: true, title: "今日功课", subtitle: "今天的功课没有加载出来。" }
        : null,
  );

  const learn = data?.todos.filter(isLearn) ?? [];
  const hero = learn[0];
  const others = learn.slice(1);
  const reviews = data?.todos.filter((item) => !isLearn(item)) ?? [];
  const cardItems = reviews.filter((item) => item.kind === "review_due");
  const wrong = reviews.find((item) => item.kind === "wrong_due");
  const recalls = reviews.filter((item) => item.kind === "recall_due");
  const exam = data?.todos.find((item) => item.kind === "exam_session");

  return (
    <div className="home-dashboard space-y-5 sm:space-y-6">
      {loading && <div className="h-64 animate-pulse rounded-xl border border-line bg-surface" aria-label="正在汇总今日功课" />}
      {!loading && error && (
        <Banner tone="danger"><div className="flex flex-wrap items-center gap-3"><span>今日功课加载失败。</span><button type="button" className={buttonClasses({ variant: "secondary", size: "sm" })} onClick={retry}>重试</button></div></Banner>
      )}
      {!loading && !error && data && (
        <>
          <div className="home-columns grid gap-5 sm:gap-6 lg:grid-cols-[minmax(0,2.05fr)_minmax(300px,1fr)]">
            <div className="min-w-0">
              {hero ? (
                <article className="home-paper home-lesson" aria-label="今天这一讲">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-secondary">
                    <span className="rounded-full bg-primary-subtle px-2.5 py-1 font-kai text-sm font-semibold text-primary">
                      今日这一讲
                    </span>
                    <span>
                      {hero.course_title || "公开课"} / Day {hero.day}
                    </span>
                    {STATUS_BADGES[hero.status] && !["active", "ready"].includes(hero.status) && (
                      <Badge tone={STATUS_BADGES[hero.status].tone}>{STATUS_BADGES[hero.status].label}</Badge>
                    )}
                  </div>
                  {/* 标题优先当天讲义主题；主题未知（未生成 / 待审）时回退课程名 */}
                  <h2 className="mt-4 break-words font-kai text-[28px] leading-snug text-ink sm:text-[34px]">
                    {hero.lesson_title || hero.course_title || "公开课"}
                  </h2>
                  {/* 一句话摘要优先后端事实；未知时回退固定文案 */}
                  <p className="mt-2 break-words text-sm leading-relaxed text-secondary">
                    {hero.lesson_summary || "读一讲，做一次练习，再用小测检验理解。"}
                  </p>
                  <ol className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-secondary">
                    <li className="flex items-center gap-2">
                      <span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-full border border-primary-border text-xs text-primary">1</span>
                      阅读讲义
                    </li>
                    <li className="flex items-center gap-2">
                      <span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-full border border-primary-border text-xs text-primary">2</span>
                      完成练习
                    </li>
                    <li className="flex items-center gap-2">
                      <span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-full border border-primary-border text-xs text-primary">3</span>
                      参加小测
                    </li>
                  </ol>
                  <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
                    <Link href={todoHref(hero)} className={buttonClasses({ variant: heroAction(hero).primary ? "primary" : "secondary", className: "home-primary-action min-h-11" })}>
                      {heroAction(hero).label}
                      <span className="ml-2" aria-hidden="true">→</span>
                    </Link>
                    <p className="text-xs leading-relaxed text-muted">{heroAction(hero).hint}</p>
                  </div>
                  {/* 进度与学习路线收进卡内底栏：路线仍内联展开，不跳页 */}
                  <details className="home-learning-route mt-6 rounded-lg bg-primary-subtle px-4 py-3">
                    <summary className="rounded-sm focus-visible:outline-2 focus-visible:outline-primary">
                      <span className="flex items-center justify-between gap-3 text-xs text-secondary">
                        <span>已通过 {passedDays(hero, data)} / {hero.total_days} 天</span>
                        <span className="text-primary">
                          学习路线
                          <span aria-hidden="true"> ›</span>
                        </span>
                      </span>
                      <CourseProgress passed={passedDays(hero, data)} total={hero.total_days ?? 0} />
                    </summary>
                    <div className="mt-3">
                      <DayTiles hero total={hero.total_days ?? 0} passed={passedDays(hero, data)} current={hero.day ?? 0} />
                    </div>
                  </details>
                </article>
              ) : (
                <article className="home-paper home-lesson">
                  <p className="mb-4 text-xs tracking-widest text-primary">新的学习，从这里开始</p>
                  <h2 className="font-kai text-[30px] text-ink">从一门课开始</h2>
                  <p className="mt-4 text-sm leading-7 text-secondary">公开课打开就能学。也可以写下一个想学的主题，助手按天给你排一门课。</p>
                  <div className="mt-6 flex flex-wrap gap-3">
                    <Link href="/public-courses" className={buttonClasses({ className: "min-h-11" })}>去公开课选一门</Link>
                    <Link href="/courses/new" className={buttonClasses({ variant: "secondary", className: "min-h-11" })}>用一个主题开自建课</Link>
                  </div>
                </article>
              )}
              {others.length > 0 && (
                <section className="home-other-learning mt-6" aria-labelledby="other-learning"><div className="flex items-center justify-between border-b border-line pb-3"><h2 id="other-learning" className="font-kai text-xl font-semibold">其他在学</h2><span className="text-xs text-muted">{others.length} 门</span></div>
                  <ul>{others.map((item) => <li key={`${item.kind}:${item.course_slug ?? ""}:${item.course_id ?? ""}`}><Link href={todoHref(item)} className="home-course-row group flex flex-wrap items-center gap-3 rounded-sm border-b border-line py-4 transition-colors last:border-0 hover:bg-hover focus-visible:outline-2 focus-visible:outline-primary"><span className={`home-book-icon ${item.kind === "course_lesson" ? "is-custom" : ""}`} aria-hidden="true" /><span className="min-w-0 flex-1"><span className="block break-words font-medium text-ink">{item.course_title}</span><span className="mt-1 block text-xs text-secondary">{sourceLabel(item)} · Day {item.day} / {item.total_days}</span></span>{STATUS_BADGES[item.status] && !["active", "ready"].includes(item.status) && <Badge tone={STATUS_BADGES[item.status].tone}>{STATUS_BADGES[item.status].label}</Badge>}<span className="text-xs text-primary group-hover:underline">{heroAction(item).label} →</span></Link></li>)}</ul>
                </section>
              )}
            </div>
            <div className="min-w-0 space-y-5 sm:space-y-6">
              <DueReview cardItems={cardItems} wrong={wrong} recalls={recalls} wrongTotal={wrongTotal} wrongTotalFailed={wrongTotalFailed} onRetry={retry} headingId="due-review" emptyNote={cardItems.length === 0 && !wrong && recalls.length === 0} />
              {exam && (
                <section className="home-paper px-5 py-4 sm:px-6" aria-labelledby="home-exam">
                  <div className="flex items-center justify-between gap-3">
                    <h2 id="home-exam" className="font-kai text-xl font-semibold text-ink">考公专项</h2>
                    <Badge tone={exam.status === "awaiting_confirmation" ? "amber" : "green"}>
                      {exam.status === "awaiting_confirmation" ? "计划已结束" : "今日待完成"}
                    </Badge>
                  </div>
                  <p className="mt-3 break-words font-medium text-ink">{exam.course_title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-secondary">
                    {exam.status === "awaiting_confirmation"
                      ? "本周已结束，请预览下周或恢复安排。"
                      : `今日专项预算 ${exam.estimated_minutes ?? 0} 分钟，${exam.count ?? 0} 项待完成。`}
                  </p>
                  <Link href="/exam" className="mt-3 inline-flex min-h-11 items-center rounded-sm text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40">
                    {exam.status === "awaiting_confirmation" ? "查看专项安排" : "进入今日专项"}
                    <span className="ml-1" aria-hidden="true">↗</span>
                  </Link>
                </section>
              )}
            </div>
          </div>
          {hero && <p className="home-discover flex flex-wrap justify-center gap-x-5 gap-y-3 text-xs text-secondary"><span>想学点新的：</span><Link href="/public-courses" className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-primary">选一门公开课</Link><Link href="/courses/new" className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-primary">用一个主题开自建课</Link></p>}
        </>
      )}
    </div>
  );
}
