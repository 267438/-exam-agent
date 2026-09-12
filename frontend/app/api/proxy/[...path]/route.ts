/**
 * 统一 BFF 代理 —— CHG-010
 *
 * 浏览器 → 同源 `/api/proxy/<path>` → 本处理器读 httpOnly Cookie
 *        → 附 `Authorization: Bearer <token>` → 转发到后端。
 *
 * 关键约束：
 * 1. **路径白名单**（`isAllowedPath`）：只放行 ai-learning / custom-courses /
 *    chat / review / plan / profile / material，绝不做开放转发器。
 * 2. **补回 `/api` 前缀**（`buildUpstreamUrl`）：漏掉会整批 404。
 * 3. **SSE 原样透传**：直接把后端的 ReadableStream 作为响应体返回，
 *    绝不 `await res.text()`（那会等流结束才回包，流式体验全失）。
 * 4. **不把 Authorization / Cookie 写进日志**（避免令牌泄漏到日志系统）。
 * 5. 未登录返回 **401**（不是 302）——否则 fetch/SSE 会收到 HTML 登录页。
 */

import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

import { SESSION_COOKIE } from "@/app/lib/session";
import { buildUpstreamUrl, isAllowedPath, jsonError } from "@/app/api/_lib/backend";

// 代理路由不得被静态化或缓存
export const dynamic = "force-dynamic";

/** 只透传这些上游响应头。 */
const PASS_THROUGH_HEADERS = [
  "content-type",
  "cache-control",
  "x-accel-buffering",
  "retry-after",
];

async function handle(request: NextRequest, segments: string[]): Promise<Response> {
  if (!isAllowedPath(segments)) {
    return jsonError(404, "不支持的代理路径");
  }

  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!token) {
    return jsonError(401, "未登录");
  }

  const upstream = buildUpstreamUrl(segments, request.nextUrl.search);

  // 只转发安全的请求头（不透传 cookie / host 等）
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  headers.set("Authorization", `Bearer ${token}`);

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";

  // 自定义课程「取讲义」是同步生成，可能耗时 10–40s，单独放宽到 90s。
  // 路径形如 /api/proxy/custom-courses/{id}/lessons/{day} → segments[2] === "lessons"。
  // ⚠️ 其余请求**保持原样不设超时**（SSE 等长连接不能被全局 Abort 掐断）。
  const isLessonGet =
    method === "GET" &&
    segments[0] === "custom-courses" &&
    segments[2] === "lessons";

  let upstreamResponse: Response;
  try {
    upstreamResponse = await fetch(upstream, {
      method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      // SSE 场景需要流式读取
      redirect: "manual",
      signal: isLessonGet ? AbortSignal.timeout(90_000) : undefined,
    });
  } catch (error) {
    // ★ 只记录错误本身，不记录请求头（其中含 Bearer 令牌）
    console.error(`[proxy] 上游请求失败 method=${method} path=${segments.join("/")}:`, error);
    return jsonError(502, "无法连接后端服务");
  }

  // 组装响应头
  const responseHeaders = new Headers();
  for (const name of PASS_THROUGH_HEADERS) {
    const value = upstreamResponse.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }

  const isStream = (upstreamResponse.headers.get("content-type") || "").includes(
    "text/event-stream",
  );
  if (isStream) {
    // SSE 必须显式声明不可缓冲，否则中间层会攒够一批才吐出
    responseHeaders.set("Cache-Control", "no-cache");
    responseHeaders.set("X-Accel-Buffering", "no");
    // ★ 直接把 ReadableStream 交给浏览器，不做任何读取/复制
    return new Response(upstreamResponse.body, {
      status: upstreamResponse.status,
      headers: responseHeaders,
    });
  }

  const buffer = await upstreamResponse.arrayBuffer();
  return new Response(buffer, {
    status: upstreamResponse.status,
    headers: responseHeaders,
  });
}

type RouteContext = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  return handle(request, path ?? []);
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  return handle(request, path ?? []);
}

export async function PUT(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  return handle(request, path ?? []);
}

export async function PATCH(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  return handle(request, path ?? []);
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  return handle(request, path ?? []);
}
