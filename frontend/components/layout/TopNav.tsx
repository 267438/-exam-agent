/**
 * 全局顶栏（CHG-032）—— AppShell 的顶栏本体，独立成文件便于单独复用与阅读。
 *
 * 结构（设计文档 §3.3）：左 Logo / 中主导航（usePathname 高亮）/ 右用户区。
 * 高度固定 `h-14`（56px），sticky 顶部 + 底部细边框，白底。
 *
 * 用户区按文档要求**平铺**「用户名 + 退出按钮」，不做下拉菜单。
 * 退出逻辑与既有 LogoutButton 相同（POST /api/auth/logout 后跳登录页），
 * 在这里内联实现是因为顶栏需要按钮原语的 loading 态。
 *
 * 只在已登录页面渲染（/login、/register 由 AppShell 直接放行 children）。
 */

"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import Button from "@/components/ui/Button";
import { cn } from "@/components/ui/cn";

/** 主导航项；`isActive` 决定当前路径是否命中该项。 */
const NAV_ITEMS = [
  { href: "/", label: "首页", isActive: (p: string) => p === "/" },
  { href: "/ai-learning", label: "大模型学习", isActive: (p: string) => p.startsWith("/ai-learning") },
  { href: "/courses", label: "自定义课程", isActive: (p: string) => p.startsWith("/courses") },
  { href: "/review", label: "错题本", isActive: (p: string) => p.startsWith("/review") },
  { href: "/chat", label: "智能对话", isActive: (p: string) => p.startsWith("/chat") },
];

export default function TopNav() {
  const pathname = usePathname();
  const [username, setUsername] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);

  // 服务端已鉴权，这里只是回显用户名
  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/me")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data?.id) setUsername(String(data.id));
      })
      .catch(() => {
        /* 未登录时由 proxy.ts 兜底重定向，这里静默即可 */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.href = "/login";
    } catch {
      setLoggingOut(false);
    }
  };

  return (
    <header className="sticky top-0 z-30 h-14 shrink-0 border-b border-line bg-surface">
      <div className="flex h-full items-center gap-4 px-4 sm:px-6">
        {/* 左：Logo */}
        <Link href="/" className="shrink-0 text-base font-semibold text-ink">
          考公智能体
        </Link>

        {/* 中：主导航。窄屏下横向滚动，避免挤坏用户区 */}
        <nav className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const active = item.isActive(pathname);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "shrink-0 rounded-md px-3 py-1.5 text-sm whitespace-nowrap transition-colors",
                  active
                    ? "bg-primary-subtle font-medium text-primary"
                    : "text-secondary hover:bg-hover",
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        {/* 右：用户名 + 退出（平铺，不做下拉） */}
        <div className="flex shrink-0 items-center gap-2">
          {username && (
            <span
              className="hidden max-w-[10rem] truncate text-xs text-muted sm:inline"
              title={`当前登录用户：${username}`}
            >
              👤 {username}
            </span>
          )}
          <Button variant="ghost" size="sm" onClick={handleLogout} loading={loggingOut}>
            退出
          </Button>
        </div>
      </div>
    </header>
  );
}
