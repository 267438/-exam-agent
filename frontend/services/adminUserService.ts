/**
 * 管理员用户与额度 —— CHG-033
 */

import { requestJson } from "./http";
import type { AdminUserItem, UsageEventItem } from "@/types/auth";

export function listAdminUsers(): Promise<{ items: AdminUserItem[]; total: number }> {
  return requestJson("admin/users", { fallbackMessage: "加载用户列表失败" });
}

export function createAdminUser(body: {
  username: string;
  password: string;
  display_name?: string;
  monthly_token_quota?: number;
}): Promise<AdminUserItem> {
  return requestJson("admin/users", {
    method: "POST",
    body,
    fallbackMessage: "开通账号失败",
  });
}

export function patchAdminUser(
  userId: string,
  body: {
    display_name?: string;
    is_active?: boolean;
    monthly_token_quota?: number;
    password?: string;
  },
): Promise<AdminUserItem> {
  return requestJson(`admin/users/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    body,
    fallbackMessage: "更新账号失败",
  });
}

export function listUserUsage(
  userId: string,
): Promise<{ items: UsageEventItem[]; total: number }> {
  return requestJson(`admin/users/${encodeURIComponent(userId)}/usage`, {
    fallbackMessage: "加载用量失败",
  });
}
