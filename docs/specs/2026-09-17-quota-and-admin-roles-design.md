# 用户 Token 额度与两级角色菜单（设计文档）

- **日期**：2026-09-17
- **状态**：已与用户确认后实施
- **范围**：后端用量记账 / 超额拦截、管理员用户与额度 API、前端顶栏菜单与 `/admin/users`

## 一、已确认决策

| 决策点 | 结论 |
|---|---|
| 角色模型 | 两级硬编码：普通用户 / 管理员（沿用 `users.is_platform_admin`）。无角色表、无菜单表 |
| 额度单位 | `prompt_tokens + completion_tokens` 总 token |
| 额度池 | 主模型与审查模型共用一个池 |
| 周期 | Asia/Shanghai 自然月；读到跨月则在同一事务把 `token_used_month` 置 0 |
| 默认额度 | 新用户 100 万 token/月；管理员不限量（`monthly_token_quota IS NULL` 或 `is_platform_admin`） |
| 超额 | 调用前 `used >= quota` → HTTP 429；进行中的一次调用允许记完后略超 |
| 管理端 | 用户列表、代开账号、改月额度、停用、重置密码；不能经 API 提权 |
| 提权 | 仅 CLI `python -m scripts.set_admin` |
| 普通用户 | 顶栏与首页可见本月已用 / 剩余 |

与 CHG-010「不做 RBAC」不冲突：仍无动态权限矩阵，只是把门控接到已有的 `is_platform_admin`。

## 二、数据模型

`users` 新增三列（部署必须 `python -m scripts.sync_schema`）：

- `monthly_token_quota`：整数，默认 `1000000`；`NULL` = 不限量
- `token_used_month`：本月已用，默认 `0`
- `token_usage_month`：`YYYY-MM`，空则首次检查时写入当月

新表 `llm_usage_event`（`create_all` 可建）：`id` / `user_id` / `created_at` / `model` / `purpose` / `prompt_tokens` / `completion_tokens` / `total_tokens`。

`purpose` 取值：`chat` / `ask` / `generate` / `revise` / `review` / `grade` / `plan` / `pregen` / `lesson` / `analyze`。

## 三、拦截架构

Agent 不碰数据库。`LLMService` 仍只调上游；用量通过 `usage_scope(user_id, purpose)` ContextVar 钩子：

1. 调用前 `assert_quota`（自己开短会话，兼容 SSE 生成器与 BackgroundTasks）
2. 调用后解析 `response.usage`；流式请求带 `stream_options.include_usage=true` 并读末包
3. 无钩子（脚本 / 未包 scope 的单测）行为与改造前一致
4. 上游未返回 usage → 打警告、不扣额度

后台预生成额度不足则跳过并记日志，不让小测提交失败。

状态机保护：真正翻成 `generating` 之前再 assert 一次，避免额度不足把生成记录打成 `failed`。

## 四、API

- `GET /api/auth/me` 扩展：`monthly_token_quota` / `token_used_month` / `token_remaining` / `usage_month`（管理员前三项额度字段为 `null` 表示不限量，已用仍回显）
- `GET/POST /api/admin/users`、`PATCH /api/admin/users/{id}`、`GET /api/admin/users/{id}/usage`
- 非管理员调管理接口 → 403
- 超额 → 429，`detail` 为「本月额度已用尽（已用 X / 上限 Y），将于 YYYY-MM 重置」

## 五、前端

- 顶栏：管理员多一项「用户管理」→ `/admin/users`；用户区展示「本月 x / y」或「不限量」
- `/admin/users`：列表 + 开通 + 改额度/停用/重置密码 + 用量明细
- 首页欢迎区补额度摘要
- 对话 / 生成的 429 走既有 `Banner` / `ApiError`

BFF 代理白名单增加 `admin`。

## 六、明确不做

角色表 / 菜单树 / 按按钮细权限、组织与 SSO、人民币计价、主模型与审查分池、JWT 内嵌角色、额度预扣。
