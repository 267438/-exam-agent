/**
 * 全局顶栏（CHG-032 / CHG-033 / CHG-036）—— AppShell 的顶栏本体。
 *
 * 结构：左 Logo / 中主导航（含管理员「用户管理」）/ 右用户区（额度 + 用户名 + 退出）。
 * 窄屏把导航收进汉堡菜单，避免顶栏把「退出」挤出视口。
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import Button from "@/components/ui/Button";
import { cn } from "@/components/ui/cn";
import { formatQuotaLine } from "@/lib/quota";

import { useAuth } from "./AuthContext";
import BackgroundMenu from "./BackgroundMenu";
import { clearExamDrafts } from "@/lib/examDrafts";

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
  { href: "/chat", label: "智能对话", isActive: (p) => p.startsWith("/chat") },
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
              "rounded-md px-3 text-sm whitespace-nowrap transition-colors",
              stacked ? "block py-1.5" : "relative flex h-full shrink-0 items-center",
              active
                ? stacked
                  ? "bg-primary-subtle font-medium text-primary"
                  : "font-semibold text-ink after:absolute after:inset-x-3 after:-bottom-px after:h-0.5 after:bg-primary"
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
  if (menuPath !== pathname) {
    setMenuPath(pathname);
    setMenuOpen(false);
  }

  const handleLogout = async () => {
    setLoggingOut(true);
    clearExamDrafts();
    try {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.href = "/login";
    } catch {
      setLoggingOut(false);
    }
  };

  const visibleNav = NAV_ITEMS.filter((item) => !item.adminOnly || me?.is_platform_admin);

  return (
    <header className="sticky top-0 z-30 h-14 shrink-0 border-b border-line bg-[color-mix(in_srgb,var(--paper)_86%,transparent)] backdrop-blur-md">
      <div className="relative flex h-full items-center gap-2 px-4 sm:gap-4 sm:px-6">
        <Link href="/" className="flex shrink-0 items-center gap-2 text-[15px] font-semibold text-ink">
          <span
            aria-hidden="true"
            className="font-kai grid h-[26px] w-[26px] place-items-center rounded-[5px] bg-seal text-[17px] leading-none text-white"
          >
            学
          </span>
          学习小助手
        </Link>

        <nav className="hidden h-full min-w-0 flex-1 items-center gap-1 overflow-x-auto md:flex">
          <NavLinks items={visibleNav} pathname={pathname} />
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2">
          <BackgroundMenu />
          {me && (
            <span
              className="hidden max-w-[14rem] truncate text-xs text-muted sm:inline"
              title={`当前登录：${me.id}；${formatQuotaLine(me)}`}
            >
              {me.id}
              <span className="ml-1.5 text-secondary">本月 {formatQuotaLine(me)}</span>
            </span>
          )}
          <Button
            variant="ghost"
            size="sm"
            className="md:hidden"
            aria-label={menuOpen ? "收起菜单" : "打开菜单"}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? "关闭" : "菜单"}
          </Button>
          <Button variant="ghost" size="sm" onClick={handleLogout} loading={loggingOut}>
            退出
          </Button>
        </div>
      </div>

      {menuOpen && (
        <div className="absolute inset-x-0 top-14 z-40 border-b border-line bg-white/95 p-3 shadow-sm md:hidden">
          <nav className="flex flex-col gap-1">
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
