/**
 * BFF 登出：删除 httpOnly Cookie —— CHG-010
 *
 * 说明：后端令牌是无状态的，服务端无法真正吊销；
 * 真正的登出动作就是**删掉浏览器上的 Cookie**。
 * 这里同时尽力通知后端留一条审计日志（失败不影响登出）。
 */

import { NextResponse } from "next/server";

import { deleteSession, getSessionToken } from "@/app/lib/session";
import { BACKEND_URL } from "@/app/api/_lib/backend";

export async function POST() {
  const token = await getSessionToken();

  if (token) {
    try {
      await fetch(`${BACKEND_URL}/api/auth/logout`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      });
    } catch (error) {
      // 后端不可达不应阻塞登出
      console.warn("[auth/logout] 通知后端失败（忽略）:", error);
    }
  }

  await deleteSession();
  return NextResponse.json({ ok: true });
}
