/** 当前用户（含额度快照，CHG-033）。管理员额度为 null 表示不限量。 */
export type MeUser = {
  id: string;
  display_name: string;
  is_platform_admin: boolean;
  monthly_token_quota: number | null;
  token_used_month: number;
  token_remaining: number | null;
  usage_month: string;
};

export type AdminUserItem = MeUser & {
  is_active: boolean;
  last_login_at: string | null;
  created_at: string | null;
};

export type UsageEventItem = {
  id: number;
  created_at: string | null;
  model: string;
  purpose: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
};
