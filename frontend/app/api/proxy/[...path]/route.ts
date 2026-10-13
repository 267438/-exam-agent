/**
 * 统一 BFF 代理 —— CHG-010
 *
 * 浏览器 → 同源 `/api/proxy/<path>` → 本处理器读 httpOnly Cookie
 *        → 附 `Authorization: Bearer <token>` → 转发到后端。
 *
 * 关键约束：
 * 1. **路径白名单**（`isAllowedPath`）：只放行 ai-learning / custom-courses /
 *    chat / review / plan / profile / admin / today / exam / theater，
 *    绝不做开放转发器（权威清单见 `app/api/_lib/backend.ts` 的 ALLOWED_PREFIXES）。
 * 2. **补回 `/api` 前缀**（`buildUpstreamUrl`）：漏掉会整批 404。
 * 3. **SSE 原样透传**：直接把后端的 ReadableStream 作为响应体返回，
 *    绝不 `await res.text()`（那会等流结束才回包，流式体验全失）。
 * 4. **不把 Authorization / Cookie 写进日志**（避免令牌泄漏到日志系统）。
 * 5. 未登录返回 **401**（不是 302）——否则 fetch/SSE 会收到 HTML 登录页。
 */

import type { NextRequest } from "next/server";

import { SESSION_COOKIE } from "@/app/lib/session";
import { buildUpstreamUrl, isAllowedPath, jsonError } from "@/app/api/_lib/backend";
import { slashRedirect } from "@/lib/upstreamRedirect";

// 代理路由不得被静态化或缓存
export const dynamic = "force-dynamic";

/** 只透传这些上游响应头。 */
const PASS_THROUGH_HEADERS = [
  "content-type",
  "cache-control",
  "x-accel-buffering",
  "retry-after",
];

/**
 * AI 审查（CHG-026）的超时上限（毫秒）。
 *
 * ★ 必须与后端 `generation_review_service.REVIEW_TIMEOUT_MS` 及前端
 * `services/*.REVIEW_TIMEOUT_MS` **同值**：后端最多两次 LLM 调用
 * （JSON 模式一次 + 条件降级一次，每次 read 120s），给出 300s 覆盖网络与解析余量。
 * 该值经 2026-09-16 实测标定（GLM-5.3-Flash 单次 p100 ≈ 60.5s，原 150s 不够用）。
 */
const REVIEW_TIMEOUT_MS = 300_000;

/**
 * 按审查意见修订（主模型完整生成）的超时上限（毫秒）。
 * 与前端 services 的 REVISE_TIMEOUT_MS / 生成级超时同值（300s）。
 */
const REVISE_TIMEOUT_MS = 300_000;

/**
 * 判断是否为「生成内容 AI 审查」的三个 POST。
 *
 * ★ 必须**精确**匹配，禁止 `segments.includes("review")` / `startsWith("review")`：
 * 错题 `POST /review/analyze`、间隔复习 `ai-learning/review/{id}/complete`
 * 都不是本功能，误命中会把它们也塞进 150s 超时（甚至掩盖住真正的卡死）。
 * 写法对齐既有的 `isLessonGet`。
 */
function isGenerationReviewPost(method: string, segments: string[]): boolean {
  if (method !== "POST") return false;
  // /custom-courses/{id}/review-outline
  if (segments[0] === "custom-courses" && segments[2] === "review-outline") {
    return true;
  }
  // /custom-courses/{id}/lessons/{day}/review
  if (
    segments[0] === "custom-courses" &&
    segments[2] === "lessons" &&
    segments[4] === "review"
  ) {
    return true;
  }
  // /ai-learning/day-content/{day}/review
  if (
    segments[0] === "ai-learning" &&
    segments[1] === "day-content" &&
    segments[3] === "review"
  ) {
    return true;
  }
  return false;
}

/**
 * 判断是否为「按审查意见修订」的三个 POST。
 *
 * 修订是主模型的完整生成调用（同「重新生成」量级），走生成级超时。
 * ★ 必须**精确**匹配三条路径（segments 逐位判断），理由同 isGenerationReviewPost。
 */
function isGenerationRevisePost(method: string, segments: string[]): boolean {
  if (method !== "POST") return false;
  // /custom-courses/{id}/revise-outline
  if (segments[0] === "custom-courses" && segments[2] === "revise-outline") {
    return true;
  }
  // /custom-courses/{id}/lessons/{day}/revise
  if (
    segments[0] === "custom-courses" &&
    segments[2] === "lessons" &&
    segments[4] === "revise"
  ) {
    return true;
  }
  // /custom-courses/{id}/lessons/{day}/regenerate（整单重写，与修订同级耗时）
  if (
    segments[0] === "custom-courses" &&
    segments[2] === "lessons" &&
    segments[4] === "regenerate"
  ) {
    return true;
  }
  // /ai-learning/day-content/{day}/revise
  if (
    segments[0] === "ai-learning" &&
    segments[1] === "day-content" &&
    segments[3] === "revise"
  ) {
    return true;
  }
  return false;
}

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

  // 其余请求保持原样不设超时（SSE 等长连接不能被全局 Abort 掐断）。
  const isReviewPost = isGenerationReviewPost(method, segments);

  // 按审查意见修订：主模型的完整生成调用（同「重新生成」量级），同样需要放宽超时
  const isRevisePost = isGenerationRevisePost(method, segments);

  let upstreamResponse: Response;
  try {
    const options: RequestInit = {
      method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      // SSE 场景需要流式读取
      redirect: "manual",
      signal: isRevisePost
        ? AbortSignal.timeout(REVISE_TIMEOUT_MS)
        : isReviewPost
          ? AbortSignal.timeout(REVIEW_TIMEOUT_MS)
          : undefined,
    };
    upstreamResponse = await fetch(upstream, options);
    // FastAPI may canonicalize /profile to /profile/. Keep the browser on
    // the BFF and replay only this exact same-origin slash adjustment once.
    const destination = slashRedirect(upstream, upstreamResponse.status,
      upstreamResponse.headers.get("location"));
    if (destination) {
      await upstreamResponse.arrayBuffer();
      upstreamResponse = await fetch(destination, options);
    }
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
