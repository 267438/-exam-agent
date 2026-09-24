"use client";

/**
 * 首页功课（CHG-037 的数据，CHG-052 的排法）。
 *
 * 后端排序的第一条继续学习是「今天这一讲」，其余继续学习收成列表，
 * 到期复习单独成卡。待办仍然只跳转：按钮文案跟着生成状态变，
 * 但不会在首页触发生成（ADR D26，AGENTS.md 第 15 条）。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { useRegisterBand } from "@/components/layout/PageBand";
import Badge from "@/components/ui/Badge";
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
  return `${Number(match[2])} 月 ${Number(match[3])} 日，星期${WEEKDAYS[date.getDay()]}`;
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
    return Math.max(0, course.max_unlocked_day - 1);
  }
  return 0;
}

function homeSubtitle(data: TodayResponse): string {
  const learnCount = data.todos.filter(isLearn).length;
  const cards = data.todos.find((item) => item.kind === "review_due")?.count ?? 0;
  if (learnCount === 0) return "还没有在学的课。选一门，今天就能开始。";
  if (cards > 0) return `${learnCount} 门课在学，${cards} 张知识卡到期。`;
  return `${learnCount} 门课在学。`;
}

type HeroAction = { label: string; hint: string; primary: boolean };

function heroAction(item: TodayTodoItem): HeroAction {
  const day = item.day ?? 0;
  const total = item.total_days ?? 0;
  const next = day + 1;
  const unlock =
    total > 0 && day >= total
      ? "这是最后一天"
      : item.kind === "learn_day"
        ? `小测满分解锁 Day ${next}`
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

function ReviewRow({
  count,
  title,
  meta,
  href,
}: {
  count: number;
  title: string;
  meta: string;
  href?: string;
}) {
  const body = (
    <>
      <span className={`text-center text-2xl font-semibold tabular-nums ${count === 0 ? "text-muted" : "text-ink"}`}>
        {count}
      </span>
      <span className="min-w-0">
        <span className={`block ${count === 0 ? "text-muted" : "font-medium text-ink"}`}>{title}</span>
        <span className="mt-0.5 block text-xs text-muted">{meta}</span>
      </span>
      {href && count > 0 ? <span className="text-sm text-primary group-hover:underline">去复习</span> : <span />}
    </>
  );
  const className = "grid grid-cols-[2.75rem_minmax(0,1fr)_auto] items-center gap-3 border-t border-line py-3";
  if (!href || count === 0) return <div className={className}>{body}</div>;
  return (
    <Link href={href} className={`group ${className}`}>
      {body}
    </Link>
  );
}

function DueReview({
  cardItems,
  wrong,
  recalls,
  wrongTotal,
  onRetry,
  headingId,
  emptyNote,
}: {
  cardItems: TodayTodoItem[];
  wrong: TodayTodoItem | undefined;
  recalls: TodayTodoItem[];
  wrongTotal: number | null;
  onRetry: () => void;
  headingId: string;
  emptyNote?: boolean;
}) {
  return (
    <section className="rounded-xl border border-line bg-surface px-5 pt-4 pb-3" aria-labelledby={headingId}>
      <div className="mb-1 flex items-baseline justify-between">
        <h2 id={headingId} className="text-[15px] font-semibold text-ink">
          该复习了
        </h2>
        <button type="button" className="text-sm text-primary hover:underline" onClick={onRetry}>
          刷新
        </button>
      </div>
      {emptyNote ? (
        <p className="py-3 text-sm text-secondary">今天没有到期的复习。</p>
      ) : (
        <div className="[&>*:first-child]:border-t-0">
          {cardItems.length === 0 ? (
            <ReviewRow count={0} title="张知识卡到期" meta="公开课的间隔复习会出现在这里" />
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
                      : "今天到期"
                }
                href={todoHref(item)}
              />
            ))
          )}
          <ReviewRow
            count={wrong?.count ?? 0}
            title="道错题到期"
            meta="小测答错的题第二天回来"
            href="/review?due=1"
          />
          {recalls.length === 0 ? (
            <ReviewRow count={0} title="个答对的点到期" meta="自建课答对的题 7 天后回来复查" />
          ) : (
            recalls.map((item) => (
              <ReviewRow
                key={`recall:${item.course_id ?? ""}`}
                count={item.count ?? 0}
                title={item.course_title ? `《${item.course_title}》里答对的点到期` : "个答对的点到期"}
                meta="自建课答对的题 7 天后回来复查"
                href={todoHref(item)}
              />
            ))
          )}
        </div>
      )}
      <p className="mt-1 border-t border-line pt-3 text-sm text-secondary">
        <Link href="/review" className="text-primary hover:underline">
          错题本
        </Link>
        {wrongTotal != null ? `里共 ${wrongTotal} 条错题` : "正在统计条数"}
      </p>
    </section>
  );
}

export default function TodayTodo() {
  const [data, setData] = useState<TodayResponse | null>(null);
  const [wrongTotal, setWrongTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const retry = useCallback(() => {
    setLoading(true);
    setError(false);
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
        if (!cancelled) setWrongTotal(res.total);
      })
      .catch(() => {});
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
          subtitle: homeSubtitle(data),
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

  return (
    <div className="space-y-9">
      {loading && (
        <div className="rounded-[14px] bg-surface px-6 py-7 shadow-[0_1px_2px_rgba(30,39,51,0.06),0_18px_40px_-20px_rgba(30,39,51,0.32)] sm:px-8">
          <div className="h-4 w-28 animate-pulse rounded bg-hover" />
          <div className="mt-4 h-8 w-2/3 animate-pulse rounded bg-hover" />
          <div className="mt-5 h-8 w-48 animate-pulse rounded bg-hover" />
        </div>
      )}

      {!loading && error && (
        <Banner tone="danger">
          <div className="flex flex-wrap items-center gap-3">
            <span>今日功课加载失败。</span>
            <button type="button" className={buttonClasses({ variant: "secondary", size: "sm" })} onClick={retry}>
              重试
            </button>
          </div>
        </Banner>
      )}

      {!loading && !error && data && !hero && (
        <article className="rounded-[14px] bg-surface px-6 py-7 shadow-[0_1px_2px_rgba(30,39,51,0.06),0_18px_40px_-20px_rgba(30,39,51,0.32)] sm:px-8">
          <h2 className="font-kai text-[28px] leading-snug font-normal text-ink">从一门课开始</h2>
          <p className="mt-2 max-w-xl text-sm text-secondary">
            公开课打开就能学。也可以写下一个想学的主题，助手按天给你排一门课。
          </p>
          <div className="mt-5 flex flex-col gap-2 sm:flex-row">
            <Link href="/public-courses" className={buttonClasses({ className: "h-11 px-5" })}>
              去公开课选一门
            </Link>
            <Link href="/courses/new" className={buttonClasses({ variant: "secondary", className: "h-11 px-5" })}>
              用一个主题开自建课
            </Link>
          </div>
        </article>
      )}

      {!loading && !error && data && hero && (
        <article
          className="rounded-[14px] bg-surface px-6 py-7 shadow-[0_1px_2px_rgba(30,39,51,0.06),0_18px_40px_-20px_rgba(30,39,51,0.32)] sm:px-8"
          aria-label="今天这一讲"
        >
          <div className="grid items-end gap-5 sm:grid-cols-[minmax(0,1fr)_auto]">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2 text-[13px] text-secondary">
                <span>今天这一讲</span>
                <span className="inline-flex h-5 items-center rounded px-1.5 text-xs shadow-[inset_0_0_0_1px_var(--color-line-strong)]">
                  {sourceLabel(hero)}
                </span>
                {STATUS_BADGES[hero.status] && (
                  <Badge tone={STATUS_BADGES[hero.status].tone}>{STATUS_BADGES[hero.status].label}</Badge>
                )}
              </div>
              <h2 className="mt-2.5 font-kai text-[26px] leading-snug font-normal text-ink sm:text-[30px]">
                {hero.course_title || "公开课"}
              </h2>
              <p className="mt-1 text-sm text-secondary tabular-nums">
                Day {hero.day ?? ""}，共 {hero.total_days ?? ""} 天
              </p>
            </div>
            <div className="flex flex-col items-stretch gap-2 sm:items-end">
              <Link
                href={todoHref(hero)}
                className={buttonClasses({
                  variant: heroAction(hero).primary ? "primary" : "secondary",
                  className: "h-11 px-5 text-[15px]",
                })}
              >
                {heroAction(hero).label}
              </Link>
              <p className="text-xs text-muted sm:max-w-[260px] sm:text-right">{heroAction(hero).hint}</p>
            </div>
          </div>
          <div className="mt-5">
            <DayTiles
              hero
              total={hero.total_days ?? 0}
              passed={passedDays(hero, data)}
              current={hero.day ?? 0}
            />
          </div>
        </article>
      )}

      {!loading && !error && data && hero && (
        <div className="grid items-start gap-9 lg:grid-cols-[minmax(0,1fr)_21rem]">
          <section aria-labelledby="other-learning">
            {others.length > 0 && (
              <>
                <div className="mb-1 flex items-baseline justify-between">
                  <h2 id="other-learning" className="text-[15px] font-semibold text-ink">
                    其他在学
                  </h2>
                  <Link href="/courses" className="text-sm text-primary hover:underline">
                    全部课程
                  </Link>
                </div>
                <ul>
                  {others.map((item) => {
                    const badge = STATUS_BADGES[item.status];
                    return (
                      <li key={`${item.kind}:${item.course_slug ?? ""}:${item.course_id ?? ""}:${item.day ?? ""}`}>
                        <Link
                          href={todoHref(item)}
                          className="group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 border-t border-line px-1 py-3.5 first:border-transparent sm:grid-cols-[minmax(0,1fr)_auto_auto_2.5rem]"
                        >
                          <span className="min-w-0">
                            <span className="block truncate font-medium text-ink">{item.course_title}</span>
                            <span className="mt-1 flex items-center gap-2 text-xs text-secondary tabular-nums">
                              <span className="inline-flex h-5 items-center rounded px-1.5 shadow-[inset_0_0_0_1px_var(--color-line-strong)]">
                                {sourceLabel(item)}
                              </span>
                              Day {item.day ?? ""}，共 {item.total_days ?? ""} 天
                            </span>
                          </span>
                          <span className="hidden sm:block">
                            <DayTiles
                              total={item.total_days ?? 0}
                              passed={passedDays(item, data)}
                              current={item.day ?? 0}
                            />
                          </span>
                          {badge ? <Badge tone={badge.tone}>{badge.label}</Badge> : <span />}
                          <span className="text-sm text-primary group-hover:underline">继续</span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
            <p className="mt-3.5 flex flex-wrap gap-x-4 gap-y-1 text-sm text-secondary">
              <span>想学点新的：</span>
              <Link href="/public-courses" className="text-primary hover:underline">
                去公开课选一门
              </Link>
              <Link href="/courses/new" className="text-primary hover:underline">
                用一个主题开自建课
              </Link>
            </p>
          </section>

          <DueReview
            cardItems={cardItems}
            wrong={wrong}
            recalls={recalls}
            wrongTotal={wrongTotal}
            onRetry={retry}
            headingId="due-review"
          />
        </div>
      )}

      {!loading && !error && data && !hero && (
        <DueReview
          cardItems={cardItems}
          wrong={wrong}
          recalls={recalls}
          wrongTotal={wrongTotal}
          onRetry={retry}
          headingId="due-review-empty"
          emptyNote={reviews.length === 0}
        />
      )}
    </div>
  );
}
