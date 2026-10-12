/**
 * 会话（Cookie + JWT 校验）—— CHG-010
 *
 * 设计约定（方案 §8.3，决策 C）：
 * - Cookie 里放的就是**后端签发的那个 HS256 JWT 原文**，前端不再套第二层加密。
 *   （Next 官方示例的 encrypt/decrypt 是配 jose 另签一层 session 的做法，
 *     那会引入 jose + server-only 两个依赖，与本项目「零新增依赖」冲突。）
 * - 校验用 **node:crypto**，不引入第三方库。
 * - 前端**只验签、不签发**：签发权只属于后端。
 * - 单一写入点：只有 app/api/auth/* 下的 Route Handler 会写/删这个 Cookie。
 *
 * ⚠️ 必须设置 AUTH_SECRET_KEY（与 backend/.env 同值），否则验签无法进行。
 *    取值时优先 AUTH_SECRET_KEY，兼容 SESSION_SECRET（官方文档用的名字）。
 *
 * 该模块只在服务端被引用（proxy.ts / Route Handler / Server Component），
 * 因此无需 server-only 包。
 */

import { createHmac, timingSafeEqual } from "node:crypto";
import { cookies } from "next/headers";

export const SESSION_COOKIE = "session";

/** Cookie 有效期兜底（秒）。运行时优先使用后端响应的 expires_in。 */
export const SESSION_MAX_AGE = 60 * 60 * 24;

/** 30 天上限，防止异常 expires_in 把 Cookie 写成超长存活。 */
const MAX_SESSION_AGE = 60 * 60 * 24 * 30;

/**
 * 把后端 `expires_in` 收敛为合法 Cookie maxAge。
 * 非有限正整数时回退 24 小时，登录/注册共用这一处解析。
 */
export function sessionMaxAgeFromExpiresIn(expiresIn: unknown): number {
  if (typeof expiresIn === "number" && Number.isInteger(expiresIn) && expiresIn > 0 && expiresIn <= MAX_SESSION_AGE) {
    return expiresIn;
  }
  if (typeof expiresIn === "string" && /^\d+$/.test(expiresIn)) {
    const parsed = Number(expiresIn);
    if (parsed > 0 && parsed <= MAX_SESSION_AGE) return parsed;
  }
  return SESSION_MAX_AGE;
}

/** 会话载荷（后端签发的最小信息集）。 */
export interface SessionPayload {
  sub: string;
  exp: number;
  iat?: number;
  jti?: string;
}

function getSecret(): string | null {
  return process.env.AUTH_SECRET_KEY || process.env.SESSION_SECRET || null;
}

/** base64url 解码为 Buffer。 */
function b64urlToBuffer(value: string): Buffer {
  const padding = "=".repeat((4 - (value.length % 4)) % 4);
  return Buffer.from(value.replace(/-/g, "+").replace(/_/g, "/") + padding, "base64");
}

/**
 * 校验 HS256 令牌，成功返回载荷，失败返回 null。
 *
 * 校验顺序与后端 security.py 保持一致：
 *   ① 结构三段 → ② **先验签名** → ③ 再校验 alg 白名单 → ④ 最后校验 exp
 * 顺序不可颠倒：先确认「是我们签的」，再信任头部内容，
 * 否则攻击者可用 `alg: none` 绕过验签。
 */
export function verifySessionToken(token: string | undefined | null): SessionPayload | null {
  if (!token) return null;
  const secret = getSecret();
  if (!secret) return null;

  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const [headerB64, payloadB64, signatureB64] = parts;

  // ① 先验签名（常量时间比较）
  let provided: Buffer;
  try {
    provided = b64urlToBuffer(signatureB64);
  } catch {
    return null;
  }
  const expected = createHmac("sha256", secret)
    .update(`${headerB64}.${payloadB64}`)
    .digest();
  if (provided.length !== expected.length || !timingSafeEqual(provided, expected)) {
    return null;
  }

  // ② 验签通过后才信任头部
  let header: unknown;
  let payload: unknown;
  try {
    header = JSON.parse(b64urlToBuffer(headerB64).toString("utf8"));
    payload = JSON.parse(b64urlToBuffer(payloadB64).toString("utf8"));
  } catch {
    return null;
  }
  if (
    typeof header !== "object" ||
    header === null ||
    (header as { alg?: string }).alg !== "HS256"
  ) {
    // 显式拒绝 alg=none 与任何非预期算法
    return null;
  }
  if (typeof payload !== "object" || payload === null) return null;

  // ③ 时效与主体
  const data = payload as SessionPayload;
  if (typeof data.exp !== "number" || data.exp < Math.floor(Date.now() / 1000)) return null;
  if (!data.sub || typeof data.sub !== "string") return null;

  return data;
}

/** 读取当前会话令牌（原始 JWT），无则返回 undefined。 */
export async function getSessionToken(): Promise<string | undefined> {
  const store = await cookies();
  return store.get(SESSION_COOKIE)?.value;
}

/** 读取并校验当前会话，未登录/失效返回 null。 */
export async function getSession(): Promise<SessionPayload | null> {
  return verifySessionToken(await getSessionToken());
}

/**
 * 是否给 Cookie 加 `Secure` 标记。
 *
 * 默认跟随 NODE_ENV（生产=true）。但 nginx/自建部署常见「生产构建 + 内网 http」
 * 的组合，此时 `secure=true` 会让浏览器**根本不会回传 Cookie**，
 * 表现为「登录看似成功、跳转后又变未登录」，且日志无任何报错——极难排查。
 *
 * 因此提供显式开关兜底：内网 http 部署时设 `SESSION_COOKIE_SECURE=false`。
 */
function isSecureCookie(): boolean {
  const override = process.env.SESSION_COOKIE_SECURE;
  if (override === "false" || override === "0") return false;
  if (override === "true" || override === "1") return true;
  return process.env.NODE_ENV === "production";
}

/**
 * 写入会话 Cookie（★ 全项目唯一的 Cookie 写入点）。
 *
 * httpOnly：JS 读不到，防 XSS 窃取；生产环境加 secure。
 * 本地 http 开发必须让 secure=false，否则 Cookie 不会生效
 * （表现为「登录看似成功但仍未登录」）。
 */
export async function createSession(token: string, expiresIn?: unknown): Promise<void> {
  const store = await cookies();
  store.set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: isSecureCookie(),
    sameSite: "lax",
    path: "/",
    maxAge: sessionMaxAgeFromExpiresIn(expiresIn),
  });
}

/** 删除会话 Cookie（登出）。 */
export async function deleteSession(): Promise<void> {
  const store = await cookies();
  store.delete(SESSION_COOKIE);
}
