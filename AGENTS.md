# AGENTS.md

本文件为在该仓库中工作的 AI 编码代理提供指引。

## 首要规则：记录重大改动（短日志，不是设计文档归档）

**行为或约束变了，才登记 `CHANGELOG.md`。** 它是决策索引，不是文件清单、不是 spec、不是测试报告。

- **必须记录：** 数据模型、API 契约、配置项、第三方依赖、架构/产品决策（含默认用户路径）、会改变约束的线上修复。
- **不必记录：** 纯格式/注释、无行为文档润色、对外行为不变的文件增删、战术 bug（改 `docs/BUGFIX_LOG.md`）。
- **篇幅（CHG-039 起）：** 常规 20–40 行；架构决策最多 80 行。超过就把细节放到 `docs/specs`，日志只链过去。
- **验证：** 可复现命令 + 退出码 + **一行结论**。禁止粘贴全部 PASS。不接受「应该没问题」。
- **第二节**只写当前事实，不追加「CHG-xxx 又加了」履历。新 ADR 只在第四节加一行，不要在 CHG 正文把决策再写一遍长文。
- **范围**写模块/契约，不列文件清单（git 更准）。
- 工作开始前读 `CHANGELOG.md` **第二节 + 第四节 ADR**；按编号搜第三节，不要通读历史日志。
- 模板见 `CHANGELOG.md` 第六节。

## 项目状态

个人按天学习工作台（公开课 + 自建课，考公对话是旁路），**Next.js 前端 + FastAPI 后端**。
完整架构、数据表、模块能力与阶段规划见 `CHANGELOG.md` 第一、二节。
旧 Streamlit 单体已于 CHG-053 删除，需要时从 git 历史找。

## 开发命令

**★ 一键启动前后端：双击仓库根目录的 `start.bat`**（或终端执行 `start.bat`）。
它会先做环境自检、校验 PostgreSQL Alembic HEAD（仅旧 SQLite 补列）、再做端口检查，然后以独立窗口分别拉起后端（8000）与前端（3000），就绪后自动打开浏览器。

**★ 本地质量门（不含需已启动服务的 `verify_*.py`）：**

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

前端在 `frontend/` 下也可跑 `npm run check`。本机 `npm` / `npx` 走 shim 会间接触发被封禁的 `wsl.exe` 时，改用 `verify.ps1` 或下面的 Node 二进制。

以下分项命令供单独调试用（均在 `backend/` 下执行）：

```bash
uvicorn app.main:app --reload                            # 启动后端
python -m scripts.ingest_ai_learning                     # 大模型学习笔记入库（幂等）
python -m scripts.ingest_ai_learning --rebuild --check   # 重建索引并校验覆盖完整性
python -m scripts.sync_schema --dry-run                  # 仅旧 SQLite：检查与 ORM 的列差异
python -m scripts.sync_schema                            # 仅旧 SQLite：幂等补齐缺失列
python tests/test_ai_learning_parser.py                  # 解析器单测（可直接运行，无需 pytest）
python tests/test_retriever.py                           # 检索单测
python tests/test_quiz_progression.py                    # 小测「通过后进入下一 Day」回归测试（合成 PostgreSQL 临时库，不碰真实数据）
python tests/test_lesson_service.py                      # 学习内容服务回归测试（同上）
python tests/test_security.py                            # 口令哈希与令牌单测（含 alg=none 攻击）
python tests/test_user_isolation.py                      # ★ 多用户数据隔离回归（34 项，合成 PostgreSQL 临时库）
python tests/test_generated_day_isolation.py             # ★ 按需生成 Day 的跨用户隔离回归（合成 PostgreSQL 临时库）
python tests/test_generated_day_flow.py                  # 按需生成状态机与并发保护回归（合成 PostgreSQL 临时库）
python tests/test_generated_day_validate.py              # 生成内容强校验单测（纯函数，无需数据库）
python tests/test_pregen_on_pass.py                      # ★ 小测通过后后台预生成回归（合成 PostgreSQL 临时库，LLM 打桩）
python tests/test_async_generation.py                    # ★ 大纲/讲义异步占位与 GET 只读回归（合成 PostgreSQL 临时库，LLM 打桩）
python tests/test_usage_service.py                       # ★ Token 额度月切/门控/记账（合成 PostgreSQL 临时库）
python tests/test_today_service.py                       # ★ 首页今日待办聚合（合成 PostgreSQL 临时库，含只读性定点断言）
python tests/verify_today_api.py                         # ★ 首页今日待办 HTTP 端到端（合成 PostgreSQL 临时库，不调 LLM）
python tests/verify_generated_day_api.py                 # ★ 按需生成 HTTP 端到端（合成 PostgreSQL 临时库，不调 LLM）
python tests/verify_quota_admin_api.py                   # ★ 管理员用户与额度 HTTP（合成 PostgreSQL 临时库，不调 LLM）
python tests/verify_ai_learning_api.py                   # 大模型学习接口端到端验证（会自动注册临时账号）
python tests/verify_auth_e2e.py                          # ★ BFF 鉴权端到端（需前后端均已启动）
python tests/verify_sse_streaming.py                     # ★ SSE 真流式验证（含 BFF 透传）
python -m scripts.rebuild_chunk_table --dry-run           # 仅旧 SQLite：检查是否需要重建 chunk 表
python -m scripts.migrate_default_user --dry-run          # 仅旧 SQLite：检查历史数据归属迁移的影响行数
python -m scripts.import_user --src <别的机器的.db> --dry-run  # 仅旧 SQLite：按用户并库，不可用于 PostgreSQL
python -m scripts.list_users                              # 查看账号（不显示口令）
python -m scripts.set_password --username huxiaodong      # 修改密码（交互式，推荐）
python -m scripts.set_admin --username huxiaodong         # 授予平台管理员（额度不限量）
```

前端在 `frontend/` 下执行 `npm run dev`；统一验证用根目录 `scripts/verify.ps1` 或 `frontend` 的 `npm run check`。
分项：`npm run typecheck`、`npm run lint`、`npm run test`（Markdown / 资料引用 / 资料校验）。

> ⚠️ 本机 `npm` / `npx` 走 shim 会间接触发被封禁的 `wsl.exe`。若命令报
> 「PROGRAM BLOCKED BY SECURITY POLICY: wsl.exe」，改为直接调本地二进制：
> `node ./node_modules/typescript/bin/tsc --noEmit`、
> `node ./node_modules/eslint/bin/eslint.js .`、
> `node ./node_modules/next/dist/bin/next build`、
> `node scripts/test-markdown-blocks.mjs`。

## 数据库注意

**本机主数据库为 PostgreSQL 17，Schema 由 Alembic 管理。** 应用只读校验 HEAD，不自动 DDL；结构变更由迁移管理员执行 `upgrade head`，禁止 `stamp`。生产配置拒绝 SQLite。后端命令从 `backend/` 执行，认证和模型配置仍位于 `backend/.env`。

M1 仅单 API / 单 worker；正式启动用 `../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`。开发启动可以 reload，不能据此开启多 worker。数据库会话 UTC、业务日期上海时区；模型等待和 SSE 不携带会话/ORM。

数据库回归默认使用合成数据、唯一临时 PostgreSQL 库及临时 DML 角色；显式 `TEST_DATABASE_URL` 或根目录忽略文件 `.env.postgresql-migration.local` 提供 bootstrap，不回落到应用 DATABASE_URL。统一质量门运行所有 `test_*.py`；历史 `verify_*.py` 不属于本次 PostgreSQL 验收，禁止直接拿真实账号库测试。

`sync_schema`、`rebuild_chunk_table`、`migrate_default_user`、`import_user` 仅用于旧 SQLite，拒绝 PostgreSQL；上方相关命令仅保留作兼容维护参考。原 SQLite 与迁移备份不得覆盖或入库。切换后新增写入不能通过改回 SQLite 配置回退，必须停写备份并另定回迁方案。

本机操作、角色权限、备份与回退见 [运维说明](docs/postgresql-local.md)。M2 的硬额度预留、持久化任务与多实例尚未实施。

## 架构约束

改动时须遵守以下既有约定（详见 `CHANGELOG.md` 第 1.5、四节）：

1. **不引入重型 Agent 框架**（LangChain/LangGraph 等）。坚持 FastAPI + OpenAI SDK + 自研编排。
2. **分层不越界**：Agent 不直接操作数据库，一律经 service / repository。
3. **页面层不接触 SDK 与 Prompt**。
4. **先轻量后增强**：新能力先用最简方案，但接口须预留替换位（如检索层的 `search()`）。
5. **`docs/ai-learning/` 是后端运行时依赖**，且为只读数据源，程序不得回写。
6. **`/ai-learning` 看板自带滚动**：根容器为 `flex h-screen overflow-hidden`，左侧栏（导航 + 教练提问）常驻，
   正文 `main` 是唯一页面级 `overflow-y-auto`。在本页新增区块时不要再引入页面级滚动容器，
   也不要改回整页滚动，否则提问侧栏会随正文滚走（详见 CHG-009、ADR D17）。

### 多用户与鉴权（CHG-010，必须遵守）

7. **用户身份只有一个来源**：`app/core/deps.py` 的 `get_current_user`。
   任何接口都不得从查询参数、请求体或默认值推断用户身份——
   这正是 CHG-010 修掉的越权根因（`?user_id=` 曾是水平越权入口）。
8. **service / repository 的 `user_id` 一律必填、无默认值**，让遗漏在调用点就报错。
9. **按主键取资源必须带属主条件**，他人资源返回 **404**（不是 403，避免泄漏 ID 是否存在）。
   错题本曾因只按数字主键查询而可被任意读改删。
10. **Agent 不接触数据库会话**：查库在 API 层完成，`context` 只传纯数据
    （如已构建好的 `knowledge_block`）。流式端点的生成器内**不得出现任何 ORM 对象**——
    否则会话会被在 threadpool 中迭代的生成器跨线程使用。
11. **可见性判据只有一处**：`owner_user_id = '__public__' OR owner_user_id = :uid`
    （repository 里由 `_visible_owners` 统一给出）。**取课、取题、门控、检索**都必须用它——
    CHG-023 之前 `list_lesson_chunks` / `list_question_days` 等漏了这道过滤，
    导致用户的私有资料会出现在他人的 Day 课程里。
    检索索引按用户分桶，**不要**改成「公共桶 + 私有桶」两套 BM25 再合并
    （`idf` 相对各自语料，分数不可比，会让公共/私有卡系统性偏斜）。
12. **平台课程是只读共享资产**：`docs/ai-learning/` 与由它生成的公共 chunk 由 CLI 维护，
    用户无法经 API 写入；用户私有资料是**新增数据**（`origin='user'`），不是对课程的回写。
    CHG-023 的「按需生成 Day N+1」同样只写**当前用户私有卡**
    （`anchor` 以 `gen:` 开头），公共化只能走 CLI，因此本条仍然成立。
13. **前端只验签、不签发**：令牌只存 httpOnly Cookie，唯一写入点是 `frontend/app/api/auth/*`；
    浏览器一律走同源 BFF 代理 `/api/proxy/*`，不得直连 FastAPI。
14. **生成物先待审、后生效**（CHG-023）：LLM 生成的 Day 内容先落
    `ai_learning_generated_day`，**审核通过才物化为 chunk**。
    不要把待审内容写进 `ai_learning_chunk`——那样每个查询点都得记得加状态过滤，
    漏一处即泄漏；独立表让「未审不可学」成为结构性保证。
15. **GET 接口只读；付费生成只走显式 POST + 后台任务**（CHG-023 / CHG-030 / CHG-035）：
    取课（`GET /lesson`、`GET /custom-courses/{id}/lessons/{day}`）与取题（`GET /quiz`）必须**只读**，
    只如实返回状态（`generation_status` / 409 `generating` / 404 `not_generated`）。
    不要让 GET 触发付费生成——否则「切到 Day N+1」这种浏览动作会静默烧钱。
    付费生成只发生在：① 显式的 `POST /day-content/{day}/generate`（占位后后台跑 LLM；`/revise` 仍同步）；
    ② `POST /custom-courses` 与 `POST .../regenerate-outline`（占位后后台填大纲）；
    ③ `POST /custom-courses/{id}/lessons/{day}/generate`（占位后后台跑讲义）；
    ④ **小测提交判分通过后的后台预生成**，以及**确认开课后预生成 Day 1**
    （`BackgroundTasks` + 独立 DB 会话，复用既有门控与状态机，失败只记日志）。
    除此之外不得新增任何隐式生成入口。

    **`GET /api/today`（CHG-037 首页今日待办）是只读聚合**，同样受本条约束，且有两处必须遵守：
    - 端点必须用**裸 `get_current_user`**，**不得**挂 `api/ai_learning.py` 的 `ensure_seeded`——
      后者会为新用户播种 Day1 复习行（写 `ai_learning_progress` / `ai_learning_review` /
      `users.seeded_at`），把「看一眼首页」变成写操作。
    - 取自定义课讲义状态一律用 `custom_course_service.get_lesson_status`，**禁止**用 `get_lesson`——
      后者在讲义 `ready` 时会写 `custom_course_progress.studied_at`，等于「看一眼首页」就把课程标记成已学。
      验证脚本 `tests/test_today_service.py` / `tests/verify_today_api.py` 有定点断言防止改回去。
    - CHG-048 起：未开始的公开课**不得**产出 `learn_day`；已有进度或播种标记且未学完的**必须**产出。禁止恢复「每个新用户默认一条 Agent 课」。`platform` 段仍是 `agent-learning`。学习错题只在 `next_review_date <= as_of` 时以 `wrong_due` 出现（ADR D37），待办点击不改掌握状态。
    - 自建课答对题的到期只在交卷和 `POST .../recalls/{id}/complete` 写入。
16. **生成状态机的两条硬前置**（CHG-023，改动前务必确认）：
    - `approve` **只接受 `pending_review`**；`restart_generated` / `set_generated_failed`
      必须**清空** `content_json` / `quiz`，否则「重新生成失败」之后会把上一版旧稿再物化一遍；
    - `GENERATING_TIMEOUT_SECONDS`（接管阈值）必须**大于一次生成的最长耗时**
      （`llm_service` 的 read 超时 × (1 + `complete_json` 重试次数)），
      否则「还在正常跑」的生成会被当成崩溃残留接管，同一天双开、两次写入互相覆盖。
      改 LLM 超时或重试次数时**必须同步复核**该值，以及前端的轮询与 POST 超时。
      平台课与自定义课均为 **300 秒**（CHG-035 把自定义课从 120 抬上来——异步轮询期间必须能撑过一次 LLM 上界）。
    - `custom_course_llm.JSON_MAX_TOKENS`（CHG-024）是**单次生成耗时的上界**——输出越多耗时越长，
      因此它和第 16 条上面的三个时钟是同一套约束，**抬它必须一并复核那些值**。
      实测锚点：11223 token ≈ 55 秒（含思考模式的 reasoning token），故 16384 对应上界约 80 秒。

17. **审查不是门控，且与人工审核分名**（CHG-026）：
    - `ai_review*`（**第二家模型**的语义审查结论）与 `reviewed_at`（**人工** approve/reject 时刻）
      是两件事——`restart_generated` 清 `ai_*` 时**禁止**动 `reviewed_at`；
      讲义与自定义课程的详情视图同理。
    - `GeneratedDayResponse.review` / 前端 `GeneratedDay.review` **永远是复习衔接块数组**，
      审查结论只走 `ai_review`。组件里写 `review={data.review}` 就是 bug。
    - 审查**不得**触发任何生成（讲义不存在 → 404，不调 `get_or_create_lesson`），
      也**禁止**走 `custom_course_llm.complete_json` 或主模型单例（那是「自评」）。
    - 改 `REVIEW_JSON_MAX_TOKENS` / `REVIEW_REQUEST_TIMEOUT` / 最多调用次数 /
      `REVIEW_TIMEOUT_MS`（含前端与 BFF 的同值常量）时，**四者必须同时改**——
      这是与 ADR D23 **同构但独立**的另一套时钟。现行值经真实厂商网线实测标定
      （16384 / read 120s / `max_retries=0` / 300_000），见 CHG-026。
    - ★ **审查客户端必须保持 `max_retries=0`**：openai SDK 默认 2 次自动重试，
      会把「读超时」变成**静默重发整次请求**（实测一次审查发 2 次网线请求、双倍计费、
      耗时从 60s 变 108s），届时上面那张时钟表全部失效。重试策略只由
      `_call_review_llm` 决定（JSON 一次 + 条件降级一次）。

## 配置注意（部署前必查）

- `backend/.env` 必须含 `AUTH_SECRET_KEY`，**缺失时后端在 startup 直接拒绝启动**。
- `frontend/.env.local` 必须含**与后端同值**的 `AUTH_SECRET_KEY`（用于 Cookie 乐观验签）。
- 内网 http 部署必须设 `SESSION_COOKIE_SECURE=false`；否则 `NODE_ENV=production`
  会让 Cookie 带 `Secure`，浏览器**不会回传**，表现为「登录成功但仍未登录」且日志无报错。
- 密钥生成：`python -c "import secrets;print(secrets.token_urlsafe(48))"`。
- **生成内容 AI 审查（CHG-026）的 `REVIEW_LLM_*` 三项是可选的**（`BASE_URL` / `API_KEY` /
  `MODEL_NAME`，须填**另一家厂商**，不要复用 `LLM_*`）：缺失时审查接口返回 **503**、
  前端三处都**不渲染**「AI 审查」按钮（详情 GET 的 `ai_review_available=false`），
  **不阻断后端启动**。留空即可关闭该功能，无需回退代码。
- 旧 SQLite 拉取含 CHG-026 的代码后**必须执行 `python -m scripts.sync_schema`**（3 张表新增 9 个 `ai_*` 列，
  `create_all()` 不给已存在的表补列）。

## 注意事项

- `frontend/` 使用的 Next.js 版本有破坏性变更。**写前端代码前先读 `frontend/node_modules/next/dist/docs/` 对应指南**，不要照搬旧版 App Router 习惯。
- `backend/.env` 与 `frontend/.env.local` 含明文密钥，已被 `.gitignore` 排除，不得入库。
- 大模型学习模块有**教学节奏门控**约定（「不提前推进到下一 Day」），须在 prompt 层保持。

