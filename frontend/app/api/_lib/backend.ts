/**
 * BFF：后端地址与通用代理工具 —— CHG-010
 *
 * 浏览器不再直连 FastAPI，所有业务请求都走同源 `/api/proxy/*`，
 * 由本模块拼出后端上游地址。
 */

import { NextResponse } from "next/server";

/**
 * 后端基地址。
 *
 * 优先 BACKEND_URL（服务端专用，不给浏览器看）；
 * 退回 NEXT_PUBLIC_API_URL 以兼容既有部署配置。
 */
export const BACKEND_URL =
  process.env.BACKEND_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/**
 * 允许经代理转发的**首段路径白名单**。
 *
 * ★ 必须白名单：否则 `/api/proxy/*` 会变成开放转发器，
 * 攻击者可以借它访问后端任意路径（包括 /api/auth/*），
 * 绕过前端的会话约定。
 */
export const ALLOWED_PREFIXES = [
  "exam",
  "theater",
  "ai-learning",
  "custom-courses",
  "chat",
  "review",
  "plan",
  "profile",
  "admin",
  // 首页今日待办只读聚合（CHG-037）
  "today",
] as const;

/** 判断路径首段是否在白名单内。 */
export function isAllowedPath(segments: string[]): boolean {
  if (!segments.length) return false;
  return (ALLOWED_PREFIXES as readonly string[]).includes(segments[0]);
}

/**
 * 构造后端上游 URL。
 *
 * ★ 必须补回 `/api` 前缀：前端同源地址是
 * `/api/proxy/ai-learning/progress`，去掉 `/api/proxy` 后剩 `ai-learning/progress`，
 * 而后端真实路径是 `/api/ai-learning/progress`。漏掉会整批 404。
 */
export function buildUpstreamUrl(segments: string[], search: string): string {
  const base = BACKEND_URL.replace(/\/+$/, "");
  const path = segments.map(encodeURIComponent).join("/");
  return `${base}/api/${path}${search}`;
}

/** 统一 JSON 错误响应。 */
export function jsonError(status: number, detail: string): NextResponse {
  return NextResponse.json({ detail }, { status });
}
