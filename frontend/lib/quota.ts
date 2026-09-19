import type { MeUser } from "@/types/auth";

/**
 * 把 token 折成「还能生成几讲」的分母。
 * 必须与 ``backend/app/core/usage_context.py`` 的 ``TOKENS_PER_LESSON`` 同值。
 */
export const TOKENS_PER_LESSON = 15_000;

/** 把 token 数缩成中文可读（10000 → 1万）。 */
export function formatTokens(n: number): string {
  if (n >= 10_000) {
    const wan = n / 10_000;
    const text = Number.isInteger(wan) ? String(wan) : wan.toFixed(1).replace(/\.0$/, "");
    return `${text}万`;
  }
  return n.toLocaleString("zh-CN");
}

export function approxLessonsRemaining(quota: number, used: number): number {
  const remaining = Math.max(0, quota - used);
  return Math.floor(remaining / TOKENS_PER_LESSON);
}

/** 管理员对账：仍显示 token。 */
export function formatQuotaTokensLine(
  me: Pick<MeUser, "is_platform_admin" | "monthly_token_quota" | "token_used_month">,
): string {
  if (me.is_platform_admin || me.monthly_token_quota == null) return "不限量";
  return `${formatTokens(me.token_used_month)} / ${formatTokens(me.monthly_token_quota)}`;
}

/** 顶栏 / 首页：用户看见的是讲数，不是 token。 */
export function formatQuotaLine(
  me: Pick<MeUser, "is_platform_admin" | "monthly_token_quota" | "token_used_month">,
): string {
  if (me.is_platform_admin || me.monthly_token_quota == null) return "不限量";
  const n = approxLessonsRemaining(me.monthly_token_quota, me.token_used_month);
  if (n <= 0) return "额度不足一讲";
  return `大约还能生成 ${n} 讲`;
}
