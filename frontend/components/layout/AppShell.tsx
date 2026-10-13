/**
 * 全局骨架（CHG-032 / CHG-052）：顶栏 + 卷首 + 内容区。
 *
 * 两种模式：
 * - `standard`  首页、错题本、课程列表、对话——卷首放标题，正文在纸面上；
 * - `immersive` 课程看板——内容区占满顶栏以下的高度，背景只从阅读区两侧透出。
 *
 * ★ D17：immersive 只做「外层占满视口 + 顶栏不参与滚动」，
 * 即 `flex h-screen flex-col` + `<main className="flex min-h-0 flex-1">`。
 * 看板内部的侧栏与正文滚动轴不变。
 *
 * `/login`、`/register`、`/showcase` 不进骨架。
 */

"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";

import { hydrateCustomBackground } from "@/lib/backgrounds";
import { cn } from "@/components/ui/cn";

import { AuthProvider } from "./AuthContext";
import { BandProvider, PageBandView, usePageBand } from "./PageBand";
import TopNav from "./TopNav";

const BARE_ROUTES = ["/login", "/register", "/showcase"];

function isImmersive(pathname: string): boolean {
  if (pathname === "/ai-learning") return true;
  if (/^\/public-courses\/[^/]+\/?$/.test(pathname)) return true;
  return /^\/courses\/\d+\/?$/.test(pathname);
}

function ShellFrame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const band = usePageBand();

  useEffect(() => {
    void hydrateCustomBackground();
  }, []);

  if (isImmersive(pathname)) {
    return (
      <div className="flex h-screen flex-col">
        <TopNav />
        <main className="flex min-h-0 flex-1">{children}</main>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col">
      <TopNav />
      {band && <PageBandView band={band} />}
      <main
        className={cn(
          "relative z-[1] mx-auto w-full flex-1 px-4 pb-12 sm:px-8",
          pathname === "/" ? "max-w-[1280px]" : pathname.startsWith("/theater") ? "max-w-[1200px]" : "max-w-[1120px]",
          band?.tall ? "home-pull" : "pt-8",
        )}
      >
        {children}
      </main>
    </div>
  );
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (BARE_ROUTES.includes(pathname)) return <>{children}</>;

  return (
    <AuthProvider>
      <BandProvider>
        <ShellFrame>{children}</ShellFrame>
      </BandProvider>
    </AuthProvider>
  );
}
