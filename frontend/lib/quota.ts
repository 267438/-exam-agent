import type { MeUser } from "@/types/auth";

/** 把 token 数缩成中文可读（10000 → 1万）。 */
export function formatTokens(n: number): string {
  if (n >= 10_000) {
    const wan = n / 10_000;
    const text = Number.isInteger(wan) ? String(wan) : wan.toFixed(1).replace(/\.0$/, "");
    return `${text}万`;
  }
  return n.toLocaleString("zh-CN");
}

/** 顶栏 / 首页用的额度摘要。 */
export function formatQuotaLine(me: Pick<MeUser, "is_platform_admin" | "monthly_token_quota" | "token_used_month">): string {
  if (me.is_platform_admin || me.monthly_token_quota == null) return "不限量";
  return `${formatTokens(me.token_used_month)} / ${formatTokens(me.monthly_token_quota)}`;
}
