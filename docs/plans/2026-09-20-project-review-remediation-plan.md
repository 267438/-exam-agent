# 项目审查问题修复计划

> **实施状态：** Task 2–9 已落地（Task 4/5/6 见 CHG-043 / CHG-044 / CHG-045；Task 2/3/7/8/9 随提交 `3b493ac` 落地，质量门为 `scripts/verify.ps1`）。**Task 1 仍未完成**：当前树与 `.gitignore` 已修好，但 `origin/nextjs-auth` 历史仍含数据库备份，须仓库管理员重写历史并让受影响账号改密（见 `docs/BUGFIX_LOG.md`）。

> Goal: 在不破坏多用户隔离、GET 只读、生成状态机与教学门控的前提下，消除已发现的数据泄露与构建阻断，统一多用户产品语义，并补齐移动端与交付质量门。

Architecture: 修复分为三批。第一批只处理安全事件和构建基线，完成前不继续发布；第二批处理会影响真实用户路径的身份、响应式布局和配置契约；第三批收口表单体验、Lint 与自动化验证。后端继续使用 FastAPI + SQLAlchemy + SQLite，Agent 仍只通过 service / repository 访问数据，本计划不引入任务队列、Agent 框架或数据库迁移框架。

Verification: 每个任务先跑定点测试，批次结束后执行根目录质量门；最终要求前端类型检查、Lint、生产构建、Markdown 测试和全部后端 `test_*.py` 均以退出码 0 结束。

---

## 1. 问题与优先级

| 优先级 | 问题 | 用户/业务影响 | 修复批次 |
|---|---|---|---|
| P0 | SQLite 真实备份已进入远端 Git 历史 | 账号口令哈希、画像、课程、错题和学习记录可能泄露 | 第一批 |
| P1 | `@/lib/materialRefs` 缺失 | TypeScript 与生产构建失败，主路径不可交付 | 第一批 |
| P1 | Prompt 与 metadata 硬编码“胡小冬” | 多用户收到错误称呼和错误身份上下文 | 第二批 |
| P1 | 两个学习看板固定 300px 侧栏 | 手机正文宽度不足，核心学习流程不可用 | 第二批 |
| P2 | JWT TTL、Cookie TTL、模型名模板漂移 | 新部署会话行为不一致，模型配置可能退回旧值 | 第二批 |
| P2 | 多文件导入使用旧状态校验 | 前端显示添加成功，提交后才被后端拒绝 | 第三批 |
| P2 | ESLint 25 errors，缺少统一质量门 | 回归可进入主分支，当前构建阻断未被及时发现 | 第三批 |
| P3 | Google Font 构建依赖外网 | 内网或受限网络环境构建不稳定 | 第一批 |

## 2. 实施边界

必须保持：

- 用户身份只来自 `app/core/deps.py:get_current_user`，不得从请求体或参数推断。
- service / repository 的 `user_id` 继续必填；他人资源继续返回 404。
- `GET /api/today`、取课与取题接口保持只读，不得借修复触发生成或学习打卡。
- 大纲、讲义与 Day N+1 的生成、审查、修订时钟保持现值，本计划不调整 token 上限或超时。
- `/ai-learning` 与课程看板在桌面端继续保持 D17 的双滚动轴；移动端只增加另一种布局，不改桌面滚动模型。
- `docs/ai-learning/` 保持只读。

明确不做：

- 不引入 LangChain/LangGraph、Redis、Celery 或其它任务队列。
- 不把 SQLite 改成 PostgreSQL，不在本轮引入 Alembic。
- 不重构 1000 行以上 service 只为降低行数；只有修复需要时才局部抽取纯函数。
- 不新增对话历史落库、错题到期调度或今日待办打卡。
- 不自动执行 Git 历史重写、远端强制更新或用户密码修改；这些属于需要明确批准的安全运维动作。

---

## 第一批：安全处置与恢复构建

## Task 1: 清除版本库中的数据库备份入口

Files:

- Modify: `.gitignore`
- Remove from tracked tree: `backend/exam_agent.db.bak-20260916`
- Verify only: Git history and `origin/nextjs-auth`

Steps:

- [ ] 在任何删除前确认该备份是否仍有唯一数据；如需保留，将其放入仓库之外的受控备份位置，禁止改名后继续留在工作树。
- [ ] 在 `.gitignore` 的数据库规则中增加 `*.db.bak-*` 和 `*.sqlite.bak-*`，覆盖带日期或时间戳的备份命名。
- [ ] 从当前跟踪树移除 `backend/exam_agent.db.bak-20260916`，同时确认真实运行库、其它备份和 `.env` 均未被 Git 跟踪。
- [ ] 统计受影响历史提交和远端分支，形成清理清单；不要在普通功能提交中直接重写历史。
- [ ] 由仓库管理员在单独维护窗口执行历史清理并更新远端；操作前通知所有协作者，操作后要求旧克隆重新同步，避免脏对象被再次推回。
- [ ] 修改备份中账号的密码。若仓库曾允许不受信任人员访问，按“口令哈希与私人学习数据已泄露”处理；无需轮换未存入数据库的 LLM/API 密钥。
- [ ] 在 `docs/BUGFIX_LOG.md` 记录事故成因、影响范围和处置结果，不在日志中写用户名、哈希、题目或课程正文。

Verify:

```powershell
git ls-files | rg -i "(\.db($|\.)|\.sqlite|\.bak)"
git check-ignore -v backend/example.db.bak-20260920
git log --all --oneline -- backend/exam_agent.db.bak-20260916
```

Expected:

- 当前树不再跟踪任何真实数据库或数据库备份。
- 示例 `*.db.bak-日期` 被 `.gitignore` 命中。
- 历史清理完成后，第三条命令在已清理的本地镜像中无结果。

Operational gate:

- 远端历史重写和强制更新必须由用户/仓库管理员明确批准后执行。
- 在远端处置完成前，不得把“删除当前文件”宣称为安全问题已解决。

---

## Task 2: 补齐资料引用格式化模块并恢复类型检查

Files:

- Create: `frontend/lib/materialRefs.ts`
- Create: `frontend/scripts/test-material-refs.mjs`
- Modify: `frontend/package.json`
- Verify: `frontend/components/custom-course/DraftOutline.tsx`
- Verify: `frontend/components/custom-course/OutlineNav.tsx`

Steps:

- [ ] 实现纯函数 `formatMaterialRef(ref: string): string`，只识别真实锚点格式 `material:{material_id}:{seq}`。
- [ ] 合法锚点格式化为面向用户的短文案，例如 `资料 12 · 第 3 块`；非法或未来格式原样返回，避免渲染空白或抛异常。
- [ ] 不在前端发明第二套 ref 标识，也不改变后端 `material_refs` 契约，继续遵守 ADR D29。
- [ ] 新增合法锚点、空字符串、未知前缀、缺段和非数字段测试。
- [ ] 给 `package.json` 增加 `test:material-refs`，并纳入后续统一 `check`。

Verify:

```powershell
cd frontend
node scripts/test-material-refs.mjs
node ./node_modules/typescript/bin/tsc --noEmit
```

Expected: 两条命令退出码均为 0；大纲预览和左侧导航能显示资料引用，不出现 `Module not found`。

---

## Task 3: 去除生产构建对 Google Fonts 的硬依赖

Files:

- Modify: `frontend/app/layout.tsx`
- Modify: `frontend/app/globals.css`
- Optional create: `frontend/public/fonts/*`（仅在仓库已有合法字体文件时）

Steps:

- [ ] 移除 `next/font/google` 的 `Geist` / `Geist_Mono` 远程字体导入。
- [ ] 优先使用现有系统字体栈；只有已经获得并允许随项目分发的字体文件才能改用 `next/font/local`。
- [ ] 保留 `--font-geist-sans` / `--font-geist-mono` 的现有 CSS 使用点，或一次性改为语义化的 `--font-sans` / `--font-mono`，不得留下未定义变量。
- [ ] 在断网或限制外网条件下执行生产构建，确认不再请求 `fonts.googleapis.com`。

Verify:

```powershell
cd frontend
node ./node_modules/next/dist/bin/next build
```

Expected: 构建退出码 0，日志不包含 Google Fonts 网络请求。

第一批完成标准：数据库文件不再进入当前树且已有远端处置计划；前端 `tsc` 与 `next build` 均恢复为退出码 0。

---

## 第二批：多用户语义、移动端与会话契约

## Task 4: 把 Agent 身份从单一用户改为多用户安全模型

Files:

- Modify: `backend/app/prompts/common_prompt.py`
- Modify: `backend/app/prompts/ai_learning_prompt.py`
- Modify: `backend/app/prompts/practice_prompt.py`
- Modify: `backend/app/prompts/essay_prompt.py`
- Modify: `backend/app/prompts/planning_prompt.py`
- Modify: `backend/app/prompts/review_prompt.py`
- Modify: `backend/app/prompts/material_prompt.py`
- Modify: `backend/app/services/prompt_service.py`
- Modify: `backend/app/services/router_service.py`
- Modify: `backend/app/agents/base_agent.py`
- Modify: `backend/app/api/chat.py`
- Modify: `frontend/app/layout.tsx`
- Modify: `frontend/app/register/page.tsx`
- Add focused test: `backend/tests/test_prompt_identity.py`

Steps:

- [ ] 将所有硬编码“胡小冬”的规则改成“当前用户”或“学习者”，保持原有考公模块职责不变。
- [ ] `prepare_context` 接收并保存纯字符串 `display_name`；不得把 `User` ORM 对象放进 Agent context 或流式生成器。
- [ ] `build_system_prompt` 接收可选 `display_name`。有值时只增加一句称呼信息；无值时使用“你”，不得退回固定姓名。
- [ ] 聊天同步与流式端点都从已认证 `User` 提取 `display_name`，保持两条路径一致。
- [ ] 本轮不自动注入完整用户画像。画像含个人信息且通用聊天此前没有这项契约，需要单独产品决策。
- [ ] 全局 metadata 改成中性“学习小助手”；注册页展示名 placeholder 改成非真实姓名示例。
- [ ] 单测覆盖：两个不同展示名生成不同称呼；空展示名不出现“胡小冬”；context 中不含 ORM 对象；知识块仍位于 prompt 末尾。
- [ ] 更新 `CHANGELOG.md` 第二节当前事实，并新增一条短 CHG；在第四节新增“多用户 Prompt 身份由认证用户决定”的 ADR 摘要。

Verify:

```powershell
cd backend
python tests/test_prompt_identity.py
python tests/test_user_isolation.py
python tests/test_security.py
python tests/verify_sse_streaming.py
```

Expected: 不同账号不会互相带入姓名；同步和 SSE 回复使用同一身份口径；多用户隔离测试继续通过。

---

## Task 5: 为两个沉浸式看板增加窄屏布局

Precondition: 写前端代码前，先阅读 `frontend/node_modules/next/dist/docs/` 中与 App Router、Client Components 和响应式渲染相关的本版本指南。

Files:

- Modify: `frontend/components/custom-course/CourseBoard.tsx`
- Modify: `frontend/components/ai-learning/AiLearningBoard.tsx`
- Modify: `frontend/components/custom-course/OutlineNav.tsx`
- Modify: `frontend/components/custom-course/AskPanel.tsx`
- Modify: `frontend/components/ai-learning/AskPanel.tsx`
- Reuse or modify: `frontend/components/ui/ConfirmModal.tsx` only if its focus-management pattern is suitable

Steps:

- [ ] `lg` 及以上保持现有 300/340px 常驻侧栏和双滚动轴，不改变 D17 桌面行为。
- [ ] `lg` 以下默认隐藏侧栏，正文占满宽度，正文 padding 降到 `p-3 sm:p-4`。
- [ ] 在正文顶部提供“大纲”和“教练”两个明确入口；打开后使用覆盖式抽屉，宽度 `min(90vw, 340px)`，不得挤压正文。
- [ ] 抽屉支持遮罩关闭、Esc 关闭、关闭后焦点回到触发按钮；打开时避免背景继续滚动。
- [ ] 课程标题、Day、状态和返回课程列表在移动端正文顶部仍可见，不依赖被隐藏的侧栏。
- [ ] 390x844、768x1024、1280x720 三个视口检查无横向滚动、无文字遮挡；桌面侧栏滚动与正文滚动仍彼此独立。
- [ ] 更新 `CHANGELOG.md`：这是默认用户路径和布局行为变化，需登记短 CHG；如扩展 D17，第四节只补一条移动端例外说明。

Verify:

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/next/dist/bin/next build
```

Browser checks:

- `/courses/{id}`：展开/关闭大纲与教练，阅读讲义，完成小测。
- `/ai-learning`：展开/关闭教练，切 Day，查看复习与路线。
- 三个目标视口均检查 `document.documentElement.scrollWidth === window.innerWidth`。

---

## Task 6: 统一 JWT、Cookie 与环境模板契约

Files:

- Modify: `backend/app/core/config.py`
- Modify: `backend/.env.example`
- Modify: `frontend/app/lib/session.ts`
- Modify: `frontend/app/api/auth/login/route.ts`
- Modify: `frontend/app/api/auth/register/route.ts`
- Modify: `frontend/.env.example`
- Modify: `backend/tests/verify_auth_e2e.py`

Steps:

- [ ] 后端 `AUTH_TOKEN_TTL_HOURS` 默认值与模板统一为 24 小时。
- [ ] `backend/.env.example` 的 `LLM_MODEL_NAME` 改为代码当前默认 `deepseek-flash`。
- [ ] `createSession` 接收后端响应的 `expires_in`，做有限正整数校验后用于 Cookie `maxAge`；异常值使用 24 小时兜底。
- [ ] 登录和注册 BFF 都传入同一 `expires_in`，不得各自实现一套解析。
- [ ] `verify_auth_e2e.py` 增加 `Set-Cookie Max-Age` 与后端 `expires_in` 一致的断言。
- [ ] `frontend/.env.example` 增加 `SESSION_COOKIE_SECURE` 的生产 HTTP/HTTPS说明，但不提供不安全的生产默认值。
- [ ] 更新 `CHANGELOG.md` 当前配置事实和短 CHG；无需新增数据库迁移。

Verify:

```powershell
cd backend
python tests/test_security.py
python tests/verify_auth_e2e.py
```

Expected: 新部署不覆盖 TTL 时，JWT 与 Cookie 都是 24 小时；显式修改后端 TTL 时，Cookie 自动跟随。

第二批完成标准：多账号不再共享固定人格；两个学习看板在手机上可完成主流程；会话有效期只有一个运行时事实来源。

---

## 第三批：表单体验与质量门

## Task 7: 修复资料批量导入的旧状态校验

Files:

- Modify: `frontend/app/courses/new/NewCourseForm.tsx`
- Create: `frontend/lib/materialValidation.ts`
- Create: `frontend/scripts/test-material-validation.mjs`
- Modify: `frontend/package.json`

Steps:

- [ ] 把资料数量、单份字符数和合计字符数校验提取成无 React 依赖的纯函数。
- [ ] 文件选择时先读取整个批次并一次性校验，采用原子策略：任一文件失败则本批次全部不加入，避免半成功状态。
- [ ] 校验必须使用“已有资料 + 本批次资料”的最终数量和总字符数，不得在循环里读取旧闭包状态。
- [ ] 同名文件允许加入，保持现有契约；空文件、超过 3 份、单份超过 80,000 字、合计超过 200,000 字均给出明确中文错误。
- [ ] 给主题、描述、身份、难度、天数、分钟和文件输入补齐稳定 `id` / `htmlFor`；三列数字区在手机上改为单列或两列，文件行允许换行。
- [ ] 测试覆盖一次选择 4 份、已有 2 份再选 2 份、批次合计超限、合法批次和空文件。

Verify:

```powershell
cd frontend
node scripts/test-material-validation.mjs
node ./node_modules/typescript/bin/tsc --noEmit
```

Expected: 无效批次在选择文件后立即提示且不改变资料列表；合法批次一次性加入。

---

## Task 8: 清零 ESLint 错误，禁止用全局关闭规则过关

Files:

- Modify: `frontend/hooks/useReadingGate.ts`
- Modify: `frontend/hooks/useElapsedSeconds.ts`
- Modify: ESLint 报告涉及的页面与组件
- Modify: `frontend/app/api/proxy/[...path]/route.ts`

Steps:

- [ ] 先保存当前 ESLint 输出，按 `react-hooks/set-state-in-effect`、`react-hooks/refs`、未使用导入三类处理。
- [ ] 数据加载 Effect 避免同步调用会立即 `setState` 的函数；初始 loading 用初始 state，刷新 loading 由用户事件设置，异步结果继续保留取消保护。
- [ ] Day 或内容切换需要重置的组件优先使用稳定 `key` 或按 key 存储状态，避免 Effect 中串行重置多个 state。
- [ ] `useReadingGate` 返回 `{ state, contentRef }` 两个边界，消费方只把 `state` 传给 `ReadingGateBadge` / `onGateUpdate`，不得把 ref 混入渲染状态对象。
- [ ] `useElapsedSeconds` 通过 active 分支的组件挂载或按开始时间派生值，消除 Effect 中的同步归零。
- [ ] 删除代理路由未使用的 `NextResponse` 导入。
- [ ] 不允许全局关闭 `react-hooks/set-state-in-effect` 或 `react-hooks/refs`；单行豁免必须写清不可替代原因并在审查时单独确认。

Verify:

```powershell
cd frontend
node ./node_modules/eslint/bin/eslint.js .
node ./node_modules/typescript/bin/tsc --noEmit
node scripts/test-markdown-blocks.mjs
```

Expected: 0 errors、0 warnings，阅读门禁仍满足“时长 + 滑到底部”才解锁，小测切 Day 后不会沿用上一天状态。

---

## Task 9: 建立一条可复现的仓库质量门

Files:

- Create: `scripts/verify.ps1`
- Modify: `frontend/package.json`
- Modify: `AGENTS.md`
- Modify: `frontend/README.md`

Steps:

- [ ] 给前端增加 `typecheck`、`test` 和 `check` 脚本；`check` 顺序执行类型检查、ESLint、两个纯 Node 测试和生产构建。
- [ ] 根脚本顺序执行 Python 编译检查、全部 `backend/tests/test_*.py`、前端 `check`，任一命令非 0 立即停止并返回非 0。
- [ ] 根脚本排除 `verify_*.py`：它们需要运行中的服务或特定配置，改为发布前 E2E 阶段单独执行。
- [ ] `AGENTS.md` 增加统一验证入口，同时保留被安全策略拦截 `npm/npx` 时直接调用 Node 二进制的说明。
- [ ] 将 `scripts/verify.ps1` 接入远端分支保护使用的流水线；远端平台配置属于仓库管理员操作，不在代码任务中执行推送或改保护规则。
- [ ] 后端依赖暂不为此引入新工具；另建后续任务生成可复现锁文件，避免与本批行为修复混在一起。

Verify:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

Expected: 单一命令退出码 0；故意制造 TypeScript 错误时脚本非 0 且不继续报告成功。

第三批完成标准：批量资料校验即时准确；仓库 Lint 清零；本地和远端使用同一条质量门。

---

## 3. 最终回归矩阵

Backend:

```powershell
cd backend
python -m compileall -q app scripts tests
Get-ChildItem tests/test_*.py | Sort-Object Name | ForEach-Object {
  python $_.FullName
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

Frontend:

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/eslint/bin/eslint.js .
node scripts/test-markdown-blocks.mjs
node scripts/test-material-refs.mjs
node scripts/test-material-validation.mjs
node ./node_modules/next/dist/bin/next build
```

HTTP / browser E2E（前后端均启动，使用临时账号）：

```powershell
cd backend
python tests/verify_auth_e2e.py
python tests/verify_today_api.py
python tests/verify_generated_day_api.py
python tests/verify_quota_admin_api.py
python tests/verify_sse_streaming.py
```

Manual journey:

1. 注册两个临时账号，确认页面和 Agent 不出现固定姓名，两个账号数据互不可见。
2. 账号 A 只填主题开课；账号 B 使用三份资料开课，检查资料引用、人类可读文案与生成状态。
3. 在 390px、768px、1280px 下完成“确认大纲 → 阅读 Day 1 → 小测 → 下一天”。
4. 生成过程中离开课程页再返回，轮询与失败重试仍正常；GET 不触发新的 LLM 生成。
5. 令牌失效后，业务请求返回 401 并回到带 `next` 的登录页；重新登录返回原页面。

---

## 4. 发布与回滚顺序

1. 先完成 Task 1 的当前树防护，并由仓库管理员安排远端历史处置。
2. Task 2-3 合并为“恢复构建”批次；只有生产构建通过后才开始行为修复。
3. Task 4、Task 5、Task 6 分别提交和验证，避免 Prompt、布局、鉴权三类回归互相掩盖。
4. Task 7-9 完成后跑最终回归矩阵，再进入发布。
5. Prompt 修复回滚只回滚 Prompt/context 变更；移动端修复回滚只恢复响应式分支，不触碰桌面 D17；TTL 修复回滚时必须同时回滚后端默认值、BFF Cookie 和模板，禁止只回一侧。

## 5. CHANGELOG 记录要求

- 仅新增文档阶段不登记 `CHANGELOG.md`。
- 实际完成 Task 4、5、6 后，行为、配置和产品决策已经变化，必须按 CHG-039 之后的短日志格式登记。
- Task 1 的事故细节写 `docs/BUGFIX_LOG.md`；如果同时改变仓库安全约束，只在 `CHANGELOG.md` 留一条决策索引。
- Task 2、3、7、8、9 若只恢复既定行为或质量门，不单独堆文件清单；验证命令只写退出码和一行结论。

## 6. 完成定义

- 远端可访问历史中不存在真实数据库备份，受影响账号已完成密码轮换。
- `git ls-files` 不返回数据库、数据库备份或真实 `.env`。
- 前端类型检查、Lint、生产构建和全部纯 Node 测试退出码 0。
- 后端全部 `test_*.py` 退出码 0，多用户隔离、生成状态机和 GET 只读断言无回归。
- 任意账号的 Prompt、metadata 和 UI 不再出现固定用户姓名。
- 390px 宽度下可完成自定义课程和大模型学习的核心流程，无横向溢出。
- JWT 有效期、Cookie 有效期和配置模板保持一致，显式配置变化可被 E2E 验证。
- 多文件资料限制在选择阶段即时生效，不再延迟到提交后报错。
