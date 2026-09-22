/**
 * BFF 登录：转发到后端 → 把令牌写入 httpOnly Cookie —— CHG-010
 *
 * ★ 这是全项目**唯一**的 Cookie 写入路径（方案决策 C）。
 * 刻意不使用 Server Action：两条路都能写 Cookie 时，
 * Cookie 属性、错误格式极易分叉。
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
    upstream = await fetch(`${BACKEND_URL}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
  } catch (error) {
    console.error("[auth/login] 后端不可达:", error);
    return jsonError(502, "无法连接后端服务");
  }

  const data = await upstream.json().catch(() => ({ detail: "后端返回非 JSON" }));

  if (!upstream.ok) {
    // 透传后端的状态码与中文文案（含 401 与 429 限流）
    return NextResponse.json(data, { status: upstream.status });
  }

  const token = (data as { token?: string }).token;
  if (!token) {
    return jsonError(502, "后端未返回令牌");
  }

  // 写 httpOnly Cookie（JS 读不到）；maxAge 跟随后端 expires_in
  await createSession(token, (data as { expires_in?: unknown }).expires_in);

  // ★ 绝不把 token 回给浏览器
  return NextResponse.json({ ok: true, user: (data as { user?: unknown }).user });
}
