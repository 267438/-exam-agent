/**
 * BFF 注册：转发到后端 → 把令牌写入 httpOnly Cookie —— CHG-010
 *
 * 与 login 同样遵循「唯一 Cookie 写入路径」的约定（方案决策 C）。
 */

import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

import { createSession } from "@/app/lib/session";
import { BACKEND_URL, jsonError } from "@/app/api/_lib/backend";

export async function POST(request: NextRequest) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return jsonError(400, "请求体不是合法 JSON");
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${BACKEND_URL}/api/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
  } catch (error) {
    console.error("[auth/register] 后端不可达:", error);
    return jsonError(502, "无法连接后端服务");
  }

  const data = await upstream.json().catch(() => ({ detail: "后端返回非 JSON" }));

  if (!upstream.ok) {
    // 透传 409（用户名占用）/ 422（密码强度）/ 403（关闭注册）
    return NextResponse.json(data, { status: upstream.status });
  }

  const token = (data as { token?: string }).token;
  if (!token) {
    return jsonError(502, "后端未返回令牌");
  }

  await createSession(token, (data as { expires_in?: unknown }).expires_in);
  return NextResponse.json({ ok: true, user: (data as { user?: unknown }).user });
}
