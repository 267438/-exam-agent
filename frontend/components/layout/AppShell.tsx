/**
 * 全局骨架（CHG-032）：顶栏 + 内容区，挂在根 layout 的 body 内。
 *
 * 两种模式（设计文档 §3.2）：
 * - `standard`  首页、错题本、课程列表/新建、对话页——居中容器，文档级滚动；
 * - `immersive` /ai-learning 与 /courses/[id] 两个看板——内容区占满视口剩余高度，
 *   由看板内部自己分配双轴滚动。
 *
 * ★ D17 双轴保护（最关键约束）：immersive 只做「外层占满视口 + 顶栏固定 56px 不参与滚动」，
 * 即 `flex h-screen flex-col` + `<main className="flex min-h-0 flex-1">`。
 * 看板内部的 `aside + main overflow-y-auto` 结构不变，提问侧栏依然常驻
 * （纯 CSS 高度分配，无 fixed/sticky 副作用）。
 *
 * `/login`、`/register` 直接渲染 children：两页是自带全屏容器的居中卡片，
 * 不进骨架，也就不需要挪目录或动路由组。
 *
 * 根 layout 仍是 Server Component（保持 metadata 导出能力），
 * 客户端边界只发生在这一层。
 */

"use client";

import { usePathname } from "next/navigation";

import { AuthProvider } from "./AuthContext";
import TopNav from "./TopNav";

/** 不进骨架的页面（自带全屏容器）。/showcase 是免登录大屏，不挂顶栏与 AuthProvider。 */
const BARE_ROUTES = ["/login", "/register", "/showcase"];

/** immersive 模式：全屏填充的看板页。 */
function isImmersive(pathname: string): boolean {
  if (pathname === "/ai-learning") return true;
  if (/^\/public-courses\/[^/]+\/?$/.test(pathname)) return true;
  // /courses/<数字> 是课程看板；/courses 与 /courses/new 仍是 standard
  return /^\/courses\/\d+\/?$/.test(pathname);
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  if (BARE_ROUTES.includes(pathname)) return <>{children}</>;

  const shell = isImmersive(pathname) ? (
    <div className="flex h-screen flex-col">
      <TopNav />
      {/* min-h-0 让子元素可以真正收缩，正文的 overflow-y-auto 才会生效 */}
      <main className="flex min-h-0 flex-1">{children}</main>
    </div>
  ) : (
    // 半透明白底让全局背景图透出
    <div className="flex min-h-screen flex-col bg-white/55">
      <TopNav />
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">{children}</main>
    </div>
  );

  return <AuthProvider>{shell}</AuthProvider>;
}
