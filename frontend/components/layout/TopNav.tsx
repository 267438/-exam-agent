/**
 * 全局顶栏（CHG-032 / CHG-033 / CHG-036）—— AppShell 的顶栏本体。
 *
 * 结构：左 Logo / 中主导航（含管理员「用户管理」）/ 右用户区（额度 + 用户名 + 退出）。
 * 窄屏把导航收进汉堡菜单，避免顶栏把「退出」挤出视口。
 */

"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import Button from "@/components/ui/Button";
import { cn } from "@/components/ui/cn";
import { formatQuotaLine } from "@/lib/quota";

import { useAuth } from "./AuthContext";
import BackgroundMenu from "./BackgroundMenu";
import { clearExamDrafts } from "@/lib/examDrafts";
import { clearTheaterDrafts } from "@/lib/theaterDrafts";

type NavItem = {
  href: string;
  label: string;
  isActive: (p: string) => boolean;
  adminOnly?: boolean;
};

const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "首页", isActive: (p) => p === "/" },
  { href: "/courses", label: "自建课", isActive: (p) => p.startsWith("/courses") },
  { href: "/public-courses", label: "公开课", isActive: (p) => p.startsWith("/public-courses") || p.startsWith("/ai-learning") },
  { href: "/exam", label: "考公专项", isActive: (p) => p === "/exam" || p.startsWith("/exam/") },
  { href: "/review", label: "错题本", isActive: (p) => p.startsWith("/review") },
  { href: "/theater", label: "实战剧场", isActive: (p) => p.startsWith("/theater") },
  {
    href: "/admin/users",
    label: "用户管理",
    isActive: (p) => p.startsWith("/admin"),
    adminOnly: true,
  },
];

function NavLinks({
  items,
  pathname,
  onNavigate,
  stacked,
}: {
  items: NavItem[];
  pathname: string;
  onNavigate?: () => void;
  stacked?: boolean;
}) {
  return (
    <>
      {items.map((item) => {
        const active = item.isActive(pathname);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            onClick={onNavigate}
            className={cn(
              "rounded-md px-3 text-sm whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40",
              stacked ? "flex min-h-11 items-center py-2" : "relative flex h-full shrink-0 items-center",
              active
                ? stacked
                  ? "bg-primary-subtle font-medium text-primary"
                  : "font-semibold text-primary after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:bg-primary"
                : "text-secondary hover:bg-hover hover:text-ink",
            )}
          >
            {item.label}
          </Link>
        );
      })}
    </>
  );
}

export default function TopNav() {
  const pathname = usePathname();
  const { me } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuPath, setMenuPath] = useState(pathname);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenuOpen(false);
      menuButtonRef.current?.focus();
    };
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!menuRef.current?.contains(target) && !menuButtonRef.current?.contains(target)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [menuOpen]);
  if (menuPath !== pathname) {
    setMenuPath(pathname);
    setMenuOpen(false);
  }

  const handleLogout = async () => {
    setLoggingOut(true);
    clearExamDrafts();
    clearTheaterDrafts();
    try {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.href = "/login";
    } catch {
      setLoggingOut(false);
    }
  };

  const visibleNav = NAV_ITEMS.filter((item) => !item.adminOnly || me?.is_platform_admin);

  return (
    <header className="app-topnav sticky top-0 z-30 h-16 shrink-0 border-b border-line bg-[color-mix(in_srgb,var(--paper)_94%,transparent)] backdrop-blur-md">
      <div className="relative mx-auto flex h-full max-w-[1440px] items-center gap-2 px-3 sm:gap-4 sm:px-6">
        <Link href="/" className="flex shrink-0 items-center gap-2 text-sm font-semibold text-ink sm:text-[15px] lg:text-lg">
          <span
            aria-hidden="true"
            className="font-kai grid h-8 w-8 place-items-center rounded-[4px] border-[1.5px] border-primary text-[25px] leading-none text-primary"
          >
            学
          </span>
          <span className="font-kai">学习小助手</span>
        </Link>

        <nav aria-label="主导航" className="hidden h-full min-w-0 flex-1 items-center justify-center gap-0.5 overflow-x-auto lg:flex">
          <NavLinks items={visibleNav} pathname={pathname} />
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2">
          <BackgroundMenu />
          {me && (
            <span
              className="hidden max-w-[12rem] truncate text-xs text-muted xl:inline"
              title={`当前登录：${me.id}；${formatQuotaLine(me)}`}
            >
              {me.id}
              <span className="ml-1.5 text-secondary">本月 {formatQuotaLine(me)}</span>
            </span>
          )}
          <Button
            ref={menuButtonRef}
            variant="ghost"
            size="sm"
            className="min-h-11 min-w-11 lg:hidden"
            aria-label={menuOpen ? "收起菜单" : "打开菜单"}
            aria-expanded={menuOpen}
            aria-controls="mobile-navigation"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? "关闭" : "菜单"}
          </Button>
          <Button variant="ghost" size="sm" className="min-h-11" onClick={handleLogout} loading={loggingOut}>
            退出
          </Button>
        </div>
      </div>

      {menuOpen && (
        <div ref={menuRef} id="mobile-navigation" className="absolute inset-x-0 top-16 z-40 rounded-b-xl border-b border-line bg-surface p-3 shadow-lg lg:hidden">
          <nav aria-label="移动端主导航" className="flex flex-col gap-1">
            <NavLinks
              items={visibleNav}
              pathname={pathname}
              stacked
              onNavigate={() => setMenuOpen(false)}
            />
          </nav>
          {me && (
            <p className="mt-3 truncate px-3 text-xs text-muted">
              {me.id} · 本月 {formatQuotaLine(me)}
            </p>
          )}
        </div>
      )}
    </header>
  );
}
