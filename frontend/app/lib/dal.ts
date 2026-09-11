/**
 * 数据访问层（DAL）—— CHG-010
 *
 * 职责：把「当前用户是谁」这件事收敛到一处，供 Server Component / Route Handler 使用。
 * 用 React 的 `cache()` 记忆化，避免一次渲染里重复校验。
 *
 * 为什么不放在 layout.tsx 里检查：
 * Next 官方明确提示 layout 在 Partial Rendering 下**不会随每次导航重新渲染**，
 * 因此鉴权必须靠近数据源。（Next.js 16 特性，见 next/dist/docs 的 authentication 指南。）
 *
 * ⚠️ 刻意**不引入 `server-only` 包**（官方示例用到它）：本项目要求零新增依赖。
 * 运行边界由「只被 proxy.ts / Route Handler / Server Component 引用」保证——
 * 客户端组件不从本文件导入即可（`app/lib/session.ts` 用的是 `next/headers`，
 * 一旦被客户端导入会立即报错，天然形成护栏）。
 */

import { cache } from "react";
import { redirect } from "next/navigation";

import { getSession, getSessionToken, type SessionPayload } from "./session";

/** 校验会话；未登录时跳转登录页。 */
export const verifySession = cache(async (): Promise<SessionPayload> => {
  const session = await getSession();
  if (!session) {
    redirect("/login");
  }
  return session;
});

/** 取当前用户名（未登录返回 null，不跳转）。 */
export const getCurrentUser = cache(async (): Promise<string | null> => {
  const session = await getSession();
  return session?.sub ?? null;
});

/** 取当前用户的 Bearer 令牌（供服务端直连后端时使用）。 */
export const getCurrentToken = cache(async (): Promise<string | null> => {
  return (await getSessionToken()) ?? null;
});
