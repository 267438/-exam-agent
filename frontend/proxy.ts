/**
 * Proxy（Next.js 16 的 middleware 替代者）—— CHG-010
 *
 * 只做**乐观检查**：读 Cookie 验签，未登录就跳到 /login。
 * 真正的安全防线在后端每个接口的 `Depends(get_current_user)`，
 * 以及 BFF 代理；Proxy 不能作为唯一防线（Next 官方明确）。
 *
 * ★ 两个必须遵守的约束（方案 §8.4）：
 *
 * 1. **必须配 matcher**。不配的话 Proxy 会在**每个请求**上运行，
 *    包括 /login、/api/auth、/_next/static 与图片——
 *    结果是访问 /login 时因「无 Cookie」又被 302 回 /login，形成**重定向死循环**。
 *
 * 2. **BFF 代理路径不在本文件里做 302**（已被 matcher 排除）。
 *    若在这里跳转，fetch/SSE 会收到 HTML 登录页，前端解析 JSON 时报错难排查；
 *    正确做法是让 BFF 返回 **401**，由前端决定跳转。
 *
 * 注意：Next.js 16 中 `middleware` 文件约定已废弃并改名为 `proxy`。
 */

import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

import { SESSION_COOKIE, verifySessionToken } from "./app/lib/session";

/** 无需登录即可访问的页面。 */
const PUBLIC_PATHS = ["/login", "/register", "/showcase"];

/**
 * 已登录时要跳回首页的页面（只有登录与注册）。
 * ★ 与 PUBLIC_PATHS 分开：/showcase 是免登录的大屏展示页，
 * 已登录的运营/调试人员打开它不应被跳走。
 */
const AUTH_PAGES = ["/login", "/register"];

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  const session = verifySessionToken(token);
  const isPublic = PUBLIC_PATHS.some(
    (path) => pathname === path || pathname.startsWith(`${path}/`),
  );

  // 未登录访问受保护页面 → 去登录页（带上原地址，登录后可回跳）
  if (!session && !isPublic) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("next", pathname);
    return NextResponse.redirect(loginUrl);
  }

  // 已登录还去登录/注册页 → 直接进首页
  if (session && AUTH_PAGES.some((path) => pathname === path || pathname.startsWith(`${path}/`))) {
    return NextResponse.redirect(new URL("/", request.url));
  }

  return NextResponse.next();
}

export const config = {
  /**
   * 只拦页面路由，排除：
   * - login / register（否则死循环）
   * - api（含 /api/auth 与 /api/proxy：由它们自己返回 401，不做 302）
   * - _next/static、_next/image、favicon 与常见静态文件（避免每次请求图片都验签）
   */
  matcher: [
    "/((?!login|register|api|_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|svg|ico|gif|webp|css|js|txt|xml)$).*)",
  ],
};
