/**
 * BFF：代理后端 `/api/auth/me` —— CHG-010
 *
 * 供客户端组件回显当前用户名（如看板侧栏的「👤 用户名 / 登出」）。
 * 未登录返回 401，由前端自行处理（proxy.ts 亦会兜底重定向）。
 */

import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

import { SESSION_COOKIE } from "@/app/lib/session";
import { BACKEND_URL, jsonError } from "@/app/api/_lib/backend";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!token) {
    return jsonError(401, "未登录");
  }

  try {
    const res = await fetch(`${BACKEND_URL}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    const data = await res.json().catch(() => ({ detail: "后端返回非 JSON" }));
    return NextResponse.json(data, { status: res.status });
  } catch (error) {
    console.error("[auth/me] 后端不可达:", error);
    return jsonError(502, "无法连接后端服务");
  }
}
