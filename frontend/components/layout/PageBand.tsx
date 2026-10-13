"use client";

/**
 * 卷首：列表页和首页把标题放在背景图上，正文从卷首下沿接出来。
 *
 * 已知路由在首屏就有标题（不靠 effect），避免刷新时标题从正文跳进卷首。
 * 页头若带会变的说明（错题条数、对话模块），再用 useRegisterBand 盖掉说明文字。
 */

import { createContext, useContext, useLayoutEffect, useState } from "react";
import { usePathname } from "next/navigation";

export type PageBandContent = {
  eyebrow?: string;
  title: string;
  subtitle?: string;
  /** 首页短卷首，带更明显的标题与底部日期。 */
  tall?: boolean;
};

const KNOWN: Record<string, PageBandContent> = {
  "/exam": { title: "考公专项", subtitle: "河南省考 · 资料分析专项（试用）" },
  "/exam/guide": { title: "小白须知", subtitle: "河南省考流程与选岗方法" },
  "/": {
    title: "今日功课",
    subtitle: "从上次停下的地方，接着学。",
    tall: true,
  },
  "/courses": {
    title: "自建课",
    subtitle: "用主题生成，答对 2 题解锁下一天。",
  },
  "/courses/new": {
    title: "新建课程",
    subtitle: "输入主题与可选资料，生成分天学习大纲。",
  },
  "/public-courses": {
    title: "公开课",
    subtitle: "平台维护的既定课程，打开就能学。",
  },
  "/review": {
    title: "错题本",
    subtitle: "错题归档 · LLM 复盘分析 · 掌握度追踪",
  },
  "/theater": {
    eyebrow: "PRACTICE THEATER / 实战剧场",
    title: "把学过的，放进真实情境",
    subtitle: "接手一个任务，做几次选择，带走一份自己的判断。",
  },
  "/theater/history": {
    title: "我的复盘",
    subtitle: "完成的调查会留在这里。",
  },
  "/admin/users": {
    title: "用户管理",
    subtitle: "开通账号、调整每月 token 额度、停用账号。",
  },
};

export function bandForPath(pathname: string): PageBandContent | null {
  if (KNOWN[pathname]) return KNOWN[pathname];
  if (pathname.startsWith("/review/")) return { title: "错题详情" };
  return null;
}

type BandContextValue = {
  band: PageBandContent | null;
  setBand: (band: PageBandContent | null) => void;
};

const BandContext = createContext<BandContextValue | null>(null);

export function BandProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [seenPath, setSeenPath] = useState(pathname);
  const [override, setOverride] = useState<PageBandContent | null>(null);
  if (seenPath !== pathname) {
    setSeenPath(pathname);
    setOverride(null);
  }
  const band = override ?? bandForPath(pathname);
  return (
    <BandContext.Provider value={{ band, setBand: setOverride }}>{children}</BandContext.Provider>
  );
}

export function usePageBand(): PageBandContent | null {
  return useContext(BandContext)?.band ?? null;
}

/**
 * 用当前页的动态文案替换卷首说明。
 * 卸载时清掉，下一路由先落回 bandForPath 的静态标题。
 */
export function useRegisterBand(next: PageBandContent | null): void {
  const setBand = useContext(BandContext)?.setBand;
  const eyebrow = next?.eyebrow ?? "";
  const title = next?.title ?? "";
  const subtitle = next?.subtitle ?? "";
  const tall = Boolean(next?.tall);
  const active = next != null;

  useLayoutEffect(() => {
    if (!setBand) return;
    setBand(
      active
        ? {
            eyebrow: eyebrow || undefined,
            title,
            subtitle: subtitle || undefined,
            tall: tall || undefined,
          }
        : null,
    );
    return () => setBand(null);
  }, [setBand, active, eyebrow, title, subtitle, tall]);
}

export function PageBandView({ band }: { band: PageBandContent }) {
  const pathname = usePathname();
  const width = band.tall ? "max-w-[1280px]" : pathname.startsWith("/theater") ? "max-w-[1200px]" : "max-w-[1120px]";
  return (
    <section className={band.tall ? "bg-scene band-tall" : "bg-scene min-h-[140px]"} aria-label={band.title}>
      <div className={`relative z-[1] mx-auto w-full px-4 pt-7 pb-6 sm:px-8 sm:pt-9 ${width}`}>
        {band.eyebrow && !band.tall && <p className="text-[13px] text-secondary">{band.eyebrow}</p>}
        <h1
          className={
            band.tall
              ? "font-kai text-[36px] leading-tight font-normal tracking-wide text-ink sm:text-[48px]"
              : "font-kai text-[28px] leading-tight font-normal tracking-wide text-ink sm:text-[32px]"
          }
        >
          {band.title}
        </h1>
        {band.subtitle && <p className="mt-1.5 max-w-3xl text-sm text-secondary">{band.subtitle}</p>}
        {band.eyebrow && band.tall && <p className="mt-2 text-xs tracking-wide text-muted">{band.eyebrow}</p>}
      </div>
    </section>
  );
}
