/**
 * BFF：代理后端公开的认证配置 —— CHG-010
 *
 * 前端据此决定是否展示「注册」入口（后端可用 REGISTRATION_OPEN 关闭自助注册）。
 *
 * 注意：不把 auth 加进 `/api/proxy` 的白名单——
 * 那条链路的约定是「必须已登录」，而注册/登录本身不能要求已登录。
 */

import { NextResponse } from "next/server";

import { BACKEND_URL } from "@/app/api/_lib/backend";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const res = await fetch(`${BACKEND_URL}/api/auth/config`, { cache: "no-store" });
    if (!res.ok) {
      return NextResponse.json({ registration_open: true, min_password_length: 8 });
    }
    return NextResponse.json(await res.json());
  } catch {
    // 后端未就绪时给一个保守默认值，避免登录页整体不可用
    return NextResponse.json({ registration_open: true, min_password_length: 8 });
  }
}
