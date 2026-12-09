# 项目全链路追踪文档（CHANGELOG & Decision Log）

> 本文件是本项目**唯一的重大改动追踪入口**：回答「这个功能/约束为什么是现在这样」。
> 它是**状态面板 + ADR + 短日志**，不是设计文档归档、不是测试报告、不是 git 文件清单。
>
> **维护约定（CHG-039 起按此执行；历史条目不回改）**
> | 项 | 规则 |
> |---|---|
> | 何时记录 | 数据模型、API 契约、配置项、第三方依赖、架构/产品决策（含默认用户路径）、会改变约束的线上修复 |
> | 何时不必 | 纯格式/注释、无行为文档润色、对外行为不变的文件增删、战术 bug（改 `docs/BUGFIX_LOG.md`） |
> | 篇幅 | 常规 **20–40 行**；架构决策最多 **80 行**。超过则细节放 `docs/specs`，此处只链路径 |
> | 范围栏 | 写模块/契约，**不列文件清单** |
> | 第二节 | 只写**当前事实**，不堆 CHG 履历 |
> | 第四节 | 新决策加 **一行 ADR**；不要在 CHG 正文把 ADR 再写长文 |
> | 验证 | 可复现命令 + 退出码 + **一行结论**；禁止粘贴全部 PASS；不接受「应该没问题」 |
> | 编号 | `CHG-<序号>`，全局递增，不复用、不删除 |
> | 阅读 | 日常只读第二节 + 第四节；按编号搜第三节，不通读历史 |
> | 模板 | 第六节 |

**最近更新：** 2026-10-15　|　**当前阶段：** 实战剧场一期已可走完固定案例：保存、续做和规则复盘，不调用模型。顶栏「智能对话」改为「实战剧场」，`/chat` 只跳转到剧场。主路径仍是「今天学完计划中的那一讲」（公开课 + 自建课）。Agent 课离线练习按 JDK 17 编译。扩写后的 Agent 公共讲义已发布。考公专项的小白须知是可选只读页。

---

## 一、项目概览

### 1.1 定位

个人按天学习工作台。公开课是写好的课，自建课是按主题生成的课，考公对话是旁路。原始形态是单体 Streamlit 应用，现已演进为前后端分离架构。

### 1.2 架构与目录

```text
exam-agent/
├── backend/                     # FastAPI 应用（AI 能力主战场）
│   ├── app/
│   │   ├── api/                 # 路由层：chat / plan / review / profile / ai-learning / custom-courses / today / auth / admin / exam / theater
│   │   ├── agents/              # 自研 Agent 编排（Orchestrator + 6 个专项 Agent）
│   │   ├── prompts/             # Prompt 资产（公共层 + 模块层）
│   │   ├── services/            # 业务服务 + LLM 封装 + 检索
│   │   ├── repositories/        # 数据访问层
│   │   ├── models/              # SQLAlchemy ORM
│   │   ├── schemas/             # Pydantic 请求/响应模型
│   │   ├── memory/              # 会话记忆
│   │   └── core/                # 配置与数据库
│   ├── scripts/                 # 运维脚本（含 ai-learning 入库）
│   ├── tests/                   # 单元测试
│   └── exam_agent.db            # 原 SQLite 源库（保留作迁移备份）
├── frontend/                    # Next.js + TypeScript + Tailwind
├── docs/
│   ├── ai-learning/             # ★ 大模型学习笔记（Day1-4 + 教练日志），后端运行时依赖
│   ├── public-courses/          # 既定公开课 Markdown（按 course_slug ingest）
│   ├── plans/                   # 实施方案文档
│   └── specs/                   # 规格与模板
└── CHANGELOG.md                 # 本文件
```

### 1.3 技术栈

| 层 | 选型 | 备注 |
|---|---|---|
| 后端 | FastAPI + Pydantic v2 + SQLAlchemy 2.x + Uvicorn | 本机 Python 3.12 |
| LLM | OpenAI SDK（兼容协议）→ DeepSeek API | 模型名见 4.5 |
| 数据库 | PostgreSQL 17 + psycopg 3 + Alembic | 本机 M1 已切换；SQLite 仅保留源库和显式兼容测试 |
| 前端 | Next.js（App Router）+ TypeScript + Tailwind | ⚠️ 该 Next.js 版本有破坏性变更，写代码前先读 `frontend/node_modules/next/dist/docs/` |
| 检索 | 自研纯 Python BM25（中文 bigram 分词） | 零第三方依赖，见 CHG-001 |

### 1.4 核心数据流

```text
前端 → POST /api/chat
     → router_service.route_chat()
     → orchestrator.dispatch(module)          # 按模块名选专项 Agent
     → BaseAgent._build_llm_messages()        # 组装 system prompt + 历史（★知识注入点）
     → prompt_service.build_system_prompt()   # 公共 prompt + 模块 prompt + 阶段
     → llm_service.chat_completion[_stream]() # DeepSeek API
```

### 1.5 设计原则（改动时须遵守）

1. **不引入重型 Agent 框架**：坚持 FastAPI + OpenAI SDK + 自研编排。
2. **分层不越界**：Agent 不直接操作数据库，一律经 service/repository。
3. **页面层不接触 SDK/Prompt**。
4. **先轻量后增强**：数据存储与检索都先上最简方案，接口预留替换位。
5. **数据源保持只读可 diff**：笔记文件不被程序回写。

---

## 二、当前状态

### 2.1 模块与能力

| 模块 | 状态 | 说明 |
|---|---|---|
| **首页（今日待办）** | ✅ 可用 | `GET /api/today` **只读聚合**。继续学习项（已开始且未学完的公开课 `learn_day`、进行中自建课 `course_lesson`）按最近活动从 10 起排序；到期学习错题 `wrong_due` 为 30；自建课到期已掌握点 `recall_due` 为 35（来自 `custom_course_recall`，`pending` 且 `due_date <= as_of`）；公开课到期知识卡 `review_due` 为 40。错题与公开课知识卡的优先级不变。未打开过的公开课不产出 `learn_day`。`platform` 段仍是 `agent-learning`（`total_days=25`）。`href` 由前端映射。★ 端点用裸 `get_current_user`；讲义状态走 `get_lesson_status`。待办只跳转、不打卡（ADR D26 / D37 / D38）。首页采用短卷首；主讲与到期复习分栏，其余在学为列表，已开启的专项接在主讲之后。模块入口仍在顶栏；背景图可切换（ADR D40 / D48） |
| **大屏展示 `/showcase`** | ✅ 可用 | 免登录公共页，不请求任何接口。提问 20 秒 → 揭晓讲解 15 秒，两门公开课（Java 基础 12 天、Agent Day 1–4）的静态题库交替轮播；右栏课程路线 + 扫码注册。画布 1920×1080 等比缩放，防烙印偏移，每日 4:00 整页刷新。题库与原文一致性由 `scripts/test-showcase-items.mjs` 校验（ADR D39） |
| 通用对话 | ✅ API 保留 | 导航不再进入。`/chat` 只跳到 `/theater`。聊天 API、多行输入和称呼规则仍在；课程内单轮教练不经过这里（ADR D54） |
| **实战剧场** | ✅ 一期可用 | 顶栏「实战剧场」。固定案例「有引用，为什么还答错？」人工发布后可开始、续做、放弃和规则复盘。前置是公开课 `agent-learning` 小测通过第 4 天；未达到只给学习入口，不返回讲义正文。每用户每案例至多一局进行中。完成不改课程、错题、复习或今日待办。不调用模型（ADR D54） |
| 行测 | ✅ 可用 | PracticeAgent（对话旁路，非默认主路径） |
| **考公专项 `/exam`** | ✅ 正式训练内容已发布 | 可选河南省考资料分析路径：三节点地图、诊断、周预览确认、今日预算、固定判分、分级提示、延迟新题、周检与显式减量/恢复。任务完成与能力证据分开。只有确认计划后首页增加 `exam_session`（优先级25），GET始终只读。三微课/60原创题已按用户人工审核确认经CLI发布，以逐项哈希清单核验可用性。AI教练按需单轮，不影响无模型学练（ADR D47）。今日目标与顺序任务在左，能力证据与已存计划在右；完整地图、周安排和记录通过页签切换（ADR D48）。小白须知 `/exam/guide` 是可选只读页，正文已由 `fdd` 确认人工审核并经 CLI 发布，以整包哈希核验；2026 报名及笔试日期已过后仅为流程例子；阅读不进今日待办（ADR D53）。`/exam/resources` 提供花生十三本人账号的补充资料入口；增长与基期学习任务可按需选看，不计完成或能力证据。三篇本站原创增强讲义已由 `fdd` 确认审核并经CLI发布为版本2，60题及题目审核记录保持原样；新安排读取增强稿，已有任务保留原讲义快照（ADR D55）。 |
| 申论 | ✅ 可用 | EssayAgent（对话旁路，非默认主路径） |
| 学习计划 | ⚠️ 后端可用、无独立页 | `POST /api/plan/generate` 可落库；**聊天下拉已去掉「学习计划」**（CHG-038），避免名实不符。暂不新增页面 |
| 错题复盘 | ✅ 可用 | ReviewAgent + LLM 分析 + 落库；筛选项含「自定义课程」「大模型学习」「Java 基础学习」（CHG-038 / CHG-021 / CHG-046） |
| **公开课** | ✅ 可用 | 顶栏「公开课」。既定课走 `docs/public-courses/` + ingest，`course_slug` 隔离（CHG-046）。现有两门：`agent-learning`（大模型 Agent，25 天公共讲义齐全）与 `java-basics`（Java 基础 12 天，不生成）。`/ai-learning` 301 到 `/public-courses/agent-learning`。检索桶 `(user_id, course_slug)`。已有进度或播种标记且未学完时进入今日待办。首次满分才把当天知识卡间隔前进一格；未满分不改已有卡的间隔、到期日和本次薄弱标记，显式交卷会补建缺失复习卡。复习先回忆后自评，按记得/模糊/忘记调度，同日及并发重试幂等。选择题有答案时确定性判分，模型结果校验题号与字段后写入；问答检索始终按当前教学上限过滤。Agent 课使用 v4 的 25 讲只读项目契约：每讲一个核心产物，Mock 必修与真实模型扩展分开，实战自评、迁移任务及阶段验收单独呈现；旧版自评保留但须重新核对验收项（ADR D43 / D44）。公共讲义覆盖时，阅读、出题、判分与教学检索使用公共稿，不混入同日旧 gen: 卡；私有原稿与学习记录保留，未覆盖时沿用生成流程（ADR D45）。下一天讲义开头只读列出上一天未掌握错题。策略说明只有「进入下一天」和「留在今天」两档（ADR D42）。Agent 课离线练习按 JDK 17、`--release 17` 编译；JDK 17 的 `HttpClient` 还不是 AutoCloseable，示例不把它放进 try-with-resources。契约版本仍是 4。公共讲义已是扩写稿，目录 `content_version` 为 5（CHG-062）。看板默认当前天；路线和教练常驻，正文按讲义 / 实战自评（有契约时）/ 小测 / 到期复习切换。隐藏讲义暂停阅读门禁，当前天的作答保持挂载（ADR D48）。桌面侧栏支持右边框拖宽、教练上边框拖高、键盘调整与双击恢复；尺寸在本机记忆，两类课程共用（ADR D49） |
| **自定义课程** | ✅ 可用 | 顶栏文案「自建课」。主题出大纲 / 按天讲义与小测 / **2/3 过关** / 本课问答。小测错题的 `next_review_date` 为本地明天，到期后进今日待办。答对的题 7 天后以 `recall_due` 回到今日待办（还记得则拉长间隔，没记住则明天再出现）。确认前在天数列表上方展示总天数、每日分钟，以及未填描述和身份时按通用初学者安排。讲义同一次生成 3 道备用题；未通过的交卷只替换做错的位置，通过后不换题。下一天开头只读列出上一天未掌握错题（ADR D42）。CHG-038：新建默认只问主题；大纲主按钮「开始学习」；审查/质检默认收起；**小测答错写入错题本**（`module=自定义课程`）。CHG-040：materials 模式大纲注入**资料块索引 + 开头节选**，`days[].material_refs` 驱动讲义**按图索骥**（BM25 补足）。CHG-041：大纲预览展示每天依据的资料块。CHG-042：当前学习天可**整单重生成**讲义（同步、失败保留旧稿、重置该天小测）；进程启动把残留 `generating` 收成可重试的失败态。CHG-044：lg 以下侧栏改为覆盖式「大纲 / 教练」抽屉。书架支持状态筛选、真实进度与菜单删除确认；看板默认当前天，正文按讲义 / 小测 / 到期回忆切换，隐藏讲义暂停计时（ADR D48）。桌面侧栏支持右边框拖宽、教练上边框拖高、键盘调整与双击恢复；尺寸在本机记忆，两类课程共用（ADR D49） |
| **生成内容 AI 审查** | ⚙️ 可用（需配置） | 由**第二家模型**审查大纲 / 讲义 / Day N+1 的语义质量，结论**仅建议、不门控、不自动重生成**（CHG-026）；支持**按审查意见修订**：原文 + issues 回喂主模型定向改稿，修订成功即清旧结论，形成「审 → 改 → 再审」手动循环（CHG-027）。CHG-042：大纲审查注入资料块索引、讲义审查注入本天 refs 标题，**不注入全文、不改 REVIEW 四时钟**。★ 需在 `backend/.env` 填 `REVIEW_LLM_*`；**未配置时三处都不渲染按钮**（详情 GET 的 `ai_review_available=false`），接口直接调用会 503 |
| **用户与额度** | ✅ 可用 | 两级角色（普通用户 / 管理员，硬编码菜单）；每用户每月 100 万 token 默认额度，主模型与审查模型共用；超额 429；管理员可代开账号、改额度、停用；提权只走 CLI（CHG-033）。CHG-041：顶栏/首页显示「大约还能生成 N 讲」（1.5 万 token/讲）；管理员页仍显示 token |

Agent 公开课的离线内容审计保留完整卡身份与标题、双口径长度和人工证据记录；现有质量门自动执行确定性回归。正文篇幅只提示，原始单卡上限与已扩写证据定位为硬检查；教学质量仍需人工验收。

### 2.2 数据表

| 表 | 用途 | 来源 |
|---|---|---|
| `wrong_questions` | 错题本 | CHG-000（既有） |
| `user_profiles` | 用户画像 | CHG-000（既有） |
| `study_plans` | 学习计划 | CHG-000（既有） |
| `ai_learning_chunk` | 公开课知识卡；唯一键含 `course_slug` | CHG-001 / CHG-046 |
| `ai_learning_progress` | 学习进度与 `practice_evidence` 实战自评；`(user_id, course_slug, day)` 唯一 | CHG-001 / CHG-046 / CHG-057 |
| `ai_learning_review` | 间隔复习调度 | CHG-001 |
| `ai_learning_generated_day` | 按需生成的 Day 课程与审核状态（`(user_id, course_slug, day)` 唯一，不参与检索）；含 **`ai_review` / `ai_reviewed_at` / `ai_review_model`** | CHG-023 / CHG-026 / CHG-046 |
| `ai_learning_course` | 既定公开课目录（ingest 写入，API 只读） | CHG-046 |
| `ai_learning_seed` | 按课播种标记（替代 `users.seeded_at` 作为第二门课判据） | CHG-046 |
| `custom_course` | 自定义课程主表；含 **`outline_ai_review` / `outline_ai_reviewed_at` / `outline_ai_review_model`**；**`error_message` / `generating_started_at`**（大纲异步生成，CHG-035） | CHG-015 / CHG-026 / CHG-035 |
| `custom_course_material` | 自定义课程资料原文 | CHG-015 |
| `custom_course_chunk` | 自定义课程检索单元 | CHG-015 |
| `custom_course_lesson` | 自定义课程按天讲义与小测；含 **`ai_review` / `ai_reviewed_at` / `ai_review_model`**；**`quiz_spares`**（按题号对齐的备用题，已有行可为 NULL，按空列表） | CHG-015 / CHG-026 / CHG-054 |
| `custom_course_progress` | 自定义课程进度与成绩 | CHG-015 |
| `custom_course_recall` | 自建课答对题的召回调度（7 → 15 → 30）；与错题本分表 | CHG-049 |
| `users` | 账号；含 **`monthly_token_quota` / `token_used_month` / `token_usage_month`**（月额度快照） | CHG-010 / CHG-033 |
| `exam_plan` | 专项目标与周预算快照、版本、确认键；同用户至多一个active计划 | CHG-064 |
| `exam_task` | 用户私有任务/题版本快照、状态、原到期日、结果注解；任务键唯一 | CHG-064 |
| `exam_attempt` | 逐题不可覆盖证据、提示/重复/计时/争议/来源与错题关联；提交重试唯一 | CHG-064 |
| `llm_usage_event` | LLM 调用 token 流水（管理员对账） | CHG-033 |
| `theater_run` | 实战剧场对局；同用户同案例至多一局 active | CHG-072 |
| `theater_event` | 证据、提示、选择、推进与完成事件；请求号在属主范围唯一 | CHG-072 |

当前 22 张业务表由 Alembic 管理，HEAD 为 `20261012_0001`。三类生成记录有 `generation_version` / `execution_token`，用量流水有唯一非空 `call_id` 幂等约束；历史 NULL 调用标识允许保留。公共/私有卡、active 专项计划和进行中的剧场对局使用 PostgreSQL 部分唯一索引。原 SQL NULL 审查字段与备用题按明确迁移规则归一化，其他可空字段的 SQL NULL 保留。

### 2.3 待办与阶段规划

| 阶段 | 内容 | 状态 |
|---|---|---|
| P0 | 大模型学习：模型 + 解析 + ingest + 检索 | ✅ 完成（CHG-001） |
| P1 | Prompt + AiLearningAgent + `/api/ai-learning/ask` | ✅ 完成（CHG-003） |
| P2 | 进度/路线/小测判分落库/间隔复习调度 | ✅ 完成（CHG-004） |
| P3 | 前端 `/ai-learning` 看板 + 聊天页模块下拉 | ✅ 完成（CHG-005） |
| P3.5 | 「学」的入口：`/lesson` 接口 + 学习内容阅读面板 + 自研 Markdown 渲染 | ✅ 完成（CHG-008） |
| P3.6 | 看板布局改造：提问面板常驻左侧栏，正文独立滚动轴 | ✅ 完成（CHG-009） |
| P4 | 向量检索替换 | ❌ 关闭（CHG-053）：BM25 够用，且限制数据外发面（ADR D2）；`search()` 替换位保留 |
| **P4.5** | **Day N+1 按需生成**：满分通过后生成下一日课程（私有 → 待审 → 确认生效） | ✅ 完成（CHG-023）。「生成物晋升公共课 CLI」已关闭（CHG-053）：公开课走 `docs/public-courses/`（ADR D35） |
| **P5** | **用户登录与多用户数据隔离**（13 个隔离风险点 L1-L13 全部修复） | ✅ **已落地实现并验证通过**（CHG-010） |
| **P6** | **自定义课程**：主题出大纲 → 确认 → 按天生成讲义与小测 → 2/3 解锁 → 本课问答 | ✅ **已落地实现并验证通过**（CHG-015） |
| **P7** | **生成内容 AI 审查**：第二家模型审查大纲 / 讲义 / Day N+1（仅建议，不门控） | ✅ 完成（CHG-026）；**按意见修订**手动闭环（CHG-027）；讲义整单重生成（CHG-042）。自动/批量审查已关闭（CHG-053，与 ADR D24 冲突） |
| **P8** | **前端设计系统（视觉统一）**：设计 token + 手写零依赖 UI 原语 + 全局顶栏骨架 | ✅ **可用**。共享雾青纸面主题：青绿主行动、墨绿文字、米白纸面；首页短卷首、插画书签主讲、大数字复习区。新浏览器默认雾青山水，已保存背景继续生效。系统字体、纯浅色与零新增组件依赖（ADR D50） |
| **P9** | **用户 Token 额度 + 两级角色菜单**：月额度记账与超额拦截；管理员用户管理 | ✅ **一期完成**（CHG-033；依据 `docs/specs/2026-09-17-quota-and-admin-roles-design.md`）。角色表/菜单树、分池计费、人民币计价明确不做 |
| **P10** | **生成等待异步化**：大纲 / 讲义 / Day N+1 生成改为后台任务 + 轮询 | ✅ **一期完成**（CHG-035；依据 `docs/specs/2026-09-17-async-generation-design.md`）。缩短讲义、关闭思考模式（方案 A）与修订异步化明确不做 |
| **P11** | **首页行动化（今日待办）**：`GET /api/today` 只读聚合 + 首页行动清单 | ✅ **一期完成**（CHG-037）。CHG-048 起只为已开始未学完的公开课产出 `learn_day`，到期学习错题进待办（ADR D37）。打卡/勾选、连续学习天数、`?day=N` 深链明确不做（ADR D26） |
| **P12** | **通用自建课作为产品主任务**：入口改锚 + 缩短开课 + 小测错题接入 | ✅ **一期完成**（CHG-038；依据 `docs/plans/2026-09-17-custom-course-north-star.md`）。跳过大纲确认、删除 `/ai-learning`、把平台课满分改成 2/3、对话人设去「胡小冬」明确不做 |

本机使用 Docker PostgreSQL 17.11、独立命名卷，仅监听 `127.0.0.1:5432`。20 表 / 187 行 / 4 账号已导入并核对，备份恢复验证通过；应用已切换受限 DML 角色，原 SQLite 保留。
生产配置必须使用 PostgreSQL；启动只读校验 Alembic HEAD。单 API / 单 worker，连接池 5 + 5、等待 10 秒；模型等待与 SSE 不持有数据库事务。业务日期按上海时区，数据库会话 UTC。额度月切与流水原子记账，生成结果按版本及执行标识提交。M2 的硬额度预留、持久化任务与多实例尚未实施。操作见 [本地数据库说明](docs/postgresql-local.md)。

> ✅ **系统现已支持多用户**：每个账号拥有独立的学习进度、小测成绩、错题、复习调度与私有资料。
> CHG-010 审计并修复了 13 个风险点（含错题本按 ID 越权、检索索引跨用户泄漏、`ingest --rebuild` 抹数据等）。
>
> ⚠️ **部署前必读（新增两项配置）**：
> 1. 后端 `backend/.env` 必须有 `AUTH_SECRET_KEY`（缺失时后端**拒绝启动**）；
>    前端 `frontend/.env.local` 必须有**同值**的 `AUTH_SECRET_KEY`（用于 Cookie 乐观验签）。
> 2. 内网 http 部署需设 `SESSION_COOKIE_SECURE=false`，否则浏览器不回传 Cookie
>    （表现为「登录成功但仍未登录」，且日志无报错）。
>    JWT 与 Cookie 有效期同源：后端 `AUTH_TOKEN_TTL_HOURS` 默认 **24**，BFF 用登录/注册响应的 `expires_in` 写 Cookie `maxAge`（CHG-045）。
> 3. **拉取本版代码后旧 SQLite 需执行 `python -m scripts.sync_schema`**：CHG-026 给 3 张表加了
>    9 个 `ai_*` 列，而 `create_all()` 不给已存在的表补列（漏跑的症状是读取详情时报
>    `no column named outline_ai_review`）。
> 4. **生成内容 AI 审查需要 `REVIEW_LLM_*` 三项**（独立厂商，见 CHG-026）。缺省留空即可：
>    审查接口返回 503、前端**不渲染**「AI 审查」按钮，**不阻断后端启动**，也无需回退代码。
> 5. **CHG-032 是纯前端改造**：部署只需重新构建前端（`npm run build`），
>    **不需要跑 `sync_schema`、不需要新增任何配置项**。唯一改动的是 `frontend/app/globals.css`
>    的 token 与各页面样式。前端本地验证命令见该条目「验证证据」。
> 6. **CHG-033 用户额度与管理员**：旧 SQLite 拉取后需 `python -m scripts.sync_schema`（`users` 三列 +
>    新表 `llm_usage_event`）。再用 `python -m scripts.set_admin --username <你的账号>` 指定
>    首位管理员，否则所有人仍是普通用户、看不到「用户管理」。无需新环境变量。
> 7. **CHG-035 生成等待异步化**：旧 SQLite 拉取后需 `python -m scripts.sync_schema`（`custom_course` 新增
>    `error_message` / `generating_started_at`）。漏跑的症状是创建课程时报
>    `no column named error_message`。无需新环境变量。
> 8. **CHG-037 首页今日待办是纯只读聚合**：**不需要** `sync_schema`、**不需要**新环境变量，
>    只改了 BFF 白名单（`ALLOWED_PREFIXES` 追加 `today`）与首页。重建前端 + 重启后端即可。
> 9. **生产构建不再请求 Google Fonts**（系统字体栈）。本地质量门：`powershell -ExecutionPolicy Bypass -File scripts/verify.ps1`（不含需已启动服务的 `verify_*.py`）。
> 10. **带日期后缀的数据库备份不得入库**（`.gitignore` 含 `*.db.bak-*`）。当前树已去掉 `exam_agent.db.bak-20260916`；远端历史仍需管理员单独清理（见 `docs/BUGFIX_LOG.md`）。
>
> ⚠️ 历史数据已迁移：原 `default` 用户的数据归属到账号 **`huxiaodong`**（密码需重新设置/已由迁移脚本设置）。
>
> 方案见 `docs/plans/2026-09-11-user-auth-and-data-isolation-plan.md`（v2）。详见 CHG-010。

---

## 三、改动日志（倒序）

### CHG-077 — 首页主卡讲清「今天学什么」，复习与专项收进右列

| 项 | 内容 |
|---|---|
| **日期** | 2026-12-09 |
| **范围** | `/api/today` 契约（`TodoItem`）、首页今日功课版式 |
| **动机** | 首页只显示课程名，看不出今天这一讲讲什么；右卡留白与通栏专项让首屏必须滚动 |
| **改动** | ① `TodoItem` 增补 `lesson_title` / `lesson_summary` / `quiz_question_count`（只读聚合，不触发生成）；② 主卡标题改讲义主题、补三步流程、进度收进卡内底栏；③ 复习卡改显式按钮与零态文案，考公专项收进右列并带状态徽标 |

**取舍：** 只增只读字段，未改生成链路、prompt 与表结构；书封插画与通栏专项卡按原型移除；顶栏、逾期天数、刷新、行内状态徽标与学习路线内联展开全部保留。摘要来源为当天练习目标标题（公开课）与大纲首条目标（自建课），均不新增生成。

**验证：**
```text
$ ../.venv/Scripts/python.exe tests/test_today_service.py   exit 0
$ node ./node_modules/typescript/bin/tsc --noEmit            exit 0
```
新增摘要场景 7 条断言与既有只读定点全部通过；1280 与窄屏真机截图核对版式无溢出、按钮命中 44px。

**遗留：** 无。无需 `sync_schema`（未改表结构）。

### CHG-074 — 将人工确认的三节增强讲义发布到资料分析专项

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-15 |
| **范围** | 考公专项三节点微课正文与人工发布记录 |
| **动机** | 用户确认增强稿审核完成，审核人 `fdd`，使已审正文进入正式训练 |
| **改动** | 正式内容包与三节微课升级为版本2；只签发 reading/growth/base 的新哈希，保留60题及其审核记录 |

**发布依据：** 用户明确回复“审核完成，审核人fdd”。正文与送审稿一致，仅移除“待人工核验”显示标签。沿用ADR D47/D55；来源与原创边界见 [选材记录](docs/research/2026-10-15-huasheng13-materials.md)。

**生效范围：** 新安排的任务读取增强稿，已有任务保留原讲义快照。发布只写内容文件与清单，不操作数据库或重排计划。资料导航同步显示已发布。

**验证：**（Python命令在 `backend/` 执行）
```text
../.venv/Scripts/python.exe -B -m scripts.exam_content --publish --reviewer fdd --confirm-human-review --question-ids --lesson-ids reading growth base
exit 0；结构与算术校验通过，只更新三节微课的人工发布记录。
../.venv/Scripts/python.exe -B -c "from app.services.exam_content import exam_content; p=exam_content.load(); assert len(p['questions'])==60 and len(p['lessons'])==3 and p['unpublished_count']==0; assert all(l['version']=='2' for l in p['lessons'].values()); print('3 released v2 lessons and 60 questions available')"
exit 0；正式加载器返回三节版本2讲义及全部60题。
```

发布前后定点比较确认题目、题目审核清单及其余包字段不变；三节正文哈希匹配、审核者均为 `fdd`，教学正文与送审快照一致。资料页单文件ESLint退出0；本轮不涉及后端运行代码或数据库变更，未重复全量回归与构建。

### CHG-073 — 为资料分析专项接入可追溯的花生十三资料入口

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-15 |
| **范围** | 考公专项补充资料导航、学习任务选材与待审讲义 |
| **动机** | 按当前三节点选择相关资料，区分作者公开入口、课程目录与未经核验的第三方讲义 |
| **改动** | 登录后可读 `/exam/resources`，未开计划也可进入；增长与基期的学习任务折叠展示本人账号相关投稿。三篇本站原创增强讲义另存待审，不替换已发布内容 |

**取舍：** 仅核对页面元数据，未逐段核对视频或取得完整官方PDF；选材结论见 [检索记录](docs/research/2026-10-15-huasheng13-materials.md)，正文见 [待审包](docs/content-drafts/huasheng13-data-foundations/README.md)。ADR D55。

**验证：**（前端命令在 `frontend/`，Python命令在 `backend/`）
```text
& 'C:/Program Files/nodejs/node.exe' ./node_modules/typescript/bin/tsc --noEmit
exit 0；新增路由与组件类型检查通过。
& 'C:/Program Files/nodejs/node.exe' ./node_modules/eslint/bin/eslint.js .
exit 0；前端lint通过。
$scripts=@('markdown-blocks','material-refs','material-validation','reading-gate','exam-drafts','showcase-items','bff-redirects'); foreach($s in $scripts){ & 'C:/Program Files/nodejs/node.exe' --experimental-strip-types "scripts/test-$s.mjs"; if($LASTEXITCODE -ne 0){exit $LASTEXITCODE} }
exit 0；现有七组前端回归通过。
../.venv/Scripts/python.exe -B -m scripts.exam_content --directory ../docs/content-drafts/huasheng13-data-foundations
exit 0；候选包3微课、60题的结构与算术校验通过，不等于人工审核。
& 'C:/Program Files/nodejs/node.exe' ./node_modules/next/dist/bin/next build
exit 0；生产构建包含需登录的 /exam/resources 路由。
```

生产构建首次因受限环境SWC绝对路径解析拒绝访问而退出1，获准扩大本地构建权限后，同一命令重跑通过。本轮不涉及后端运行代码，未运行数据库回归。

**遗留：** 完整官方讲义正文尚未取得；三篇原创增强讲义需真实人工核验后，仅合并微课并经CLI发布。正式题包与发布清单保持原样。

### CHG-072 — 用可保存的实战剧场替换导航里的智能对话

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-12 |
| **范围** | 实战剧场案例、对局与事件、顶栏入口 |
| **动机** | 通用多轮对话不适合「读证据、做选择、留下判断」 |
| **改动** | 只发布「有引用，为什么还答错？」；选择、续做和复盘按固定规则落库。`/chat` 只跳到 `/theater`，聊天 API 保留 |

**取舍：** 不做模型追问、第二个案例和按幕分支。未达前置只返回学习入口。完成不改课程、错题、复习和今日待办。方案见 `docs/specs/2026-10-12-practice-theater-design.md`。ADR D54。

**验证：**
```text
$ .venv\Scripts\python.exe tests\test_theater.py
exit 0；27 条路径的结局与证据时机符合固定规则，重试、越权和只读 GET 通过
```

**遗留：** 已有库由迁移账号执行 `python -m alembic upgrade head`。AI 追问未做。

### CHG-071 — 考公专项增加只读的河南省考小白须知

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-12 |
| **范围** | 考公专项只读须知 |
| **动机** | 小白需要先看懂报名流程和选岗方法，再决定是否开始资料分析训练 |
| **改动** | ① 未开计划也能打开 `/exam/guide`。② 正文未人工发布时只显示尚未核对，已发布才返回五节说明和带来源的年度事实。③ 2026-03-15 之后，报名和笔试日期标为流程例子；阅读不写训练记录，不进今日待办。 |

**取舍：** 只解释河南省考流程和读表方法。不做职位库、实时报录比和模型生成政策。须知与资料分析题包分开，内容包损坏不影响训练接口（ADR D53）。`fdd` 已确认人工审核完成并明确授权 CLI 发布，正式 `release.json` 已写入；回归使用临时副本，不依赖仓库正文是否发布。

**验证：**
```text
$ ../.venv/Scripts/python.exe -B -m scripts.exam_guide --publish --reviewer fdd --confirm-human-review
exit 0；按审核者明确授权写入正式发布记录。
$ ../.venv/Scripts/python.exe -B tests/test_exam_guide.py
exit 0；内容约束、发布门禁和上海日期通过。
$ ../.venv/Scripts/python.exe -B tests/test_exam_learning.py
exit 0；须知读取不改计划、作答和首页待办。
$ powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 1；本机没有脚本写死的 Node 路径，质量门没有开始跑测试。
```

用本机 `C:\Program Files\nodejs\node.exe` 重跑同一套前端步骤后，类型检查、lint、前端脚本和 `next build` 均退出码 0，构建包含 `/exam/guide`。随后的全量后端回归在未修改的 Agent 讲义标题冻结检查失败，须知文件不在该检查范围内。

**遗留：** 结构字段类型与文件编码损坏的异常收口仍待修复（本次代码审查发现）。不需要数据库迁移。

### CHG-070 — 本机迁移到 PostgreSQL，约束与并发写入进入数据库

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-11 |
| **范围** | 业务持久化、生成状态机、用量契约、本机运行与回归隔离 |
| **原因** | SQLite 专用结构维护和长事务无法支撑 PostgreSQL 下的一致导入与并发写入 |
| **结果** | 本机应用使用受限 PostgreSQL 角色；账号、课程、学习记录与用量完整保留 |

**结构与配置：** 引入 psycopg 3 / Alembic，静态基线及并发 revision 管理 20 表。
应用启动校验 HEAD，不自动建表；生产配置拒绝 SQLite。管理员与 DML 应用角色分离。
三类生成记录增加版本与执行标识，用量增加调用标识；部分唯一索引显式支持 PostgreSQL。
连接池有界，数据库 UTC / 业务日期上海时区；旧 SQLite 维护工具拒绝 PostgreSQL。

**写入契约：** 额度月切、计数和幂等流水在同一短事务内；模型与 SSE 等待释放数据库会话。
生成抢占与结果提交校验状态、版本和执行标识；确认、审批、交卷与回忆更新有并发保护。
公共发布保留卡 ID，拒绝删除被引用的旧卡；课程删除按依赖顺序，超长生成字段明确拒绝。
M1 仍为单 API / 单 worker、进程内后台任务；硬额度预留与持久化 Worker 留给 M2。
BFF 尾斜杠重定向修复另见 `docs/BUGFIX_LOG.md`。

**迁移：** 一致只读快照经严格预检、单事务导入、逐字段摘要核对和 18 个序列校准。
正式库 20 表 / 187 行 / 4 账号；4 个已盘点的历史 SQL NULL 归一化，13 个缺列默认单元格补齐。
原 SQLite 哈希未变；逻辑备份在临时库恢复后核对通过，专用登录写入探针已清理。
前后端已运行于本机 3000 / 8000，认证及模型配置保留；未执行云部署或 M2。
操作与回退边界见 [本地运维](docs/postgresql-local.md)，证据见 [执行记录](docs/plans/2026-10-11-postgresql-local-execution.md)。

**验证（根目录，命令 → 退出码 → 结论）：**

- `powershell -ExecutionPolicy Bypass -File scripts/verify.ps1` → 0 → 前端质量门与 38 后端脚本通过。
- `.venv/Scripts/python.exe backend/tests/test_postgresql_fixture_validation.py` → 0 → 8 项 bootstrap / 清理故障测试通过。
- 在 backend 执行迁移 / 核对 CLI（显式环境变量参数，见运维说明）→ 0 → 正式摘要、序列与备份恢复一致。
- `.venv/Scripts/python.exe backend/_backup/postgresql-cutover-20261011-183958/application-cutover.py <快照路径>` → 0 → Cookie / 401 / 404 / 普通写入 / 清理后全库核对及服务就绪通过；此一次性操作已执行，不供日常重跑。

### CHG-069 — 准备本地 PostgreSQL，供后续迁移验证

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-11 |
| **范围** | 本地数据库运行配置与迁移准备 |
| **动机** | 用户要求先安装数据库，在本地完成迁移后再考虑托管部署 |
| **改动** | 官方 PostgreSQL 17 Docker 服务、独立持久化卷、仅本机连接；随机管理员密码保存到 Git 忽略的本地环境文件；健康检查及重启恢复 |

**取舍：** 沿用既有迁移计划的 PostgreSQL 17 主版本，安装实测为 17.11。只准备空库，应用适配与数据导入待后续执行（ADR D51）。操作见 [本地数据库说明](docs/postgresql-local.md)。

**验证：**
```text
$ docker compose -f compose.postgresql.yml config -q
exit 0；Compose 配置有效，凭据文件经 git check-ignore 确认被忽略。
$ docker compose -f compose.postgresql.yml up -d --wait
exit 0；容器健康，仅监听 127.0.0.1:5432，宿主机 TCP 连接成功。
$ docker exec -i exam-agent-postgres sh -c 'export PGPASSWORD=$POSTGRES_PASSWORD; exec psql -h 127.0.0.1 -U $POSTGRES_USER -d $POSTGRES_DB -v ON_ERROR_STOP=1'
exit 0；按操作说明传入 SQL，密码连接、临时表写读及回滚成功，UTF8/UTC，业务表为 0。
$ docker compose -f compose.postgresql.yml restart postgres
$ docker compose -f compose.postgresql.yml up -d --wait
exit 0；重启后健康，原数据库与账号可连接，命名卷挂载正确。
```

**遗留：** 后端驱动、结构适配、应用账号拆分及 SQLite 导入尚未执行；此步不运行 sync_schema。

### CHG-068 — 按确认原型统一雾青纸面主题与首页主次

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-10 |
| **范围** | 前端共享视觉主题、首页布局、浏览器背景偏好 |
| **动机** | 用户确认图片原型，要求将柔和环境色、纸张细节和清晰行动层次落实到页面 |
| **改动** | 青绿主色与墨绿文字、米白纸面；首页采用短卷首、插画书签主讲和大数字复习区；新增默认雾青山水并保留原有背景选项。 |

**取舍：**
- 日期、课程、Day、进度、复习与专项计数沿用现有接口，不写死原型示例数据或未提供的讲义标题；待办只跳转。
- 已保存的背景选择仍生效，新浏览器与失效自选图才回退雾青山水；手机收起大封面，导航进入菜单。两类看板的滚动、阅读门禁和侧栏调整沿用D17/D48/D49。
- 无API、数据库、模型流程、依赖或配置变更。素材与提示词见[设计记录](docs/specs/2026-10-10-mist-home-design.md)，视觉决策见D50。

**验证：**
```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/eslint/bin/eslint.js .
# 两项exit 0；类型与静态检查通过。
$checks = @('test-markdown-blocks','test-material-refs','test-material-validation','test-reading-gate','test-showcase-items','test-exam-drafts'); foreach ($check in $checks) { node "scripts/$check.mjs"; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
# exit 0；六项既有前端回归通过。
node ./node_modules/next/dist/bin/next build
# exit 0；生产构建通过。
$env:PLAYWRIGHT_MODULE='C:/Users/DEVTLOP05/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
$env:LAYOUT_SCREENSHOTS='D:/fdd/work/exam-agent/output/ui-mist'
node scripts/verify-learning-layout.mjs
# exit 0；五页面×五宽度、背景刷新记忆、插画与既有交互通过，无API写入或客户端异常。
```

**验证边界：** 浏览器使用隔离数据，不读写真实库、不调LLM；构建与浏览器验证在允许本地路径访问/回环的环境运行。无需schema同步。

### CHG-067 — 教练侧栏支持横向与纵向拖动扩展

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-10 |
| **范围** | 公开课与自建课桌面侧栏布局、浏览器尺寸偏好 |
| **动机** | 固定窄侧栏与课程路线分区使教练问答展示不足，用户要求拖边框向右或向上扩展 |
| **改动** | 共用可调整侧栏；右侧分隔线控制宽度，大纲/教练间分隔线控制高度。支持方向键、Home/End、双击恢复及刷新记忆。 |

**约束与取舍：**
- 默认宽280px、路线占剩余区34%；宽度260–640px且正文至少保留520px，路线与教练按可用高度限制。手机维持抽屉。
- 调整时不卸载问答面板，不丢当前输入或回答；正文仍是唯一页面级滚动轴。尺寸仅存本机 `exam-agent:learning-sidebar:v1`，存储不可用时本次调整仍有效。
- 无接口、数据库、模型调用、依赖或部署配置变更。产品决策见 ADR D49。

**验证：**
```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/eslint/bin/eslint.js .
# 两项 exit 0；类型与静态检查通过。
node ./node_modules/next/dist/bin/next build
# exit 0；生产构建通过。
$env:PLAYWRIGHT_MODULE='C:/Users/DEVTLOP05/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
node scripts/verify-learning-layout.mjs
# exit 0；两侧栏拖宽/拖高、限制、刷新记忆、键盘/重置及输入保留通过；五页面×五宽度无溢出。
```

**验证边界：** 浏览器 API 全用隔离数据，无真实库写入或付费模型调用；沿用上一改版的业务回归结果，本次仅改布局交互。

### CHG-066 — 按已确认原型落实卷首行动版与分面板阅读

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-10 |
| **范围** | 首页、自建课书架、两类课程看板、专项首页与阅读体验 |
| **动机** | 用户确认原型并要求落地；降低页面堆叠，让当前讲与下一步行动更清楚 |
| **改动** | 短卷首与主讲/复习分栏；书架状态筛选和进度；课程路线与教练常驻，正文页签切换；专项目标/任务与能力证据分区。 |

**约束与取舍：**
- 默认进入后端当前天；提交结果仍留在本日，确认后才推进。当前天切页签保留作答，隐藏讲义暂停计时和滚动判定。
- 保留 D17 正文滚动、D26 首页只读跳转与既有生成/质检/交卷/删除/计划确认流程；全部指标来自现有接口，无新增付费入口。
- 无运行时依赖、API、配置或数据模型变更；无需 schema 同步。本次产品组织决策记为 ADR D48。
- 实施与审查见 [计划](docs/plans/2026-10-10-learning-page-redesign.md) 和 [审查](docs/reviews/2026-10-10-learning-page-redesign-review.md)。

**验证：**
```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
# exit 0；后端回归、前端类型/lint/脚本与 Next 生产构建通过。
cd frontend
node scripts/test-showcase-items.mjs
# exit 0；17 条大屏题库与资料一致性通过。
$env:PLAYWRIGHT_MODULE='C:/Users/DEVTLOP05/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
node scripts/verify-learning-layout.mjs
# exit 0；五页面×五宽度及门禁暂停、答案保留、页签/抽屉、筛选/取消、空/待审状态通过。
```

**验证边界：** 浏览器使用隔离 API 数据、不调用 LLM、不写真实库；业务契约由后端回归覆盖。Windows 沙箱阻止本地 TestClient 请求与 Next 路径解析，完整质量门在允许本地回环的环境中通过。

### CHG-065 — 人工审核确认后开放考公专项正式训练内容

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-10 |
| **范围** | 考公专项公共内容发布与训练可用性 |
| **动机** | 用户确认人工审核已经通过，并明确授权发布正式训练内容 |
| **改动** | CLI发布全部60道原创题与3节微课；三个技能节点可用于诊断、规则计划和固定训练；发布清单绑定逐项内容哈希。 |

**发布依据与约束：**
- 人工审核通过由用户本次会话确认；未提供审核者姓名，发布记录如实注明，不虚构署名。
- 沿用ADR D47；保留原题文与版本，内容修改后对应审核哈希失效。
- 本次发布不创建用户计划或作答；用户仍须主动进入专项并确认周计划。
- 发布与复核说明见[内容包说明](docs/public-courses/henan-data-foundations/README.md)。

**验证：**
```text
cd backend
python -B -m scripts.exam_content --publish --reviewer "用户确认的人工审核（未提供审核者姓名）" --confirm-human-review
exit 0；60题/3微课结构与算术通过，正式发布清单已写入。
python -B -c "from app.services.exam_content import ExamContent; c=ExamContent().catalog(); assert c['available_questions']==60 and c['unpublished_count']==0 and all(s['available'] for s in c['skills']); print('60 questions / 3 skills available')"
exit 0；正式加载器识别60道可用题、0道未发布题，三个技能节点均开放。
```

**遗留：** 真实教练样例与自用观察仍待实际验证；本次无需schema同步、构建或重启。

### CHG-064 — 增加可选考公专项，固定学练与学习证据形成闭环

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-09 |
| **范围** | 专项计划/任务/作答契约、公共内容发布、同源BFF与首页只读待办 |
| **动机** | 考公聊天与手动错题掌握标记不能承接预算内执行、无提示首答和隔天新题证据 |
| **改动** | 独立三表与属主仓储；确认计划后创建一周任务；诊断/固定练习/分级提示/复习/周检共用逐题证据。`/exam`接入首页与顶栏；减量、恢复、下周均先预览再确认。可选教练仅显式收费解释。 |

**约束与取舍：**
- 每周先聚焦一个方法，三节点按先修证据推进；预算是上限，核验题不足减少任务。下周可提前预览，当前周结束后才能确认替换。
- 当天完成时间仍占预算；到期复习最多1/3，完成与刷新不能重置封顶；开始动作不能绕过今日清单。
- 中断至少7天提示可选3题起点检查，5分钟替代当天回忆；跨周恢复保留调整历史与当天已用预算。
- 独立、提示、重复、跳过和争议分开；同族换数字仅报告近迁移，普通错题掌握为人工自评。
- 读取不播种、不月切、不生成；题/答案/计划无模型权限；未提交不返回答案。
- 新三表及索引由启动建表，未改旧列；沿用原鉴权/额度/BFF，无新增依赖。
- 三微课/60题是AI辅助原创待审稿，算术检查不代替人工审核；尚未生成正式release清单。
- 3天人工观察、真实教练样例与两周自用效果仍待实际验证。

**验证：**
```text
cd backend; python -B tests/test_exam_learning.py
exit 0；21项临时空库回归覆盖预算/只读/隔离/幂等/中断/耗尽/模型失败。
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 0；后端回归、前端类型/Lint/草稿回归及生产构建通过。
```
原预生成测试的答案字母硬编码随课程维护失效，已改为读取副本判分键，不改课程业务。
细节：[实现契约](docs/specs/2026-10-09-exam-learning-implementation.md) · [验收记录](docs/reviews/2026-10-09-exam-learning-review.md)。

### CHG-063 — 选择题先修：Java 课启用确定性判分，Agent 课重排选项与答案字母

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-09 |
| **范围** | 公开课小测判分（`agent-learning` / `java-basics`）/ 出题与审查提示词 |
| **动机** | Agent 课 72 道选择题正确项 43 次为最长选项，答案字母也有规律可猜；Java 课无答案，全部交模型判分，判分不稳定 |
| **改动** | ① Agent 课 72 道选择题重写干扰项为真实误解，选项长度拉平，正确字母按固定种子打乱（A/B/C/D 各 18）；`course-contract.json` 的 `quiz_rules.answer` 同步更新，解析与正确项语义不变。② Java 课 24 道选择题重排选项，新增 `docs/public-courses/java-basics/quiz-rules.json` 作为答案表（每讲两道选择题字母不同）。③ `learning_contract.public_quiz_rules` 对 `java-basics` 读该答案表，选择题改为确定性判分。④ 讲义生成、自定义课讲义与讲义/Day N+1 审查提示词增加「选择题质量」规则（选项长度、干扰项、字母分布，审查侧只提示不门控）。 |

**取舍：** Java 答案由作者编写、未经真人教师复核，属于判分依据，上线前应由教师过一遍。Agent 课仍有 3 题正确项比最长干扰项长约 15% 以上（D09Q3、D11Q3、D21Q1）、Java D11Q1 同样偏长，已接受，未再改稿。Agent 课 D04Q1 由两问压成一问，解析里仍提到的「精确代码关键词搜索」不再被本题考察。Java D03Q1 的干扰项用「基本类型值传递、对象引用传递」的明显错误表述替换，因为正确项要写成精确的「一律值传递」。契约版本仍是 4，公共讲义 `content_version` 不变，不影响已作答记录。

**验证：**
```text
$ cd backend; python tests/test_learning_quality.py
exit 0；23 项全部 OK（含新增的 Java 答案表与讲义选项一致性回归）。
$ cd backend; python tests/test_ai_learning_parser.py ; python tests/test_generated_day_validate.py ; python tests/test_public_course_slug.py ; python tests/test_generation_review.py ; python tests/test_lesson_service.py ; python tests/test_quiz_progression.py
exit 0；全部通过。
$ cd backend; python -m scripts.ingest_ai_learning --slug agent-learning --check
exit 0；226 卡 upsert，reviews_created=0。
$ cd backend; python -m scripts.ingest_ai_learning --slug java-basics --check
exit 0；96 卡 upsert，reviews_created=0。
```

### CHG-062 — 发布 Agent 课扩写讲义，学习页改读新稿

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-09 |
| **范围** | Agent 公开课讲义 / 目录版本 |
| **动机** | 75 个知识点已写进源稿，学习页仍在读 2026-09-30 入库的旧卡 |
| **改动** | ① 目录 `content_version` 从 4 升到 5，按稳定锚点增量更新公共卡。② Day 17 知识点 3 写明：同时使用 DAG 和状态机，也不会自动消除外部写入的重复效果。③ 学习进度、复习、私有稿和题目答案保持原样。 |

**取舍：** 课程契约版本仍是 4。75 点保持 expanded，不记成人工验收。阅读仍用公共稿（ADR D45）。

**验证：**
```text
$ powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 0；后端测试、前端检查与生产构建通过。随后只重跑了概念内容测试。
$ cd backend; python -m scripts.ingest_ai_learning --slug agent-learning --check
exit 0；公共 226 卡增量更新，progress_upserted=0，reviews_created=0，公共卡 ID 不变。
```

**遗留：** `check_agent_concept_content --final` 仍因 75 点未验收而退出 1。不需要 `sync_schema`。其他机器先备份再增量导入，并重启后端。

### CHG-061 — Agent 课离线练习改为按 JDK 17 编译

| 项 | 内容 |
|---|---|
| **日期** | 2026-10-04 |
| **范围** | Agent 公开课离线练习 / 课程契约环境说明 |
| **动机** | 学习者本机是 JDK 17；`--release 21` 在该 JDK 上无法编译，而且 JDK 17 的 HttpClient 还不能放进 try-with-resources |
| **改动** | ① 离线草图、练习脚本和讲义里的编译目标改为 JDK 17、`--release 17`。② 契约环境说明改为 JDK 17；版本仍为 4，题目、答案和检查项不变。③ 真实 HTTP 示例改为发一次请求后由进程回收连接。 |

**取舍：** 只改编译目标和环境说明，不升目录版本，不把尚未验收的新讲义写入正式库。`records`、`var`、switch 箭头和 `List.copyOf` 在 JDK 17 上保留。ADR D46。

**验证：**
```text
$ powershell -ExecutionPolicy Bypass -File scripts/verify-agent-learning.ps1
exit 0；本机 JAVA_HOME 为 JDK 17 时，21 组草图与既有 Mock 断言通过。
$ cd backend; python -m scripts.check_agent_concept_content
exit 0；226 卡身份稳定，硬错误 0。Day 11–16 已扩写，篇幅提示只来自尚未扩写的 26 点。
```

**遗留：** 批次 3 停在初学者试读，未授权批次 4，未发布。不需要 `sync_schema`。

### CHG-060 — 公开课扩写先冻结基线，结构通过不代替教学验收

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-30 |
| **范围** | Agent 公开课离线内容审计与质量检查覆盖 |
| **动机** | 扩写可能改变卡身份或超出检索预算，旧质量门没有正文统计与人工依据定位回归 |
| **改动** | ① 冻结25天/75点/226卡身份、标题与题型，并保留53条检索对照问题。② 正文篇幅仅提示；原始单卡≤4000、已扩写六要素及题目引文定位作硬检查。③ 现有质量门自动发现新测试；最终检查需全部人工验收记录。 |

**取舍：** 工具只读解析器、讲义与审计数据，不接数据库或模型；位置存在不证明语义正确。C1已获用户确认，运行时阅读、判分、发布和用户历史契约保持原行为。规则与入口见[检查细则](docs/specs/2026-09-30-agent-concept-expansion-checks.md)。

**验证：** 以下均在`backend/`执行。
```text
$ python tests/test_agent_concept_content.py
exit 0；23项口径、边界、身份、定位与只读回归通过。
$ python -m scripts.check_agent_concept_content --day 17
exit 0；未改Day17三卡原始251/361/274，全部硬检查通过。
$ python -m scripts.check_agent_concept_content --json
exit 0；产出75点基线，硬错误0，75条篇幅提示。
$ python -m scripts.check_agent_concept_content --final --json
exit 1（预期）；75点仍未验收，最终门控明确拒绝。
```

**遗留：** 任务1完成后停，等待用户确认三个样板；尚未扩写、检索预发布或正式发布。不需要数据库迁移。

### CHG-059 — 后续 Agent 课程可直接学习，无需等待逐日生成

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-30 |
| **范围** | Agent 公共课内容 / 项目契约 / 公共与私有讲义选择 |
| **动机** | 既有 25 天路线仅前四天有公共讲义，后续学习依赖私有生成，缺少统一、可复核的深度内容。 |
| **改动** | ① 补齐 Day 5–25：原理、具体案例、Java 接口草图、失败边界、迁移与验收，每讲三知识点及三题。② 公共稿覆盖后阅读、出题、判分和教学检索统一使用公共稿，已存在私有稿不混入；已覆盖日生成请求零花费返回 active。③ v4 契约维护新增 63 题答案；统一实战指南提供独立版本语料、十条查询和编码入口。 |

**取舍：** 保持满分推进与属主隔离，保留旧私有稿、成绩、自评及复习记录。未覆盖的生成场景仍按原状态机运行；不增加框架或付费入口。ADR D44 / D45。Java 草图需自行实现，参考可运行 Mock 仍为 Day 1–4。

**验证：**
```text
$ powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 0；后端全部 test_*.py、前端类型/静态检查/回归与生产构建通过。
$ cd backend; python tests/test_learning_quality.py
exit 0；21 项临时库回归通过，覆盖 21 讲零模型判分、25 天结束及旧稿兼容。
$ cd backend; python tests/test_ai_learning_parser.py
exit 0；12 项通过，25 天解析为 226 卡，含 75 个知识点和 75 题。
$ powershell -ExecutionPolicy Bypass -File scripts/verify-agent-learning.ps1
exit 0；21 组新增 Java 草图可编译，既有离线 Mock 检查通过。
$ cd backend; python tests/verify_generated_day_api.py
exit 0；缺公共讲义的副本场景下，待审隔离、属主、GET 只读及生成 HTTP 回归通过。
$ cd backend; python -m scripts.ingest_ai_learning --slug agent-learning --check
exit 0；公共 226 卡增量入库，progress_upserted=0 / reviews_created=0。
```

**本机发布：** 先备份至 `backend/_backup/agent-full-course-20260930-1aeebb23.db`；17 张表受保护数据摘要一致，既有公共卡 ID 保留，SQLite 完整性通过。
**遗留：** 本次无模型或列变更，无需 sync_schema；其他机器先备份再增量 ingest，运行中的后端需重启以清除目录/契约缓存。真实模型语义质量与学习者独立实现须另行验收。

### CHG-058 — 按教学审核校正课程与可复现练习

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-30 |
| **范围** | Agent 公共课 / 项目契约 / 生成与审查 / 实战自评呈现 |
| **动机** | 技术结论与练习局部不一致；运行 Mock 容易被误读成真实模型质量，信息密度与独立实现证据不足。 |
| **改动** | ① 校正 Day 1–4 的采样、重试、完整预算、超时、Embedding 与召回结论；空白学习模板替代作者成绩，小测对应练习且示意配置明确标注。② v3 契约区分核心产物/扩展，加入迁移任务与阶段验收，生成和第二模型审查检查目标、操作、证据及事实一致性；前端展示这些要求，旧自评在生成上下文中标为历史版本。③ JDK 21 离线练习记录五例抽取、五查询对照与调用轨迹，检查额度/限流、模型/工具截止时间和漏召回；保留满分推进与三题协议。 |

**取舍：** ADR D44。细节与部署边界见 `docs/plans/2026-09-30-agent-teaching-followup.md`；原审核报告保留整改前结论。

**验证：**
```text
$ powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 0；后端全部 test_*.py、前端类型/静态检查/回归及生产构建通过。
$ powershell -ExecutionPolicy Bypass -File scripts/verify-agent-learning.ps1
exit 0；32 项离线检查通过，三个 Java 文件编译成功，无真实 API 调用。
$ cd backend; python tests/test_learning_quality.py
exit 0；18 项临时库回归通过，新增契约透传、历史自评与新版评分依据验证。
$ cd backend; python tests/test_ai_learning_parser.py
exit 0；12 项通过，37 张公共卡及稳定锚点保持。
$ cd frontend; node scripts/test-showcase-items.mjs
exit 0；17 条静态展示题库与课件对应。
$ cd backend; python -m scripts.ingest_ai_learning --slug agent-learning --check
exit 0；公共 37 卡增量更新，progress_upserted=0 / reviews_created=0，课程版本为 3。
```

**本机发布：** SQLite 已备份至 `backend/_backup/teaching-20260930-112543-a3e9d610.db`；更新前后 17 个表的受保护行摘要一致，37 个公共卡 ID 不变，integrity_check=ok。
**边界：** 已有私有生成讲义、用户成绩与自评不自动重写。运行中的后端须重启以清除契约/检索缓存；其他机器先备份再增量 ingest。真实模型/Embedding质量、独立实现和完整提示注入防护仍须实际验收。

### CHG-057 — 将小测、实战自评与延迟回忆分开验证

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-30 |
| **范围** | 公开课判分 / 教学检索 / 复习契约 / Agent 课程内容与生成 |
| **动机** | 判分可能重复计题、问答检索未过滤未解锁内容；旧课程缺少连续实战证据与主动回忆。 |
| **改动** | ① 服务端选择题答案与模型判分完整性校验；无效输出不写成绩，检索始终受当前教学上限约束。② 小测补建当天复习，复习要求先回忆再自评，忘记缩到明天，同日及并发重试只推进一次。③ 校正 Day 1–4 和展示题库，维护 25 天项目契约；实战自评单独存储，生成与审查注入契约及已生效前课摘要。 |

**取舍：** 满分推进保持原规则。实战与回忆是用户自报，不执行用户代码；已生成私有讲义不自动重写。ADR D43。实施与边界见 `docs/plans/2026-09-30-agent-learning-quality.md`。

**验证：**
```text
$ powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 0；全部后端 test_*.py、前端类型/静态检查/回归与生产构建通过。
$ cd backend; python tests/test_learning_quality.py
exit 0；16 项临时库回归覆盖判分无副作用、答案隐藏、属主门控、复习幂等与自评隔离。
$ D:/JDK/jdk21/bin/javac.exe -encoding UTF-8 --release 21 -d "$env:TEMP/agent-learning-classes" docs/examples/agent-learning/LearningWorkbench.java docs/examples/agent-learning/HttpLlmDemo.java
$ D:/JDK/jdk21/bin/java.exe -cp "$env:TEMP/agent-learning-classes" LearningWorkbench
exit 0（两条）；12 项本地 Mock 检查通过，未调用真实模型。
$ cd backend; python -m scripts.sync_schema
exit 0；备份后补齐 practice_evidence JSON 列。
$ cd backend; python -m scripts.ingest_ai_learning --check
exit 0；公共 37 卡覆盖完整，未导入原作者进度或改写私有讲义。
$ cd backend; python -m scripts.backfill_learning_reviews; python -m scripts.backfill_learning_reviews --dry-run
exit 0（两条）；旧账号缺失复习补建完成，重复检查 missing_reviews=0。
```

**遗留：** 其他机器须先备份并运行 sync_schema、ingest 与复习补建 CLI；复习 POST 现在必须携带 outcome 和非空 recall。运行中的服务须重启。真实厂商调用、生成教学质量与用户自报产物需要另行验收。

### CHG-056 — 背景预设换成两种更适合阅读的风格

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-28 |
| **范围** | 前端背景预设与纸面配色；无后端契约变化 |
| **动机** | 原有两张蓝灰色学习插画与水墨默认图相比质感不佳，且在卷首与登录页都显得杂乱 |
| **改动** | ① 两个可选预设改为暖光书房摄影与米白鼠尾草绿纸艺，标题区域留白。② 各自纸面色、深纸色、洗白色跟随新图；默认水墨和纯纸面不变。原有 `grid` / `books` 存储键沿用，已选择旧预设的浏览器自动看到新图。 |

**取舍：** 保留原图文件供历史对照，不再从预设菜单引用；不改变背景切换和本机图片存储机制。沿用 ADR D40 的卷首范围。

**验证：**
```text
$ cd frontend; node ./node_modules/typescript/bin/tsc --noEmit
exit 0；前端类型检查通过。
$ cd frontend; node ./node_modules/eslint/bin/eslint.js lib/backgrounds.ts components/layout/BackgroundMenu.tsx
exit 0；背景配置与菜单 lint 通过。
$ git diff --check
exit 0；改动无空白格式错误。
```

**遗留：** 无。不需要 `sync_schema`。

### CHG-056 — 一键启动先补齐缺失列，避免后端因旧库缺列直接退出

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-24 |
| **范围** | Windows 一键启动 |
| **动机** | 本机库缺 `custom_course_lesson.quiz_spares`，`start.bat` 仍直接拉 uvicorn；启动钩子查询失败后进程退出，脚本只报「60 秒内未就绪」 |
| **改动** | ① 依赖检查通过后、拉起服务前，在 `backend/` 执行 `python -m scripts.sync_schema`（只补列，失败则中止启动）；② 转义自检成功文案里的括号，避免 cmd 在括号块内提前截断该行 |

**取舍：** 启动脚本代跑已有的幂等补列，不新增迁移工具，不改列类型或约束。括号只转义这一处被截断的文案。

**验证：**
```text
$ cmd /c start.bat
exit 0；后端 /openapi.json 与前端 /login 均返回 HTTP 200
```

**遗留：** 无。`sync_schema` 仍只补列；约束或索引变更还是要手工处理。

### CHG-055 — 练习题标出对应知识点，小节标题在页面上改称常见问题

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-24 |
| **范围** | 公开课与自建课小测响应；讲义标题只改展示 |
| **动机** | 小节末的「常见面试题」和练习题都看不出对应哪一个知识点 |
| **改动** | ① 页面把标题「常见面试题」显示为「常见问题」，入库原文与检索锚点不变。② 取题响应增加 `knowledge_point`：第 N 题对应当天第 N 个知识点标题。没有对应标题时前端仍显示「知识点 N」。登录页提示改为「欢迎来到你的学习助手」。 |

**取舍：** 不改笔记原文，不改解析器对 `#### 常见面试题` 的识别。自建课知识点少于 3 个时，多出来的题只有序号、没有名称。

**验证：**
```text
$ cd backend; python tests/test_lesson_service.py
exit 0；缺省日每道题的 knowledge_point 都以「知识点」开头，第 1 题是知识点 1。
$ cd frontend; node scripts/test-markdown-blocks.mjs
exit 0；「常见面试题」展示为「常见问题」。
```

**遗留：** 无。不需要 `sync_schema`。

### CHG-054 — 小测说明与真行为对齐：未通过留在今天，下一天只列出没稳住的题

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-24 |
| **范围** | 公开课小测间隔与讲义开头；自建课备用题与大纲确认页。两套过关线不变 |
| **动机** | 页面曾写「答对 2 题穿插复习 / 答对更少换角度重讲」，系统实际是未通过留在当天、错题明天进待办 |
| **改动** | ① 公开课未满分不再改当天知识卡的间隔、到期日和本次薄弱标记；满分仍前进一格。进入下一天时讲义开头只读列出上一天未掌握错题（最多 3 条题干）。② 自建课同一次讲义生成 3 道备用题；仅未通过的交卷替换做错的位置，通过与通过后重测不换题，备用用尽保留原题且不再调模型。未通过后可「再测一次」，做错的题若还有备用会换成新题。③ 策略说明与作者笔记改为两档。大纲确认页在天数列表上方展示天数、每日分钟和未填身份时的假设。新生成题按位置校验概念 / 情景 / 练习，产物不带 role。ADR D42。详见 `docs/plans/2026-09-24-quiz-and-plan-alignment.md` |

**取舍：** 公开课仍须满分，自建课仍是 2/3。不重排已确认大纲，不因错题重写讲义。旧讲义没有备用题，不补生成。`GET /lesson`、`GET /quiz`、`GET /api/today` 仍只读。

**验证：**
```text
$ python tests/test_quiz_progression.py
$ python tests/test_lesson_service.py
$ python tests/test_custom_course_progression.py
$ python tests/test_generated_day_validate.py
$ python tests/test_custom_course_validate.py
$ python tests/test_today_service.py
exit 0；未满分不改间隔，错题条只读，未通过只换做错的题
$ node ./node_modules/typescript/bin/tsc --noEmit
exit 0
$ python -m scripts.ingest_ai_learning
exit 0；公共策略卡 16 条均无「穿插 / 重讲」
同一次自建课讲义（含备用题）：42.0 秒，completion 10674 / 上限 16384，1 次调用即通过校验，未改时钟
```

**遗留：** 部署须 `python -m scripts.sync_schema`（本机已补 `quiz_spares`）。浏览器已核对：Java Day 1 策略为两档；大纲确认页在天数列表上方有「每天约 45 分钟」和未填身份的假设；未通过只换做错的题，通过后进入下一天顶部列出上一天错题题干。

### CHG-053 — 清理遗留计划：删除旧单体与「资料总结」空壳，关闭三项未开工路线

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-24 |
| **范围** | 仓库结构；对话模块枚举与 `/api/material` 契约；BFF 白名单；路线图与计划文档状态 |
| **动机** | 路线图上挂着多年不会做的项，仓库里留着不再运行的旧单体和只回「开发中」的模块，读者分不清哪些是真待办 |
| **改动** | ① 删除旧 Streamlit 单体（`app.py`、`prompts/`、`services/`、`memory/`、`utils/`、根目录 `requirements.txt` / `.env.example`），后端无引用。② 删除「资料总结」：`/api/material` 路由、`MaterialAgent`、service、prompt，`ModuleType` 去掉该值，BFF 白名单去掉 `material`；传 `module=资料总结` 现返回 422。③ 关闭 P4 向量检索、P4.5 生成物晋升公共课 CLI、P7 自动/批量审查。④ 已落地的计划与规格文件头改为「已落地 CHG-xxx」，不删文件（第三节有路径链接）。ADR D41。 |

**取舍：** 「学习计划」接口保留（无前端入口，暂不动）。`study_plans` 表不动。自建课的 materials 模式与资料总结无关，不受影响。旧单体可从 git 历史找回。

**验证：**
```text
$ powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
exit 0；后端全部 test_*.py、前端 tsc / eslint / 纯 Node 测试 / next build 通过
$ rg -n "资料总结|MaterialAgent|api/material" backend frontend/app frontend/types
exit 1；无残留引用
```

**遗留：** 远端 `origin/nextjs-auth` 历史仍含数据库备份，须管理员重写历史（09-20 整改计划 Task 1）。不需要 `sync_schema`。

### CHG-052 — 首页改成卷首：今天只突出一讲，背景图可以换

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-24 |
| **范围** | 前端首页与全局骨架；主色改为黛蓝。后端契约不变 |
| **动机** | 全屏水墨和四张入口卡都在跟「今天学哪一讲」抢注意力，待办又把生成状态画没了 |
| **改动** | ① 首页：最近活动的继续学习是主任务（Day 格 + 随状态变化的跳转按钮），其余在学为列表，到期复习单独成卡；四张模块卡删除，入口只留顶栏。② 背景改为卷首预设（水墨 / 书页 / 书卷 / 纯纸面 / 本机图片），纸面色跟着图走；课程看板仍是原侧栏，图只从正文两侧透出。③ 主色 `#2563eb` 改为黛蓝 `#2F5D8A`。设计稿 `docs/design/learning-assistant-scroll.html`。ADR D40。 |

**取舍：** 不记学习时长、连续天数、考试倒计时，不加打卡（ADR D26）。首页按钮只跳进课程，不触发生成。不新增全局侧栏。本机图片存在 IndexedDB，清站点数据会回到水墨。

**验证：**
```text
$ node ./node_modules/typescript/bin/tsc --noEmit
exit 0；前端类型检查通过
$ node ./node_modules/eslint/bin/eslint.js components/TodayTodo.tsx components/layout components/ui/PageHeader.tsx lib/backgrounds.ts app/layout.tsx app/login/page.tsx app/register/page.tsx
exit 0；改动文件无 lint 问题
浏览器打开 /login：水墨卷首与黛蓝按钮可见，水合警告已消；未登录访问 / 仍跳到登录页。首页三块布局需登录后看。
```

**遗留：** 无。不需要 `sync_schema`。

### CHG-051 — 新增大屏展示页 `/showcase`：免登录，静态题库轮播

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-23 |
| **范围** | 前端：新页面 `/showcase`、`proxy.ts` 公开路径拆表、`globals.css` showcase token、静态题库与路线、两个脚本；后端零改动、零接口 |
| **动机** | 在展会/前台等公共屏幕上用一道会自己揭晓的公开课题目吸引路人扫码，而不是展示不存在的使用数据 |
| **改动** | ① 新增 `/showcase`：提问 20 秒 → 揭晓 15 秒，Java 基础与 Agent 课交替；右栏课程路线 + 二维码；1920×1080 画布等比缩放，防烙印偏移，每日 4:00 整页刷新。② `proxy.ts` 把「免登录」与「已登录跳回首页」拆成 `PUBLIC_PATHS` / `AUTH_PAGES`，`/showcase` 只进前者——已登录的运营打开大屏不再被跳走。③ 内容来自静态题库 `lib/showcase/`，不请求任何接口；`scripts/test-showcase-items.mjs` 校验题库与课程原文一致、字数在 84px 大屏上限内，已并入 `npm run test` / `check`。方案 `docs/specs/2026-09-23-showcase-design.md`。ADR D39。 |

**取舍：** 不显示任何人数或使用量（第一节已定）；不开免登录后端接口，题库是打包进前端的静态数据；Agent 课仅 Day 1–4。二维码为占位地址 `http://localhost:3000/register`，部署时按 `SHOWCASE_QR_URL` 重跑 `scripts/generate-showcase-qr.mjs`。

**验证：**
```text
$ node ./node_modules/typescript/bin/tsc --noEmit
exit 0；前端类型检查通过
$ node ./node_modules/eslint/bin/eslint.js app/showcase components/showcase lib/showcase proxy.ts
exit 0；无 lint 问题
$ node scripts/test-showcase-items.mjs
exit 0；17 条题库与课程原文一致、字数达标
$ node ./node_modules/next/dist/bin/next build
exit 0；/showcase 静态预渲染（○）
$ curl -s -o NUL -w "%{http_code}" http://localhost:3000/showcase
200；未登录可开，HTML 无 TopNav、无 /api/auth/me 请求、含二维码
$ curl http://localhost:3000/chat
307 → /login；受保护页仍拦截
```

**遗留：** 「已登录打开 /showcase 不跳走」与「已登录打开 /login 跳首页」的分支差异极小，但本机后端未运行，真实 Cookie 流程未在浏览器里走查。不需要 `sync_schema`。

### CHG-049 — 自建课答对的点，7 天后回到今日待办

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-22 |
| **范围** | 自建课小测答对后的召回；`GET /api/today` 的 `recall_due` |
| **动机** | 答对的题如果不再出现，学过的点没有第二次见面；错题本只应收答错的题 |
| **改动** | ① 答对写入 `custom_course_recall`，第一次到期为本地 +7 天。② 今日待办在错题之后增加 `recall_due`（priority 35）；还记得按 7→15→30 毕业，没记住则明天再出现。③ 重生成、按审查意见修订该天、删除课程时清掉对应行。详见 `docs/plans/2026-09-22-custom-course-recall.md` |

**取舍：** 不写入错题本，不改公开课间隔与错题复习日。已完成的课仍产出待办。先错后对两套判定并存（ADR D38）。不回溯历史上已交的小测。

**验证：**
```text
$ python tests/test_custom_course_recall.py
exit 0；答对题到期为本地 +7，答错不建 recall 行
$ python tests/test_today_service.py
exit 0；今天到期产出 recall_due 且聚合不改 due_date
$ python tests/test_custom_course_progression.py
exit 0；自建课 2/3 过关与错题明天复习仍成立
$ node ./node_modules/typescript/bin/tsc --noEmit
exit 0；前端类型检查通过
```

**遗留：** 无。重启后端即可，`create_all()` 会建新表，不需要 `sync_schema`。

### CHG-048 — 今日待办对准已经开始的课，错题次日召回

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-22 |
| **范围** | 首页文案与 `GET /api/today` 待办规则；小测错题 `next_review_date`；错题列表 `due=1` |
| **动机** | 主句是「今天学完计划中的那一讲」。未打开的公开课不能变成每个新用户的每日任务；已经开始的课和到期错题要出现在今天 |
| **改动** | ① `learn_day` 只在该公开课已有进度或播种标记且未学完时产出，与自建课按最近活动排序；② 学习模块小测错题写入本地明天，`wrong_due` 在日期到达后出现；③ 登录、首页、对话空态与顶栏「自建课」使用同一主句。详见 `docs/plans/2026-09-22-learning-workbench-focus.md` |

**取舍：** 过关规则不变（自建课 2/3，公开课满分）。历史空日期错题不回溯。`platform` 段仍是 `agent-learning`。`GET /api/today` 仍只读。ADR D37。考公对话模块保留。

**验证：**
```text
$ python tests/test_today_service.py
exit 0；新用户无 learn_day，已开始的 Java 有一条，到期错题计 1 条且不写库
$ python tests/test_custom_course_progression.py
exit 0；自建课错题复习日为本地明天
$ python tests/test_quiz_progression.py
exit 0；公开课错题复习日为本地明天
$ python tests/verify_today_api.py
exit 0；今日待办 HTTP 仍只读，platform.total_days=25
$ node ./node_modules/typescript/bin/tsc --noEmit
exit 0；前端类型检查通过
```

**遗留：** 无。不需要 `sync_schema`。

### CHG-047 — 阅读门禁：估时校准、解锁本地持久化、加「我已读完」逃生舱

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-22 |
| **范围** | 纯前端：`hooks/useReadingGate` + 新增 `lib/readingGate` / `lib/readingGateStorage` + 两个看板的门禁接线。**无数据模型 / API / 配置变更** |
| **动机** | ① 300 字/分钟对考公精读偏快，且 300 秒封顶使 ≥1500 字的讲义只要求 5 分钟——**内容越长约束越弱**；② CHG-030 遗留的「刷新即重置」让已读过的用户要**纯等**，且讲义内容异常时小测被**永久锁死**（没有任何跳过入口）；③ 两边口径名为「可读字数」，实为原始 Markdown 长度（后端 `char_count = len(content)`），把 `#`、围栏、空白都算了进去 |
| **改动** | ① 估时改为 **200 字/分钟、上限 600 秒**；② 新增 `countReadableChars` 剥离 Markdown 记号后计数，**公开课与自建课统一使用**；③ 双条件满足后把「已解锁」写入 **localStorage**（key = `exam-agent:reading-gate:v1:<范围>:<day>`，范围为 `slug:<课程>` 或 `custom:<课程id>`），刷新 / 重开浏览器不再重等；④ 锁定占位新增 **「我已读完，直接开始」** 按钮 |

**关键设计/取舍**

- **反转 CHG-030 的「刻意不持久化」**（原遗留说明在其条目末尾）：当时判断「刷新后重读符合先复习再测的意图」，但它实际把「督促阅读」变成了「惩罚刷新」——用户已读过、重等期间不会再读，恰恰反证该门禁计量的是**停留时间而非阅读行为**。加持久化后这条理由不再成立。
- **门禁仍是体验约束、不是安全边界**（CHG-030 口径不变）：`GET /quiz` 依然后端只读、可直接调用，本轮未碰任何后端契约。
- **「跳过」是三件事**：写盘（刷新后仍解锁）→ 乐观补 `gateMap`（小测天与讲义天可能不同，那一天没有 hook 在跑，不补即永久锁死）→ 通知讲义侧重读。
- **通知机制用 `useSyncExternalStore` + 自定义事件**，而非「靠父组件重渲染偶然带动」：同页写盘不触发 `storage` 事件，故 `markGateUnlocked` 额外派发 `reading-gate:change`；订阅同时挂 `storage` 事件，顺带解决跨标签页不同步。`getServerSnapshot` 恒 false，SSR 安全有结构性保证。（初版用 effect 读盘 + 传版本号，被 `react-hooks/set-state-in-effect` 拦下——后者正是 React 推荐的订阅写法。）
- **`dwellSeconds` / `scrollProgress` 保持真实计数**，只把两个派生布尔 `dwellDone` / `reachedBottom` OR 上持久化标记，避免出现 `unlocked:true` 却 `dwellDone:false` 的自相矛盾状态。
- **内容修订后旧解锁不失效**：key 只含课件与天，不含内容指纹。理由是真正门控仍是服务端小测成绩，且逃生舱本就允许跳过，收紧无收益；`v1` 前缀为日后整体失效留位。
- **展示字数不动**：公开课头部的「约 N 字」仍是后端原始长度（只读字段），只有门禁估时改用剥离后的可读字数。

**验证：**

```text
$ cd frontend
$ node scripts/test-reading-gate.mjs
exit 0；38 项断言全 PASS（估时钳制 / 记号剥离 15 例 / key 防撞 / localStorage 兜底）
$ node ./node_modules/typescript/bin/tsc --noEmit     → exit 0，无错误
$ node ./node_modules/eslint/bin/eslint.js .          → exit 0，无告警
$ node ./node_modules/next/dist/bin/next build        → exit 0，构建成功
$ cd ../backend && 26 个 tests/test_*.py              → 全部 exit 0
$ cd ../frontend && 4 个 scripts/test-*.mjs           → 全部 exit 0
```

> 注：`scripts/verify.ps1` 在 **Windows PowerShell 5.1** 下会因 `$ErrorActionPreference = "Stop"` 撞上后端 logger 写 stderr（`custom_course_validate.py:170` 的 warning）而中止——该行为与本次改动无关（后端一行未动），PS 7 下无此问题。本轮以上述分项命令完成等价验证。

**遗留：** ① 跨标签页只做了「监听变化」，未处理多标签同时写同一天的竞态（写同一 key 幂等，无实际风险）；② 估时仍是固定速率粗估，未按个人阅读速度校准；③ 门禁解锁不随内容修订失效（见上）。**部署：纯前端，重新构建前端即可，不需 `sync_schema`、不需新环境变量。**

### CHG-046 — 既定公开课按 course_slug 隔离，Java 基础可学

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-21 |
| **范围** | 公开课目录 / ingest / 学习看板 / 检索桶 / 播种表 |
| **动机** | 第二门既定课不能与大模型课撞 `(day, anchor)`，也不能走 LLM 开课 |
| **改动** | ① 全表加 `course_slug`，进度/生成唯一键改为 `(user, slug, day)`。② `docs/public-courses/` + catalog ingest；Java 基础 12 天。③ `/public-courses/[slug]` 看板，Java 课无生成按钮。检索桶 `(user_id, course_slug)` |

**取舍：** 方案 B（slug ingest），不把 Java 笔记塞进 `docs/ai-learning/`，不把 `users.seeded_at` 当第二门课判据，不抬自建课资料上限，today 仍不产出 `learn_day`。细节：`docs/specs/2026-09-20-curated-public-courses-design.md`、`docs/plans/2026-09-21-java-basics-public-course.md`。ADR D35。

**验证：**
```text
$ python tests/test_public_course_slug.py
$ python tests/test_ai_learning_parser.py
$ python -m scripts.ingest_ai_learning --slug java-basics --check --dry-run
$ python tests/test_user_isolation.py
exit 0；双课 Day1 互不影响、Java 生成 404；解析 12/12；Java 12 天 96 卡校验通过；L10 只清本课公共卡
```

**遗留：** 部署须跑 ingest（含 schema 对齐）后重启。存量库首次启动会补列并重建 progress/generated 唯一键。

### CHG-045 — JWT 与 Cookie 有效期只认后端 expires_in

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-20 |
| **范围** | 认证配置默认值、BFF Cookie maxAge、环境模板 |
| **动机** | 代码默认 168h、前端 Cookie 24h、模板模型名仍是旧值，新部署会话行为会分叉 |
| **改动** | ① `AUTH_TOKEN_TTL_HOURS` 默认与模板改为 24。② BFF `createSession` 校验后端 `expires_in` 后写入 Cookie，登录/注册共用。③ 模板 `LLM_MODEL_NAME=deepseek-flash`，并说明 `SESSION_COOKIE_SECURE` |

**取舍：** 不改签发算法、不引入第二层 session。异常 `expires_in` 回退 24h。未入库密钥不轮换。

**验证：**
```text
$ cd backend && python tests/test_security.py
exit 0；口令哈希与 alg=none 拒绝仍通过
```

**遗留：** `verify_auth_e2e.py` 已加 Max-Age 断言，需前后端均启动后跑。无需 `sync_schema`。

### CHG-044 — 两个沉浸式看板在窄屏改用覆盖式抽屉

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-20 |
| **范围** | 自定义课看板、大模型学习看板的默认用户路径（布局） |
| **动机** | 固定 300px 侧栏在手机上挤掉正文，核心学习流不可用 |
| **改动** | lg 以下隐藏常驻侧栏，正文占满；顶部提供大纲/教练入口，打开后覆盖式抽屉（`min(90vw,340px)`）。桌面保持 D17 双轴 |

**取舍：** 不改桌面滚动模型，不用 sticky/fixed 侧栏。移动端标题/状态/返回课程列表改到正文顶部。

**验证：**
```text
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
exit 0
```

**遗留：** 390/768/1280 视口需人工走查横向溢出。无需 `sync_schema`。

### CHG-043 — Prompt 身份改为当前认证用户，不再写死姓名

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-20 |
| **范围** | 聊天/问答 Prompt 身份、页面 metadata（不含用户画像注入） |
| **动机** | 多用户仍被写成「胡小冬」，会把错误称呼带进别人的对话 |
| **改动** | ① 公共与模块 Prompt 改为「学习者」。② `display_name` 以纯字符串进入 context；有值加一句称呼，无值用「你」。③ 元数据改为「学习小助手」 |

**取舍：** 不自动注入完整画像（ADR D32）。流式生成器仍不接触 ORM。旧 Streamlit 参考树未改。这是对 CHG-038「本周不改人设」的后续产品决策，不是回退 P12。

**验证：**
```text
$ cd backend && python tests/test_prompt_identity.py && python tests/test_user_isolation.py
exit 0；不同展示名互不串入，空名无固定姓名，隔离无回归
```

**遗留：** 无。无需 `sync_schema`。

### CHG-042 — 当前天可整单重生成讲义；启动收口孤儿生成；审查看到资料索引

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-19 |
| **范围** | 自定义课讲义契约、生成状态机启动收口、审查输入（不含 REVIEW 四时钟） |
| **动机** | 讲义只能按审查意见修订，用户无法整单重写当日课；进程重启后 `generating` 要干等 300s；审查模型仍看不见资料地图 |
| **改动** | ① `POST .../lessons/{day}/regenerate`：仅 `ready` 且 `day == current_day`，同步重写（首次生成 prompt），失败不落库；成功重置该天小测（`studied_at` 保留），`completed` 收回 `active`。② 启动时把残留大纲/讲义/Day `generating` 收成 failed（有旧大纲则回 draft）。③ 大纲审查注入块索引、讲义审查注入本天 refs 标题，不注入全文 |

**取舍：** 只重生当前天，避免打乱已通过天的 2/3 门控。同步而非异步，失败才能保留旧 `ready`。孤儿收口假定单进程（ADR D31）。审查仍不喂原文，REVIEW 四时钟不动。GET 仍只读。

**验证：**
```text
$ cd backend && python tests/test_generation_revision.py && python tests/test_generation_orphan.py && python tests/test_generation_review.py
exit 0；修订/重生成/孤儿收口/审查注入资料索引通过
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
exit 0
```

**遗留：** 多 worker 部署前必须改掉启动收口（会误杀仍在跑的任务）。无 `sync_schema`。

---

### CHG-041 — 主路径收口：资料地图可见、判分 JSON Output、额度译成讲数

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-19 |
| **范围** | 自定义课大纲可见性 / 平台课小测判分契约 / 额度文案。续 CHG-040 / CHG-024 / CHG-033 |
| **动机** | 资料地图只在后端生效，确认大纲时看不见映射；平台课判分仍裸解析 JSON；额度以 token 展示，用户无法判断还能开几讲 |
| **改动** | ① 大纲预览展示每天 `material_refs`（无映射则提示将检索补充）；讲义映射块带 `[anchor] 标题`；非法 refs 丢弃打日志；索引按 `material:{id}:{seq}` 排序。② 平台课 `grade_quiz` 改走 `complete_json`（JSON Output，4096 token 上限，不改生成三时钟）。③ 顶栏/首页「大约还能生成 N 讲」（1.5 万 token/讲）；429 文案同步；管理员页仍显示 token |

**取舍：** 自建课小测本来就是本地对答案，不动。学习计划 JSON 仍走 `parse_llm_json`（旁路）。不手改真实 LLM 大资料建课。审查仍不注入资料原文。

**验证：**
```text
$ cd backend && python tests/test_custom_course_material_map.py && python tests/test_custom_course_validate.py && python tests/test_custom_course_personalization.py && python tests/test_llm_json_mode.py && python tests/test_usage_service.py
exit 0；资料地图/校验/个性化注入/JSON 模式/额度文案通过
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
exit 0
```

**遗留：** ≥3 万字资料的真实 LLM 手测仍待本地前后端；`TOKENS_PER_LESSON` 前后端各写一处，改折算必须同步。

---

### CHG-040 — 资料地图 + 按天映射：大纲注入块索引，讲义按 refs 精确取块

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-19 |
| **范围** | 自定义课生成链路：大纲资料注入、`days[].material_refs` 契约、讲义资料选取、prompt。依据 `docs/specs/2026-09-17-custom-course-material-map-design.md` |
| **动机** | materials 模式下大纲只看到资料**前 8000 字符的顺序截断**（5 万字资料仅前 16% 可见），讲义用大纲模型自拟标题做 BM25、召回不稳；资料对生成链路可见度不足 |
| **改动** | ① 大纲改注入「块索引」（`[material:{id}:{seq}] 标题 \| 预览`，预算 12000）+ 第一份资料开头节选（2000），`OUTLINE_MATERIAL_BUDGET` 退役；② 大纲输出新增 `days[].material_refs`，只允许引用索引出现过的锚点，非法值静默丢弃；③ 讲义先按 refs 精确取块（标「本天指定参考资料」），BM25 仅补齐剩余预算（标「补充检索资料」），总预算 6000 不变 |

**取舍：** ref 标识沿用库里**真实 anchor** `material:{id}:{seq}`（spec 初稿的 `m1:3` 为笔误），索引与 `get_chunks_by_anchors` 同一命名空间，**无需数据迁移**，老课无 refs 走 BM25 兜底（行为同现状）。索引取自**已落库 chunk**而非重新切块，保证「地图 ↔ 检索语料 ↔ 讲义取块」同源。**明确不做**：给审查模型注入资料原文（会牵动审查四时钟）、资料摘要 / 知识卡改写、改动 `JSON_MAX_TOKENS` 与三时钟。

**验证：**

```text
$ cd backend && python tests/test_custom_course_material_map.py && python tests/test_custom_course_validate.py
[OK] 全部通过（新纯函数 16 项 + refs 归一 4 项）
$ cd backend && python tests/test_custom_course_personalization.py
[OK] 全部通过（段 8：索引/节选注入、refs 回填、讲义两段标签、无 refs 走 BM25）
$ cd backend && python tests/test_custom_course_isolation.py && python tests/test_custom_course_progression.py && python tests/test_async_generation.py
[OK] 全部三个脚本通过
```

**遗留：** 纯后端、**无数据模型变更、无新环境变量、不需要 `sync_schema`**。索引质量依赖切块标题（纯裸文本只剩「第 N 段 + 预览」）；refs 漏块由 BM25 补充对冲；非法 refs 静默丢弃（用户无感）——均为 spec 已声明取舍。

---

### CHG-039 — 收紧 CHANGELOG：短日志，不再当 spec/测试报告归档

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 文档纪律：`CHANGELOG.md` 维护约定与模板；`AGENTS.md` / `CLAUDE.md` 首要规则 |
| **动机** | 全链路入口仍需要，但 3600 行日志已无法通读；代理会把规格和测试全文再写进去 |
| **改动** | 何时记录改为「行为/约束变化」；单条 20–40 行（架构最多 80）；验证只留命令+一行结论；战术 bug 改走 `docs/BUGFIX_LOG.md`。历史条目不回改 |

**取舍：** 不拆分历史第三节（链接会断）。从本条起按新模板写。

**验证：**

```text
$ rg -n "20–40 行|短日志" AGENTS.md CHANGELOG.md CLAUDE.md
AGENTS.md 与 CHANGELOG 维护约定均含篇幅纪律（exit 0）
```

**遗留：** 第一节定位仍写考公、与第二节主路径不一致，下次改产品文案时一并改，本次不动。

---

### CHG-038 — 通用自建课作为产品主任务：入口改锚 + 缩短开课 + 小测错题接入

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 今日待办规则、首页/顶栏/登录文案、新建课表单、大纲/讲义审查默认收起、自定义课小测写错题本、对话模块下拉。依据 `docs/plans/2026-09-17-custom-course-north-star.md` |
| **动机** | 产品审查结论：三个产品叠在一个壳里。已拍板主任务为「给一个主题，生成大纲，按天学完」。必须改用户第一路径，而不是再开平行模块 |

**改动：**

1. **入口改锚。** 顶栏「课程」紧挨首页；登录/注册副文案改为「给一个主题，生成你的课程」。首页主卡是课程（无课则链到 `/courses/new`）。`today_service._build_todos` **不再产出 `learn_day`**；`course_lesson` priority 从 10 起，`review_due` 改为 40。空待办且无课时 CTA「用一个主题开课」。
2. **缩短开课。** 新建表单默认只问主题，其余进「更多设置」。大纲主按钮「开始学习」（仍调 `confirmCourse`）。大纲审查与讲义质检默认收起。不跳过大纲确认，GET 仍不触发生成。
3. **学完有去处。** `submit_quiz` 把答错题写入 `wrong_questions`（`module=自定义课程`）；落库失败不推翻判分（ADR D9）。错题本筛选项与详情编辑补上该模块。对话去掉「学习计划」下拉，备考阶段选择隐藏（请求仍传 `基础学习`）。

**关键设计/取舍：**

- 平台课路由不删，只退出默认待办与首页第一卡（ADR D27）。
- `learn_day` 仍留在 schema 注释里，避免以后若要给「已开始平台课的用户」加回时改契约。
- 审查仍只建议、不门控；收起的是默认视线，不是能力。
- 错题写入不做去重、不进今日待办（`next_review_date` 仍无读取，ADR D26 不变）。

**验证证据：**

```text
$ cd backend && python tests/test_today_service.py
ALL PASS：今日待办聚合服务全部断言通过
  → 新用户无 learn_day、待办为空；course_lesson priority=10；review_due=40；只读定点仍过

$ cd backend && python tests/verify_today_api.py
ALL PASS：今日待办 HTTP 端到端全部断言通过
  （参考）A 到期复习 1 张；B 0 张；待办 2 条
  （此前含 learn_day 时为 3 条）

$ cd backend && python tests/test_custom_course_progression.py
PASS | 1/3 写入 2 条错题: 2 (期望 2)
[OK] 全部通过

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
（退出码 0，无输出）
```

**部署提示：** 无数据模型变更、无新环境变量，**不需要** `sync_schema`。重建前端并重启后端即可。

**遗留/风险：**

- 公共 prompt 仍称「胡小冬」；聊天已降为旁路，本周未改人设。
- 额度仍以 token 展示，未译成「大约还能生成 N 讲」。
- 自建课错题写入后仍无到期调度，不会出现在今日待办。
- 浏览器手测（新号开课 → Day 1 → 错题本）需在本地已启动的前后端上完成；本次以单测 + tsc 为门闩。

---

### CHG-037 — 首页「今日待办」：新增只读聚合 `GET /api/today` + 首页行动清单

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 后端：新增 `schemas/today_schema.py`、`services/today_service.py`、`api/today.py`，改 `main.py`、`services/custom_course_service.py`、`services/custom_course_constants.py`；前端：新增 `types/today.ts`、`services/todayService.ts`、`components/TodayTodo.tsx`，改 `app/api/_lib/backend.ts`、`app/api/proxy/[...path]/route.ts`（注释）、`components/HomeDashboard.tsx`；新增测试 `tests/test_today_service.py`、`tests/verify_today_api.py`；文档 `docs/specs/2026-09-17-today-todo-design.md` |
| **动机** | 首页此前是「模块目录 + 4 个孤立数字」，学习者每天打开仍要自己决定学什么——决策成本高到很多人直接关掉。要把首页变成「今天该做什么」的行动清单：复习到期卡 / 学平台课当前天 / 继续每门进行中课程的当前讲 |
| **改动** | ① 新增 `GET /api/today` **只读聚合**，返回 `as_of` / `platform` / `reviews` / `courses` / `todos` 五段；`todos` 是**语义化 `kind` + 结构化事实**（`review_due` / `learn_day` / `course_lesson`），**不含 `href`**。② 新增 `today_service.TodayService.get_today`，业务规则（含边界判定与排序）集中在 `_build_todos` 一处。③ `custom_course_service` 新增只读方法 `get_lesson_status`，`custom_course_constants` 新增 `LESSON_NOT_GENERATED` 哨兵。④ 前端新增 `TodayTodo` 自包含组件，挂在首页欢迎语与模块卡片之间；BFF 白名单追加 `today` |

**★ 反转 CHG-030 的既有决定（必读）：**

CHG-030 曾明确记载：「首页指标是四处接口并行拉取、各自失败互不影响；**未做聚合接口，量级小暂不需要**」。
本次新增聚合接口，反转理由：当时首页只是「模块目录 + 数字」，四处并行足够；本次首页要变成
「今天该做什么」，而「什么算待办」依赖**跨域门控**——`list_passed_quiz_days` 的满分判据、
`derive_progress` 的 2/3 过关、到期复习的 `due_date <= as_of` 且 chunk 可见——
前端复算必然与后端漂移（与 AGENTS.md 第 11 条「可见性判据只有一处」同类风险）。

**量级仍然小，聚合的动机是「规则集中」而非「省请求」**：既有的 4 个请求**全部保留**，
因此这是「新增」而非「替换」。代价是首页请求数 4 → 5，且「到期复习数」有两处来源，
跨请求瞬间理论上可能不一致（可忽略，若日后要收敛可让 `/api/today` 补 `weak_points_count` 再合并）。

**关键设计/取舍：**

- **后端返回 `kind` + 事实，不返回 `href`**：`href` 属前端路由职责，后端硬编码 `/courses/{id}`
  会造成跨层耦合，且深链方案一变就要改后端。`kind` 是稳定契约，文案随表现演进。
- **★ 端点必须用裸 `get_current_user`，不得挂 `ensure_seeded`**：后者会为新用户播种
  Day1 复习行（写 `ai_learning_progress` / `ai_learning_review` / `users.seeded_at`），
  把「看一眼首页」变成写操作，违反 AGENTS.md 第 15 条。不用它的后果可接受——新用户首访看到
  「开始学习 Day 1（可学习）」、到期复习 0 张，这正是正确答案（播种的复习卡到期日是明天）；
  且首页既有的 `/api/ai-learning/*` 请求仍会完成播种。
- **★ 讲义状态必须走新增的 `get_lesson_status`，不能用 `get_lesson`**：后者在讲义 `ready` 时会调
  `_ensure_progress_row(..., studied=True)` 写 `studied_at`，等于「看一眼首页」就把课程标记成已学。
  新方法只 SELECT、不写、不抛门控异常，把「别用错方法」的防线收敛在 service 内部一处。
- **完成判定两个陷阱**（均有单测定点覆盖）：
  平台课用 `max_unlocked_day >= TOTAL_DAYS`，**不能**用 `current_day >= total_days`；
  自定义课用 `status == "completed" or (total_days > 0 and passed_days >= total_days)`——
  ① total=5 且只过 1~4 时 `current_day` 也等于 5，会误判完成；② `total_days == 0`（空大纲）时
  `0 >= 0` 会误判完成。另外 `_build_todos` 必须同时判 `status == active` **和** `not completed`，
  否则已通过的课程（status 仍是 active）会给出指向已完成天数的假待办。
- **`weak_count` 沿用 `list_due_reviews` 的口径（`chunk.is_weak`）**，刻意**不**改成
  `review.is_weak`：待办里的数字必须与用户点进去看到的复习列表一致。
- **只做跳转入口，不打卡**：不新增任何表、不新增写入，回滚只需删一处挂载（ADR D26）。
- **错题与连续学习天数本期不纳入**（ADR D26）：`wrong_questions.next_review_date` 只有写入没有读取，
  无到期判据；`ai_learning_progress.study_date` 运行期刻意不写、只有 ingest CLI 写，
  且与 `review.last_reviewed_at`（本地日期）、`custom_course_progress.studied_at`（UTC）混用
  会有 8 小时日界错位，算出来的连续天数会给出错误激励。
- **深链限制**：`/ai-learning` 不支持 `?day=N`（`AiLearningBoard` 的 `focusDay` 是内部 state，
  Server 页不接收 `searchParams`）。本期**不改造**：待办 `learn_day` 的 `day` 正是
  `derive_unlock` 的 `current_day`，看板默认落点天然一致，改造反而会新增一条
  「外部输入影响学习天」的路径，紧邻教学节奏门控约定，风险不对称。唯一折损是 `review_due`
  落地后需手工切到复习面板，文案以「去处理 →」引导。
- **`today_service` 是跨域聚合的接缝**：依赖方向单向 `today_service → {ai_learning_service,
  custom_course_service}`，反向禁止导入；只调 service 不 import repository。
  **不复用** `get_progress_summary`（会算 `_dedupe_weak_points` 的 Jaccard 重活）、
  **不复用** `count_reviews`（内部会再调一次 `list_due_reviews`）。
- **不做批量优化**：每门 `active` 课一次讲义 SELECT（N+1），个人应用课程数为个位数，可忽略。

**验证证据：**

```text
$ cd backend && python -c "import app.main; print([r.path for r in app.main.app.routes if getattr(r,'path','').startswith('/api/today')])"
['/api/today']

$ cd backend && python tests/test_today_service.py
（临时空库；45 项断言）
ALL PASS：今日待办聚合服务全部断言通过
  → 覆盖：新用户 Day1/active；25 天全通过 completed=True 且无 learn_day 待办；
    到期 vs 未到期（2 张 / 最长逾期 3 天）；A 私有到期卡不进 B 的计数；
    自定义课完成判定；total_days=0 空大纲未误判；total=5 仅过 1~4 时未误判；
    draft/generating/failed 不进待办；lesson_status not_generated/ready；
    ★ 讲义 ready 时未写 custom_course_progress、users.seeded_at 不变、关键表行数不变

$ cd backend && python tests/verify_today_api.py
（数据库副本；22 项断言）
ALL PASS：今日待办 HTTP 端到端全部断言通过
  （参考）A 到期复习 1 张；B 0 张；待办 3 条
  → 含：无 Authorization → 401、伪造令牌 → 401、契约五段齐全、
    todos 按 priority 升序、B 看不到 A 的私有到期卡与课程、
    ★ 只读性（行数快照 + users.seeded_at 全不变 + 新用户未被播种）

$ cd backend && python tests/test_user_isolation.py
[OK] 多用户数据隔离测试全部通过
$ cd backend && python tests/test_custom_course_isolation.py
[OK] 全部通过
$ cd backend && python tests/verify_generated_day_api.py
[OK] 按需生成 HTTP 端到端验证全部通过
$ cd backend && python tests/test_lesson_service.py && python tests/test_custom_course_progression.py && python tests/test_quiz_progression.py
[OK] 全部通过（三个脚本）

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
（退出码 0，无输出）
$ cd frontend && node ./node_modules/next/dist/bin/next build
✓ Generating static pages using 11 workers (15/15)
（成功，`/` 为 ƒ 动态渲染）
```

**部署提示：** 本次**无数据模型变更、无新配置项、无新 env 变量、无新 LLM 链路**，
因此**不需要** `python -m scripts.sync_schema`。只需重建前端并重启后端。

**遗留/风险：**

- 首页请求数 4 → 5；「到期复习数」由卡片与待办两处各算一次，跨请求瞬间可能不一致。
- `learn_day` 与 `review_due` 都只能落到 `/ai-learning` 默认视图，无法深链到复习面板或指定天。
- N+1：每门 `active` 课一次讲义 SELECT（预留批量 repo 方法为后续可选优化）。
- 讲义 `generating` 且已超时（崩溃残留）时，`lesson_status` 仍如实报 `generating`，
  待办会显示「生成中」。未加「超时视为失败」的规则以保持最小改动，属已知取舍。
- 错题重做闭环与连续学习天数为后续独立规划项。

---

### CHG-036 — 前端交互体验：对话输入/滚动/失败重试、生成等待提示、鉴权一次拉取、窄屏菜单

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 前端：智能对话、生成等待文案、`AuthContext`、顶栏窄屏菜单、`ConfirmModal` 焦点循环 |
| **动机** | 聊天单行框无法核对粘贴的整道题；自动滚动挂在面板外导致看不到最新回复；发送失败后原文丢失；生成等待最长 5 分钟只有一句「数十秒」；`/api/auth/me` 在顶栏/首页/管理页各拉一次；窄屏顶栏把导航和退出挤在一起 |
| **改动** | ① `ChatInput` 改为紧凑 `Textarea` 自动增高，Enter 发送、Shift+Enter 换行（避开输入法组词）。② `MessageList` 在内部滚动容器贴底，上翻读历史时不强制跟随。③ 对话发送失败保留用户气泡，Banner 提供「重试上一条」。④ Day/大纲/讲义生成中展示已等待时长，并说明「可离开本页、回来自动恢复」；Day 轮询超时可「刷新状态」。⑤ `AuthProvider` 挂在 `AppShell`，顶栏/首页/用户管理共用一次 `/api/auth/me`。⑥ 顶栏 `md` 以下收成汉堡菜单。⑦ `ConfirmModal` 打开时锁滚动、Tab 在弹窗内循环 |

**关键设计/取舍：**

- **不改后端契约**，纯前端。生成仍靠既有轮询，只补感知。
- **`Textarea` 新增 `compact`**：`cn()` 不做冲突消解，高度类必须互斥，不能靠 className 覆盖 `min-h-24`。
- **失败重试不重复插用户气泡**：失败那条已在列表里，retry 只重发，history 去掉末条。
- **登录/注册仍不进 `AuthProvider`**（`BARE_ROUTES`），避免未登录页空拉 `me`。

**验证证据：**
```text
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
（退出码 0，无输出）
```

**遗留/风险：**

- 教练提问侧栏仍是单行 `Input`（窄栏，粘贴长题场景弱于对话页）。
- 讲义「加载讲义…」在 2 秒后才切换成长等待文案，快路径不误导。
- 顶栏汉堡菜单无点击外部关闭（切路由或点「关闭」会收起）。

---

### CHG-035 — 生成等待异步化：大纲 / 讲义 / Day N+1 占位后立刻返回

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 自定义课程创建/重生成大纲、讲义 GET 只读 + POST generate、确认开课预生成 Day 1；平台课 POST /generate 后台化；前端轮询；`custom_course` 两列；接管时钟 120→300 |
| **动机** | 新建课程出大纲与首次生成内容都同步堵 HTTP（思考模式 + 共享 16384 max_tokens），用户感知等待 10–55 秒。方案 B：真耗时不变，但点按钮立刻返回「生成中」 |
| **改动** | ① `custom_course.status` 增加 `generating` / `failed`，新增 `error_message`、`generating_started_at`。② `POST /custom-courses` 与 `regenerate-outline` 先占位再 `BackgroundTasks.fill_outline_job`。③ `GET .../lessons/{day}` 只读（无行 404 `not_generated`）；新增 `POST .../lessons/{day}/generate`。④ 确认开课挂 `pregen_next_lesson(..., 1)`。⑤ `POST /ai-learning/day-content/{day}/generate` 以 `run_llm=False` 占位后挂 `continue_day_generation_job`。⑥ 自定义课 `GENERATING_TIMEOUT_SECONDS` 120→300。⑦ 前端新建课立刻进看板轮询；讲义 GET 遇 404 再 POST generate；Day 生成面板本就有轮询，POST 改为秒回 |

**关键设计/取舍：**

- **Service 默认同步、API 异步**：`create_course(run_llm=True)` / `get_or_create_lesson` / `generate_day_content()` 仍给单测与预生成用；HTTP 层才拆占位 + 后台。避免把所有既有测试改成两段式。
- **修订仍同步**：按审查意见修订失败要恢复旧稿，异步化要另存副本；本期不做。
- **不缩短内容 / 不关思考模式**（方案 A）：用户只选了 B。

**验证证据：**

```text
$ cd backend && python tests/test_async_generation.py
PASS | 自定义课接管阈值 > 240s
PASS | 占位 status=generating
PASS | 占位不调 LLM
PASS | fill 后 status=draft
PASS | 无讲义行 404 / code=not_generated
PASS | GET 讲义不调 LLM
PASS | 占位讲义 generating（不调 LLM）
PASS | generating GET 409
PASS | 后台完成后 ready
PASS | 只读 GET 不再调 LLM
[OK] 全部通过

$ python tests/test_custom_course_progression.py
[OK] 全部通过

$ python tests/test_custom_course_personalization.py
[OK] 全部通过

$ python tests/test_custom_course_isolation.py
[OK] 全部通过

$ python tests/test_generated_day_flow.py
--- 2b. POST generate 异步占位 ---
  [PASS] 占位返回 generating
  [PASS] 占位 accepted=True
  [PASS] 占位不调 LLM
  [PASS] 后台续跑后待审
  [PASS] 续跑调用 1 次 LLM
[OK] 按需生成状态机测试全部通过

$ python tests/test_generation_review.py
全部通过

$ python tests/test_generation_revision.py
全部通过

$ python tests/test_pregen_on_pass.py
[OK] 小测通过预生成回归测试全部通过

$ python -m scripts.sync_schema
发现缺失列：
  - custom_course: error_message, generating_started_at
[OK] 已补齐 2 列。

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
（退出码 0）
```

**遗留/风险：**

- 按审查意见修订（大纲 / 讲义 / Day）仍同步等待。
- FastAPI `BackgroundTasks` 随进程生命周期：进程被杀则 generating 行靠 300s 超时接管后由用户点重试。
- 存量 `custom_course` 行无两列，必须 `sync_schema`。

---

### CHG-034 — 自定义课程「期望天数」上限 14 → 30（模型自选区间保持 3~14）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 后端常量 / 创建校验 / Pydantic 请求模型；前端新建课程表单；校验器单测 |
| **动机** | 用户希望创建更长的自定义课程，但创建时「期望天数」输入框与后端校验都硬卡 14 天上限（`custom_course_constants.MAX_DAYS` 一物两用：既当用户填写上限，又当「未填时模型自选」的上限） |
| **改动** | ① `custom_course_constants.py` 新增 `MAX_TARGET_DAYS = 30`（用户显式填写上限），`MAX_DAYS = 14` 注释收窄为「模型自选上限」。② `custom_course_validate.validate_create_payload` 改用 `MAX_TARGET_DAYS`；`normalize_outline` 的自选分支**不动**。③ `schemas/custom_course_schema.py` 的 `target_days` 由 `le=14` 改 `le=30`。④ `NewCourseForm.tsx` 新增 `MAX_TARGET_DAYS` 常量，输入框 `max` 与占位符改 30 |

**关键设计/取舍：**

- **自选区间不放宽**：未填天数时模型仍按 `MAX_DAYS=14` 自选（prompt「取 3~14 之间的合理值」原样保留）。否则「不填天数」会静默生成 30 天长课，行为变化超出本次需求。
- 未改 `JSON_MAX_TOKENS`：30 天大纲 JSON 约 6k token，16384 上限余量充足；不改即不触发 ADR D23 的时钟联动复核。
- prompt 无需改动：`total_days` 必须等于「期望天数」的规则由占位符动态带入，用户填 30 即生成 30 天。

**验证证据：**

```text
$ cd backend && python tests/test_custom_course_validate.py
PASS | 创建 target_days=3 通过
PASS | 创建 target_days=29 通过
PASS | 创建 target_days=30 通过
PASS | 创建 target_days=31 → 422
PASS | 自选 total_days=15 → 502（沿用 14 上限）
PASS | 指定 30 天大纲归一成功
[OK] 全部通过

$ python -c "from app.schemas.custom_course_schema import CourseCreateRequest; ..."
30 -> 30
31 -> 拦截 OK: target_days

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
TSC_OK（退出码 0）
```

**遗留/风险：**

- 30 天大纲的单次生成耗时约为 14 天的 2 倍（按 11223 token ≈ 55s 实测锚点，30 天约 6k token ≈ 30s），仍在创建接口前端超时（`LESSON_TIMEOUT_MS = 90s`）内；若后续再抬上限需同步复核该值。
- 存量课程不受影响（本次只放宽上限，`normalize_outline` 的已有校验路径语义未变）。
- `docs/specs/2026-09-12-custom-learning-plan-design.md` 仍写「3..14」，属历史设计文档，未回改。

---

### CHG-033 — 用户 Token 额度管理 + 两级角色菜单（管理员用户管理）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-17 |
| **范围** | 后端数据模型 / 用量钩子 / 管理 API / CLI；前端顶栏、首页、`/admin/users`、BFF 白名单。依据 `docs/specs/2026-09-17-quota-and-admin-roles-design.md` |
| **动机** | 多用户后 LLM 费用无主：`llm_service` 丢弃 `response.usage`，人人平权、菜单硬编码。需要按用户月额度拦截，并让管理员能开通账号、改额度 |
| **改动** | ① `users` 增 `monthly_token_quota` / `token_used_month` / `token_usage_month`；新表 `llm_usage_event`。② `usage_scope` ContextVar + `usage_service` 月切/门控/记账（短会话，兼容 SSE 与 BackgroundTasks）。③ `LLMService` 调用前 assert、调用后记 usage；流式带 `stream_options.include_usage`。④ 全部付费入口包 `usage_scope`；超额 429；预生成额度不足只跳过。⑤ `get_current_admin` + `/api/admin/users` CRUD 额度；`GET /api/auth/me` 扩展额度字段；CLI `scripts/set_admin`（API 不能提权）。⑥ 顶栏管理员菜单 + 额度回显；`/admin/users` 管理页；BFF 白名单加 `admin` |

**关键设计/取舍：**

- 两级硬编码角色，不做角色表/菜单树——与 CHG-010「不做 RBAC」不冲突，只把门控接到已有 `is_platform_admin`。
- 主模型与审查模型共用一个额度池；Asia/Shanghai 自然月，无 cron。
- 管理员不限量（`is_platform_admin` 或 `monthly_token_quota IS NULL`）。
- 调用前 `used >= quota` 即拦；进行中允许略超。LLM 客户端不持 DB。
- 翻成 `generating` 之前再 assert，避免额度不足把生成记录打成 failed。
- JWT 仍不放角色，每次从 DB 读管理员位。

**验证证据：**

```text
$ cd backend
$ python -m scripts.sync_schema
  → 发现缺失列 users: monthly_token_quota, token_used_month, token_usage_month
  → ALTER TABLE ... DEFAULT 1000000 / 0 / VARCHAR(7)
  → [OK] 已补齐 3 个列

$ python tests/test_usage_service.py
  → 月切 / 管理员不限量 / used>=quota 拒绝 / 记账流水 / 默认 100 万
  → 全部通过

$ python tests/test_llm_json_mode.py
  → 原 1-3 项仍过；新增 4) 流式 include_usage
  → 全部通过

$ python tests/verify_quota_admin_api.py
  → 普通用户调 admin 403；管理员列表/代开；额度 0 对话 429；
    改回额度 me 剩余>0；pregen 超额不抛；不能停用自己；PATCH 无法提权
  → 全部通过

$ python tests/test_user_isolation.py
  → [OK] 多用户数据隔离测试全部通过

$ python -m scripts.set_admin --username huxiaodong
  → [OK] 已授予 huxiaodong 管理员（额度不限量）

$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit
  → 退出码 0，无错误
```

本机当时前后端未在监听 3000/8000，管理页与顶栏未做浏览器点击验证（HTTP 契约已由 `verify_quota_admin_api.py` 覆盖）。

**遗留/风险：**

- 流式若某厂商不支持 `stream_options.include_usage`，该次可能 400；目前按 OpenAI 兼容协议实施。
- SQLite 无预扣，并发两次调用可能略超月额度（个人场景可接受）。
- 上游不返回 usage 时只打警告、不扣额度。
- 首位管理员必须手工跑 `set_admin`，否则没有人能进 `/admin/users`。

---

### CHG-032 — 前端设计系统落地：设计 token + 手写零依赖 UI 原语 + 全局顶栏骨架

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | **纯前端**（`frontend/` 共 32 个文件改动 + 13 个新增 + 3 个删除）。**后端零改动，无数据模型 / API 契约 / 配置项变更**。依据 `docs/specs/2026-09-16-frontend-design-system-design.md`（已逐节确认） |
| **动机** | 前端功能健康但视觉层无系统性：① `globals.css` 只有 2 个颜色变量，`text-gray-*` 散落 314 处、`rounded-*` 194 处、`font-*` 118 处；② 无 UI 原语，`<button>` 在 20+ 文件手写 50+ 次 className，共享组件只有 ConfirmModal；③ `prefers-color-scheme: dark` 只改背景不改组件，系统暗色用户看到黑底混浅色组件；④ body 实际用 Arial，`--font-sans` 却指向 Geist；⑤ 无全局导航，页面间只能靠 CHG-030 加的「返回首页」链接 |
| **改动** | ① **设计 token**（`app/globals.css`）：用 Tailwind v4 `@theme` 定义 primary / primary-hover / primary-subtle / primary-border / ink / secondary / muted / page / surface / subtle / hover / line / line-strong / success(-strong/-subtle/-border) / warning(-*) / danger(-*)；**删除暗色媒体查询与 body 的 Arial**，字体统一走 `--font-sans`（Geist）。② **UI 原语**（新增 `components/ui/`，手写零依赖）：`Button`（primary/secondary/ghost/danger + 补充 danger-ghost/warning；sm/md + loading）、`Card`、`Badge`（neutral/blue/green/red/amber）、`Banner`（neutral/info/success/danger + 可选关闭）、`Input`、`Textarea`、`FieldError`、`PageHeader`、`Spinner`、`cn.ts`；`ConfirmModal` 从 `components/` 移入并换 token。③ **全局骨架**（新增 `components/layout/`）：`AppShell`（standard / immersive 两模式，`/login` `/register` 直通 children）包在根 `layout.tsx` 的 body 内（根 layout 仍是 Server Component，metadata 导出能力不变）；`TopNav` 56px 顶栏 = Logo + 5 项主导航（`usePathname` 高亮）+ 用户名 + 退出。④ **全量替换**：32 个文件换用 token 与原语；两个看板根容器 `h-screen`→`h-full`；删除 `components/HomeLink.tsx`、`components/LogoutButton.tsx`（职责被顶栏吸收） |

**四步渐进（每步独立可验证，对应设计文档第六节）**

| 步 | 内容 |
|---|---|
| 1 | token + 原语（不动任何页面） |
| 2 | AppShell/TopNav 接入根 layout；看板 `h-screen`→`h-full` |
| 3 | 逐页替换原语：登录注册 → 首页 → 课程列表/新建 → 错题本 → 对话 → 两个看板内部面板 |
| 4 | 清理：删 HomeLink / LogoutButton；全局 grep 无裸色号残留 |

**关键设计/取舍（含对文档的 4 处偏离，均已逐条说明理由）**

- **[偏离 1 · 已与用户确认] 正文主字色叫 `text-ink` 而非文档写的 `text-primary`。** Tailwind v4 中 `text-primary` 只能解析到 `--color-primary`，而该 token 是蓝（主 CTA）。文档 4.1 同时要 `primary`(蓝) 与 `text-primary`(gray-900) 在框架层不可能并存，故 gray-900 命名为 `--color-ink` → `text-ink`。
- **[偏离 2] 补一档 `--color-primary-border`（blue-200）。** 文档未列，但浅蓝面板（判分结果区等）只有底色没有描边会与页面几乎融为一体。
- **[偏离 3] Button 补 `danger-ghost` / `warning` 两个变体。** 文档只列四档，但 `cn()` 只做拼接、**不做类名冲突消解**：用 `className="text-danger"` 覆盖 `ghost` 的 `text-secondary` 属同组属性冲突，谁生效取决于 Tailwind 生成顺序，不可靠。列表内删除、按审查意见修订这两类高频语义因此固化为变体。同理，所有原语调用点都**不再用 className 覆盖同组属性**（如 `px-*`/`w-*`），需要限宽时用外层容器。
- **[偏离 4] 两个看板的左栏删掉了「全局导航 + 用户名/登出」块。** 文档 §3.5 要求看板「双轴结构一行不动」，此处严格指 `aside + main overflow-y-auto` 的双轴——该结构确未改动。但侧栏里那四五个全局导航项与登出块在新顶栏下**各出现两次**，且原代码注释明确写着「放在侧栏而不是页面顶部，是因为本页根容器是 h-screen、上方插 header 会把正文挤出视口」——这个理由随 AppShell 落地已不成立。故一并移除，保留看板自身的标题/进度/大纲/提问/收起。
- **standard 模式页去掉了自带左栏。** 错题本列表/详情、课程列表、新建课程、对话页原先各自有一份左侧全局导航（`w-60`/`w-64` + 手写高亮），按文档 §3.2 统一收敛为 `mx-auto max-w-5xl px-4 py-8` 居中容器，导航交给顶栏。这是「全局导航」这个决策的必然结果，不是额外改版。
- **对话页保留 `h-[70vh]` 面板。** standard 模式下文档级滚动会把输入框推走；用一个定高面板让消息区内部滚动、输入框常驻，兼顾文档要求与可用性。
- **内容块类型标签一律改中性灰。** 原先 review/knowledge/exercise/strategy 用琥珀/蓝/紫/绿四色区分，违反文档 4.1 的色彩纪律（蓝只给主 CTA 与选中态、绿红琥珀只给判分与状态），故统一 `Badge tone="neutral"`，靠文字区分类型。
- **「绿色」不再用作按钮色。** `确认生效`（生成面板）、`确认开课`（草稿大纲）、`进入 Day N`（自定义课小测）原为实心绿，现改 `variant="primary"`；绿色只保留在状态徽标与判分反馈上。
- **`text-white` 保留**：设计 token 里没有「反白字」这一档（白字只出现在实心主色/危险色按钮上），未为它单独造 token。
- **D17 双轴保护已按文档 §3.5 核对**：immersive 仅外层 `flex h-screen flex-col` + `<main className="flex min-h-0 flex-1">`，看板内 `aside`（`shrink-0`，不滚动）与 `main`（唯一页面级 `overflow-y-auto`）一行未动。`useReadingGate` 的滚动监听在 `document` 捕获阶段、用 `getBoundingClientRect()` + `window.innerHeight` 判「到底」，不依赖具体滚动容器，顶栏 56px 不改变其判据（滚动容器底边仍与视口底边重合）。
- **顺手修正**：对话页空态问候语原为硬编码「你好胡小冬！」，而系统自 CHG-010 起已支持多用户，改为「你好！我是你的专属考公助手。」。

**验证证据：**

```text
$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit
  → 退出码 0，无错误
$ node ./node_modules/next/dist/bin/next build
  → ✓ Compiled successfully in 3.3s
  → ✓ Generating static pages using 11 workers (14/14)
  → 路由表与改造前一致（/review、/register 仍为静态预渲染）
$ node --experimental-strip-types scripts/test-markdown-blocks.mjs
  → ✅ 全部通过（4 篇真实笔记的标题数/顺序/表格/代码块全量校验）

# token 确实生成了工具类（抽查产物 CSS，含变体前缀写法）
$ grep -c "\.text-ink{" .next/static/chunks/*.css                   → 1
$ grep -c "\.bg-primary{" .next/static/chunks/*.css                 → 1
$ grep -c "\.border-primary-border{" .next/static/chunks/*.css      → 1
$ grep -c "prefers-color-scheme" .next/static/chunks/*.css          → 0（暗色陷阱已删除）

# 裸色号残留检查（允许 Markdown 代码高亮等特例，本次无特例）
$ grep -rn -E '\-(gray|slate|zinc|stone|neutral)-[0-9]' app components services types hooks   → 无输出
$ grep -rn -E '\b(bg|text|border)-(blue|red|green|amber|yellow|orange|purple|pink)-[0-9]' app components → 无输出
$ grep -rn -E 'rounded-(xl|2xl)' app components          → 无输出
$ grep -rn -E 'font-(bold|extrabold|black)' app components → 无输出
$ grep -rn 'HomeLink\|LogoutButton' app components       → 无引用（两文件已删除）

# ESLint：改造后问题数下降（基线 26 → 22）
$ cd .. && git stash push -- frontend && cd frontend && node ./node_modules/eslint/bin/eslint.js . | tail -1
  → ✖ 26 problems (25 errors, 1 warning)     ← 改造前基线
$ cd .. && git stash pop && cd frontend && node ./node_modules/eslint/bin/eslint.js . | tail -1
  → ✖ 22 problems (21 errors, 1 warning)
  余下 21 个 error 全是 `react-hooks/set-state-in-effect` 与 `react-hooks/refs`
  （`hooks/useReadingGate.ts` 等**未改动文件**同样报，属既有模式），
  1 个 warning 是 `app/api/proxy/[...path]/route.ts` 未使用的 `NextResponse`，均非本次引入。
```

**遗留/风险：**

- **未做像素级视觉回归**（项目无截图基线）。文档 §7 列的六场景人工走查（登录 / 首页 / 看板 / 判分 / 弹框 / 横幅）**尚未在浏览器里执行**；D17 双轴与阅读门禁进度条只在代码层核对（理由见上），需人工确认「提问侧栏不随正文滚走」。
- **`node scripts/test-markdown-blocks.mjs` 在本机直接跑会报 `ERR_UNKNOWN_FILE_EXTENSION`**：脚本 `import` 的是 `.ts`，本机 Node 22.17 需显式加 `--experimental-strip-types`。属既有环境问题（该脚本与 `markdownBlocks.ts` 本次均未改动），上面已用带 flag 的命令取得真实输出。
- 生成面板的「确认生效」由绿色改为主色蓝后，与同排的「重新生成」（secondary）主次关系更明确，但与「生成 Day N」（同为 primary）在同屏出现时会有两个实心蓝按钮；后续若觉得吵，可考虑给「生成」降一档。
- 顶栏导航 5 项在窄屏下横向滚动而非折叠（文档 §8 明确不做移动端专项适配）。
- `AppShell` 依赖 `usePathname` 判定模式；`proxy.ts` 只有 302 重定向、无 rewrite，因此不存在 Next 文档里「rewrite 导致 usePathname 水合不一致」的风险（已核对）。

### CHG-031 — 小测作答区视觉层级整顿：主 CTA 强化、门禁横幅弱化、「重新生成」降权并加二次确认

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | 前端改 4 个文件：`components/learning/ReadingGate.tsx`、`components/ai-learning/QuizPanel.tsx`、`components/custom-course/QuizPanel.tsx`、`components/ai-learning/DayGenerationPanel.tsx`。**无数据模型 / API / 配置 / 后端变更** |
| **动机** | 小测作答区视觉问题：① 破坏性付费动作「重新生成 Day N」是实心深色最重按钮，视觉重心落在错误动作上；② 阅读门禁是两块蓝色大 banner + 双进度条，用户只能干等却最抢眼；③ 头部信息行与标题抢层级；④ 提示类横幅用主色蓝，色彩语义混乱；⑤ 选项选中态仅浅蓝底细边框，扫读时分不清选中/未选 |
| **改动** | ① 提交按钮升权：`px-4`→`px-5` + `font-medium`（两个 QuizPanel）；`DayGenerationPanel` 待审状态下的「重新生成」降为 ghost 按钮（`border-gray-300 text-gray-500`，hover 才显色）并新增 `ConfirmModal` 二次确认——`missing/failed/rejected` 时它是唯一入口，仍保持实心主按钮。② `ReadingGateBadge` 改为 ~32px 单行 slim 条：中性灰容器（`border-gray-200 bg-gray-50`），主色只给 `mm:ss` 倒计时（`font-mono tabular-nums text-blue-600`）与 4px 进度条（`bg-blue-500`，取时长/滚动两条件较小值）；解锁后折叠为绿色一行「✓ 已解锁」。③ 头部收敛：静态信息（Day N · N 题 / 答对 2 题即可进入下一天）移到标题下一行 `text-xs text-gray-400` meta 文本，标题右侧只留功能控件（Day 切换器）与状态 badge。④ 色彩纪律：提示类横幅（门禁）改中性灰，蓝只留主 CTA 与选中态，绿/红/琥珀限定判分反馈。⑤ 选项卡片：统一 `border-2`（避免选中时 1px 位移），选中 `border-blue-600 bg-blue-50/60`、未选 `border-gray-200 hover:bg-gray-50`、判分后 `border-green-500 / border-red-400`；radio `h-4 w-4 accent-blue-600`；选项 `py-2`→`py-2.5`、`space-y-1.5`→`space-y-2`；题干 `text-sm`→`text-[15px] leading-7 text-gray-900` |

**关键设计/取舍：**

- **「重新生成」只在待审状态降权**：`pending_review` 时点它会丢弃当前待审内容（破坏性）且重新付费，因此 ghost + 确认弹框；`missing/failed/rejected` 时页面上它是唯一动作，保持实心主按钮，弹框文案同时提示「只是想微调可先用按审查意见修订」。
- **门禁进度条取两条件较小值**：时长与滚动都要达标才解锁，短板即真实进度；完整明细收进 `title` 悬浮提示，单行内不再堆两组数字。
- **选项全状态统一 `border-2`**：选中/判分态边框加重不产生 1px 布局位移，代价是未选态边框略粗于之前。

**验证证据：**

```text
$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit   → 退出码 0，无错误
$ node ./node_modules/next/dist/bin/next build      → ✓ Compiled successfully in 12.3s，14 页全部生成
```

**遗留/风险：** 纯 class 级样式与一处交互（确认弹框）变更，未做像素级截图回归；倒计时 `mm:ss` 为新增展示（由既有 `requiredSeconds - dwellSeconds` 派生），门禁语义未变。

### CHG-030 — 学习体验优化包：首页仪表盘、阅读门禁、下一天确认弹框、小测通过后后台预生成

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | 后端新增 1 个文件（`app/services/pre_generation.py`）、改 3 个（`api/ai_learning.py`、`api/custom_courses.py`、`tests/test_quiz_progression.py`）、新增 1 个测试（`tests/test_pregen_on_pass.py`）；前端新增 5 个文件（`components/HomeDashboard.tsx`、`components/HomeLink.tsx`、`components/ConfirmModal.tsx`、`components/learning/ReadingGate.tsx`、`hooks/useReadingGate.ts`）、改 12 个（`app/page.tsx`、`app/login/page.tsx`、`app/register/page.tsx`、`proxy.ts`、`services/http.ts`、`AiLearningBoard`、`ai-learning/LessonPanel`、`ai-learning/QuizPanel`、`CourseBoard`、`custom-course/LessonPanel`、`custom-course/QuizPanel`、`ChatWindow`、错题列表/详情、课程列表/新建页）。**无数据模型变更、无新配置项、无新 LLM 链路（预生成复用既有生成入口）** |
| **动机** | 五项体验诉求：① 各页面没有回首页的入口，且 `/` 只是重定向没有真首页；② 用户可以不读讲义直接蒙小测题；③ 通过后立即跳天缺少缓冲确认；④ 进入下一天才触发生成，干等数十秒；⑤ 整体展示偏朴素 |

**四项能力**

1. **首页仪表盘**：`/` 由重定向改为真正的首页（Server Component 鉴权 + `HomeDashboard` 客户端组件）——欢迎语、大模型学习进度条（已过 N/25 天、待复习、薄弱点）、自定义课程/错题本/智能对话模块卡片；各功能页（chat / review / review/[id] / courses / courses/new / courses/[id] / ai-learning，含收起态侧栏）统一加「🏠 返回首页」；登录/注册成功与已登录访问登录页的默认落点从 `/ai-learning` 改为 `/`。
2. **阅读门禁**（纯前端体验约束，真正的门控仍是服务端小测成绩）：`useReadingGate` 按讲义字数估算所需停留时长（300 字/分钟，钳制 30s~300s，页面隐藏时暂停计时）+ 滚动到底部（document 捕获阶段监听 scroll，兼容看板的 `main` 页面级滚动轴），双条件满足才显示小测题目；未满足时题目区替换为 `QuizGateLocked` 占位（含实时进度）。**只门禁「未通过的当前学习天」**，已通过的天复习重练不设障碍。讲义底部渲染 `ReadingGateBadge` 双进度条（时长 + 已读百分比）。大模型学习与自定义课程两个看板同构接入（门禁状态由 LessonPanel 上报、看板持有、QuizPanel 消费）。
3. **下一天确认弹框**：满分通过（自定义课 2/3）后不再直接跳天，弹出 `ConfirmModal`「恭喜通过 Day N，是否进入 Day N+1」；确认后大模型学习侧同时切换讲义与小测（新增 `focusDay` 联动），取消则留在当天。
4. **后台预生成**（替代「流式生成」方案）：小测提交判分是明确的 POST 用户动作，通过后由 FastAPI `BackgroundTasks` 在 threadpool 里用**独立 DB 会话**复用既有生成入口预生成下一课——大模型学习走 `generate_day_content`（结果仍是私有 + 待审，需人工确认生效），自定义课程走 `get_or_create_lesson`（原本 GET 时同步生成 10–40s，预生成后进入下一天通常即时可读）。

**关键设计/取舍**

- **预生成不新开任何生成路径**：门控（非当前待学天/平台课已覆盖/已在生成/已待审 → 零花费早退）、`generating` 占位、超时接管、并发 IntegrityError 兜底全部沿用既有实现；预生成失败只记日志绝不抛出，用户仍可在生成面板手动重试。规则 15 的口径随之修订为「**GET 接口只读**；POST 中只有 `/generate`（显式）与小测提交（通过后顺带预生成）会调 LLM」。
- **预生成不改任何时钟**：它与「手动点生成」共用 ADR D23 那一套（`JSON_MAX_TOKENS` / read 120s / `GENERATING_TIMEOUT_SECONDS` 300s），BackgroundTasks 在响应返回后执行，不占用前端请求超时；BFF 白名单与超时常量均未动。
- **门禁是体验约束不是安全边界**：`GET /quiz` 依然只读且可直接调用——防止「不读就蒙题」靠 UI 隐藏即可，无须服务端拦截（否则会误伤复习重练与 API 调用方）。
- **滚动进度测算**：scroll 事件不冒泡，hook 在 `document` 上以捕获阶段监听，因此不需要知道页面级滚动容器是哪一个（两个看板的 `main` 轴都覆盖）；「到底」判定为内容底部进入视口底部上方 80px。
- **test_quiz_progression 数据口径修正**：该测试断言真实账号「Day 5 无题目」，但今天已真实生成并生效 Day 5——属数据漂移导致的存量失败（与本次改动无关）。场景 6 改写为「Day 5 已有题 → next_day=5」，all_done 场景顺延到 Day 6（新增 6b）；`pass_through` 清成绩范围从 1–4 扩到 1–25。

**验证证据**

```text
$ cd backend
$ python tests/test_pregen_on_pass.py
  → [OK] 16 项全部通过：
    满分通过 Day4 → 调度预生成 Day5 一次；未满分（2.0）不调度；
    自定义课 2/3 通过 → 调度预生成下一讲，未通过不调度；
    wrapper 非当前待学天零花费早退（不调 LLM、不落记录）；
    wrapper 当前待学天真预生成 → pending_review 且含 3 题；
    wrapper 底层异常只记日志不抛出；越界天数直接返回
$ python tests/test_generated_day_flow.py   → 12 组场景 [OK]
$ python tests/test_quiz_progression.py     → 全部通过（含新口径 6/6b）
$ python tests/test_custom_course_progression.py → 29 项 [OK]
$ python tests/verify_generated_day_api.py  → 47 项断言 [OK]（含「GET 不触发生成」回归）
$ python -c "import app.main"               → import OK
$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit   → 无错误
$ node ./node_modules/next/dist/bin/next build      → Compiled successfully，14 页生成（/ 为动态页）
```

**遗留/风险：**

- 门禁状态只存于浏览器会话（不按天持久化）：刷新页面后当前学习天需重新读满时长——刻意为之，重读符合「先复习再测」的意图。
- 停留时长按 300 字/分钟估算且不打点回传，无法按个人速度校准；若普遍偏长可调 `CHARS_PER_MINUTE`。
- 预生成与「手动点生成」并发时靠 `generating` 占位互斥（已含超时接管），不会双开付费生成；但自定义课 `GENERATING_TIMEOUT_SECONDS=120` 仍不符合规则 16（CHG-028 已记），与本次无关、未动。
- 首页指标是四处接口并行拉取、各自失败互不影响；未做聚合接口，量级小暂不需要。

### CHG-029 — 修复自定义课看板兄弟节点共用 `key={contentRev}` 导致控制台 “same key, `0`”

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | `frontend/components/custom-course/CourseBoard.tsx`。**无数据模型 / API / 配置变更** |
| **动机** | 进入已开课的自定义课程时，页面控制台报 `Encountered two children with the same key, \`0\``，堆栈落在 `CourseBoard.tsx` 的 `QuizPanel` |
| **改动** | `LessonPanel` / `QuizPanel` 的 key 改为 `lesson-${contentRev}` / `quiz-${contentRev}`：修订后仍靠自增 `contentRev` 强制重挂，但兄弟节点身份不再碰撞 |

**关键设计/取舍**

- **不是 QuizPanel 内部 list key 重复。** 堆栈指向 `QuizPanel` 是因为它是 fragment 里第二个带 `key={contentRev}` 的兄弟。CHG-027 为了修订后重拉讲义与小测，给两个面板都加了 `key={contentRev}`，初始值为 `0`，React 的 key 作用域是同一父节点下的兄弟，两个 `0` 非法。
- **不把 `selectedDay` 编进 key。** 切天走 props 更新即可；`contentRev` 只服务于「修订成功必须整挂重拉」。

**验证证据：**
```text
$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit
  → 无错误
```
本机无浏览器自动化，未能在页面上点进课程消掉控制台警告；请刷新 `/courses/1` 后确认 Console 不再出现 same key。

**遗留/风险：** 无。`contentRev` 自增后两个 key 仍成对变化，修订重挂语义不变。

### CHG-028 — 修复自定义课 GET 讲义并发插入进度时的 UNIQUE 500

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | `backend/app/repositories/custom_course_repository.py`（`upsert_progress`）；`backend/tests/test_custom_course_progression.py` 增补断言。**无数据模型 / API 契约 / 配置变更** |
| **动机** | 用户通过 Day1 后打开 Day2，`GET /api/custom-courses/1/lessons/2` 报 500：`UNIQUE constraint failed: custom_course_progress.user_id, custom_course_progress.course_id, custom_course_progress.day`。真实库里 Day2 讲义已 `ready`、进度行已写入（`studied_at=2026-09-16 06:06:18` UTC），紧接着 14:06:19 本地时间另一次提交 ROLLBACK——是并发双发，不是数据损坏 |
| **改动** | `upsert_progress` 在「先查后插」撞上 `uq_custom_course_progress_day` 时回滚、按唯一键重读，再走更新分支（与 `add_lesson` 的并发兜底同构）。调用方 `_ensure_progress_row` / `submit_quiz` / 讲义修订重置进度无需改签名 |

**关键设计/取舍**

- **根因是 check-then-insert 竞态，不是缺唯一约束。** 进度表约束完好；`GET /lessons/{day}` 生成成功后调用 `_ensure_progress_row`。前端 `LessonPanel` 的 `useEffect`（React Strict Mode 开发态双挂）加上 `getLesson` 对 409 `generating` 的轮询，会在「讲义已 READY、进度行尚未提交」的窗口里再发一次 GET。两个会话都判定「无进度行」再 INSERT，后提交者 500。胜出的那次其实已经写成功，所以库里能看到 Day2 进度。
- **修在 repository 而不是 API。** `add_lesson` 已对讲义唯一键做了同样兜底；进度插入是第二个未加保护的唯一键。`IntegrityError` 后重读再更新，与既有 upsert 语义一致（部分字段 `setattr`）。
- **不改前端双发。** Strict Mode 双挂与 409 轮询是合法行为；后端应对并发幂等。取消轮询会让「正在生成」变成用户可见死等。

**验证证据：**
```text
$ cd backend
$ python tests/test_custom_course_progression.py
  → [OK] 全部通过
    PASS | 并发 GET Day2 无 UNIQUE 500: [] (期望 [])
    PASS | 并发 GET Day2 无其它异常: [] (期望 [])
    PASS | 并发 GET Day2 至少一次成功: True (期望 True)
    PASS | Day2 讲义 ready: 'ready' (期望 'ready')
    PASS | 撞唯一键后进度行仍在: True (期望 True)
    PASS | 撞唯一键后 Day2 仍一行: 1 (期望 1)
$ python tests/test_generation_revision.py
  → 全部通过（含 revise_lesson 重置小测进度，覆盖 upsert 更新分支）
```

**遗留/风险：** 自定义课 `GENERATING_TIMEOUT_SECONDS` 仍是 120（AGENTS 规则 16 已标明不符合「必须大于一次生成最长耗时」）。超时接管会让两个请求都走完整生成，进度插入的竞态窗口更大；本次 IntegrityError 兜底覆盖该路径，但时钟本身未抬。

### CHG-027 — 新增「按审查意见修订」：审查 issues + 原文回喂主模型定向改稿，手动闭环「审 → 改 → 再审」

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | 后端新增 2 个文件（`app/services/generation_revision_prompt.py`、`tests/verify_generation_revision_api.py`）、改 4 个（`api/custom_courses.py`、`api/ai_learning.py`、`custom_course_service.py`、`ai_learning_service.py`）；前端改 7 个（`GenerationReviewPanel`、`customCourseService`、`aiLearningService`、BFF `proxy/[...path]/route.ts`、`DraftOutline`、`CourseBoard`、`DayGenerationPanel`）；扩充 `tests/test_generation_revision.py`（16 项）。**无数据模型变更、无新配置项、无新时钟** |
| **动机** | CHG-026 的审查结论「仅建议」，但用户看完问题清单后**没有任何工具化的下一步**：大纲只能「重新生成」整单从零重写（未被点名的好部分也被随机化）；讲义与 Day N+1 连重生成入口都没有（CHG-026 遗留明确记了「讲义仍不能重生成」）。而审查意见本身是结构化的（`target` / `problem` / `severity` / `suggestion`），天然适合作为定向修订的输入 |
| **改动** | 新增三个手动触发的修订 POST：把当前生成物原文 + 审查 issues 回喂**主生成模型**，输出针对性修订后的**完整新稿**；修订成功即清空旧审查结论，形成「审 → 改 → 再审」的手动循环 |

**新增能力**

| 接口 | 说明 |
|---|---|
| `POST /api/custom-courses/{id}/revise-outline` | 修订草稿大纲（仅 `draft`，否则 409）；LLM 失败 502 **不落库**，旧大纲原样保留 |
| `POST /api/custom-courses/{id}/lessons/{day}/revise` | 修订某天讲义（仅 `ready`，同步重写含小测）；成功后**重置该天小测进度**并重建 chunk |
| `POST /api/ai-learning/day-content/{day}/revise` | 修订按需 Day 内容（仅 `pending_review` / `active` 且 day==current_day）；复用 `/generate` 的门控与状态机 |

三条链的共同前置：审查结论已存在且 `issues` 非空，否则 **400「请先审查…再按审查意见修订」**——先审是修订的硬前置，也堵住「拿修订当免费重生成」的口子。

**关键设计/取舍**

- **手动触发，不自动重生成。** 审查 `fail` 不会自动改稿——自动重生成 = 每次审出问题就静默烧一次生成费，且破坏 CHG-026「仅建议、人工在环」的边界。用户看完清单自己点按钮；修订入口只渲染在「已审查且（`fail` 或存在 `high` 问题）」时（前端 `canRevise`）。
- **修订走主模型，不用审查模型改稿。** 改稿必须满足生成侧全部硬约束（JSON 结构 / 天数 / 知识点数 / 题数预算 / 资料节选注入），它们只存在于生成 system prompt 与 `normalize_*` 校验里；审查模型既没有生成 prompt 也没有这些约束，让它改稿等于质检员越权上岗，产出还会被硬校验整单打回。因此三条修订链分别复用 `_generate_outline` / `_render_lesson_prompt` / `_render_day_prompt` 的 system prompt，仅替换 user_prompt——新增纯函数 `render_revision_instruction`（独立文件，与审查 prompt 刻意分居：审查产出「意见」，修订把「意见」回喂主模型，方向相反）渲染「原文 + issues + 修订纪律」。
- **不新增第四套时钟。** 修订与首生成同链路（主模型 `complete_json` + 同一套 `normalize_*`），复用 ADR D23 生成时钟；前端 `customCourseService` 大纲/讲义用 `REVISE_TIMEOUT_MS = 300_000`、BFF 同名同值（`isGenerationRevisePost` **精确白名单**命中三个修订 POST，对齐 CHG-026 白名单原则），`aiLearningService.reviseDayContent` 直接复用既有 `GENERATE_TIMEOUT_MS`（同为 300_000）。与 REVIEW 四件套（16384 / 120s / `max_retries=0` / 300s）彼此独立、互不约束。
- **Day 修订复用生成状态机，失败用内存原稿恢复。** `revise_day_content` 走 `generate_day_content` 同一条路：`active` 先撤物化 chunk（`delete_generated_chunks` + 检索桶失效）→ `restart_generated`（清旧稿与 `ai_*` 审查列，**不动人工 `reviewed_at`**）→ `_call_llm_and_store`（新增 `revision` 参数，命中时 user_prompt 换成修订指令，其余流程不变）。因为 `restart_generated` 会清空旧稿，修订前先把原稿**留存内存**，LLM 失败时用它恢复回 `pending_review`——「修订失败把待审稿弄丢」不发生；`active` 修订失败后物化卡已撤下，需重新「确认生效」。
- **讲义修订成功重置该天小测进度。** 题目已变，旧成绩对新题无意义：`quiz_taken` / `passed` / `quiz_score` / `answers` 清空、`studied_at` 保留（`upsert_progress` 是部分字段更新，天然只动传入键）；随后按新稿重建 chunk 并失效检索桶。修订失败（LLM / 校验）**不落库**，旧稿与旧成绩原样保留。
- **`_render_lesson_prompt` 是零行为变化重构。** 讲义 system prompt 从 `get_or_create_lesson` 的内联段抽成方法，供「正常生成」与「修订」共用（两者只差 user_prompt）；`test_lesson_service.py` 24 项全绿锁定无行为漂移。
- **大纲修订回放选填背景。** `revise_outline` 回放已存的 `description` / `learner_identity` 与资料块，与 `regenerate_outline` 一致；`_generate_outline` 加可选 `user_prompt` 参数，缺省行为不变。
- **前端强制重挂内容面板。** 讲义修订成功后 `CourseBoard` 用 `contentRev` 强制重挂 Lesson/Quiz 面板——讲义被重写、该天小测被重置，两个面板本地都没有可合并的副本，必须整体拉新。

**验证证据**

```text
$ cd backend
$ python tests/test_generation_revision.py
  → 全部通过（16 项：4 纯函数 + 12 数据库副本）
  # 纯函数：原文注入 / issues 渲染 / suggestion 为空不编造 / 缺 target 跳过 /
  #         非 dict 条目跳过 / issues 全空占位 / 含 "JSON" 字样 / severity 缺省 medium /
  #         review 非 dict 防御
  # 数据库副本：
  #   revise_outline：修订成功清审查三列 / 未审查 400 / 非 draft 409 / 失败 502 不落库
  #   revise_lesson：清审查三列 + 重置小测进度（studied_at 保留）+ 重建 chunk /
  #                  非 ready 409 / 未审查 400 / 失败 502 不落库
  #   revise_day_content：pending_review 成功（reviewed_at 不变）/ active 撤下已物化 chunk /
  #                       失败恢复原稿 / day 锁定 409 / 无记录 404 / 未审查 400
$ python tests/verify_generation_revision_api.py → 28 项断言全部通过
$ python tests/test_generated_day_flow.py        → 12 组场景 [OK]
$ python tests/test_lesson_service.py            → 24 项 [OK]
$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit → 无错误
$ node ./node_modules/next/dist/bin/next build    → Compiled successfully，14 页生成
```

**遗留/风险：**

- 「只改被指出的点」靠 prompt 纪律约束（修订指令明写「未被提及的部分一律保持原样、原文照搬」），主模型仍可能顺带改动未点名部分——修订成功即清旧结论，**新稿需重新审查确认**，这正是「审 → 改 → 再审」循环的用法。
- 讲义与大纲修订是**同步阻塞且全程不切状态**（讲义保持 `ready`、课程保持 `draft`，LLM 跑完才写库）：与首次生成用 `generating` 占位互斥不同，同一账号并发双开会各调一次 LLM、后写者胜——沿用 `regenerate_outline` 既有形态的取舍，前端按钮 `revising` disabled 挡住单页连点；Day 修订无此窗口（`restart_generated` 落 `generating` + 接管阈值互斥）。
- `REVISE_TIMEOUT_MS` 是前端 services 与 BFF 的**两处同值常量**（`aiLearningService` 复用 `GENERATE_TIMEOUT_MS`，三处同为 300_000）；将来调整必须同步，且与 REVIEW 四件套无关、互不联动。

### CHG-026 — 新增「生成内容 AI 审查」：由第二家模型审查大纲 / 讲义 / Day N+1（仅建议，不门控）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-16 |
| **范围** | 后端新增 4 个文件、改 9 个；前端新增 2 个、改 8 个；新增 2 个测试脚本；`backend/.env.example`、`AGENTS.md`；**3 张表各加 3 列**（共 9 列，须部署时 `sync_schema`） |
| **动机** | 现有 LLM 生成物**只有结构性校验，没有语义质量把关**：`normalize_outline` 只验天数/连续性/objectives 条数，`normalize_lesson` / `normalize_generated_day` 只验「3 题 / A-B-C-D / 正文不含『正确答案』」。**答案写错时结构校验完全无感**，而自定义课的「2/3 过关」与大模型学习的「满分推进」都建立在答案正确的前提上——一次错误答案会让门控误判并写进错题本 |
| **改动** | 为三类生成物各加一个按需触发的审查 POST，由**独立厂商**的模型给出 `pass/warn/fail` + 问题清单；结论只建议，不门控、不自动重生成 |

**新增能力**

| 接口 | 说明 |
|---|---|
| `POST /api/custom-courses/{id}/review-outline` | 审查草稿大纲（仅 `draft`） |
| `POST /api/custom-courses/{id}/lessons/{day}/review` | 审查某天讲义与小测（讲义须 `ready`） |
| `GET  /api/custom-courses/{id}/lessons/{day}/ai-review` | 只读回结论（质检面板刷新专用） |
| `POST /api/ai-learning/day-content/{day}/review` | 审查 Day N+1 内容（`pending_review` 或 `active`） |

**关键设计/取舍**

- **审查模型独立厂商，且绝不回落主模型。** 新增 `REVIEW_LLM_BASE_URL` / `REVIEW_LLM_API_KEY` / `REVIEW_LLM_MODEL_NAME`，三项任一为空 → 审查接口 **503**、前端**不渲染按钮**（详情 GET 带 `ai_review_available` / `ai_review_model_name` 投影，读 settings 与行无关）。`LLMService.__init__` 改为可选覆盖参数，判断一律用 `is None`——**空串是 falsy，写成 `or` 会静默回落主密钥**，正好破坏「异源交叉验证」这件事本身（已有单测锁定该写法）。
- **禁止调用 `custom_course_llm.complete_json`。** 它写死模块级 `llm_service` 单例，审查会打到**生成用的主模型**上，变成「自己审自己」还多花一次钱。审查走自己的 `chat_completion` 策略：首次 `json_mode=True` + `max_tokens=8192` + `temperature=0.2`；**仅当**「HTTP 400 且明确不支持 `response_format`」或「返回空内容/解析失败」才降级文本重试一次；401/403/429/5xx/超时**立即 502、不再试**（降级只会加倍等待或重复撞限流）。单测对模块源码做 `complete_json(` 扫描 + 毒化该函数后跑全流程，双重锁定。
- **落库前校验内容指纹。** 审查是「先调 LLM、后落库」的长事务（最坏 120 秒），期间用户完全可能点「重新生成」。因此开始时对**实际送进模型的待审内容**算 sha256，落库前 `expire_all()` 重读并重算，不一致或状态已变 → **409 且不写库**（保留上一次成功结论）。前端按钮的 loading 只能防同一按钮连点，防不住这条路径。
- **内容一被重写即清空结论。** 大纲 `regenerate_outline`、讲义进入 `generating`（首次占位/失败重试/超时接管）与写成 `ready`、Day 的 `restart_generated` / `save_generated_content` / `set_generated_failed` 全部清 `ai_*`；`approve` / `confirm` **不清**（内容没变）。★ `restart_generated` **只清 `ai_*`，禁止动 `reviewed_at`**——后者是**人工**审核（approve/reject）的轨迹，两者语义无关（已有断言）。
- **讲义审查不并入 `GET lessons`，另开独立只读接口。** 该 GET 的契约是「学习视图、quiz 无答案」（既有单测锁定），而审查意见（尤其 `correctness`）可能直接点出答案，塞进去即破坏契约。日内容同理：`ai_review` 与 `GeneratedDay.review`（**复习衔接块数组**）严格分名，混用会让复习衔接块被审查结论覆盖。
- **审查时钟是独立四件套**（8192 token / read 60s / 最多 2 次 LLM / 前后端与 BFF 150s），与 ADR D23 的生成时钟**同构但不是同一套**：复用生成的 read=120s 会让两次尝试到 240s、直接超过 BFF 熔断。**未触碰** `GENERATING_TIMEOUT_SECONDS` / `JSON_MAX_TOKENS` / `REQUEST_TIMEOUT`。
- **审查不参与生成状态机**：不把行打成 `generating`、不读不写接管逻辑；只用只读入口取生成物（讲义不存在 → 404，**不**调用 `get_or_create_lesson`），避免「审查顺手生成一整天讲义」这种静默烧钱。
- **能力边界写进 UI**：审查模型同样是 LLM，**不执行代码**、也看不到用户上传的资料原文（不注入资料正文）。因此「第 2 题答案应为 C」只是另一家模型的判断，**不是标准答案**；结论仅建议、绝不门控。讲义与 Day 审阅区把 `correctness` 类问题**默认折叠**，避免一展开就看到答案而让「自己先作答」的门控失效。
- **数据落点用生成物表的 `ai_*` 列**（不新建审查表）：随记录天然受属主约束，且只需保留「最新一次结论」。列名一律带 `ai_` 前缀，与 `reviewed_at`（人工审核）和 `review`（复习衔接/错题复盘）彻底分开。
- **前端 BFF 用精确白名单**（对齐既有 `isLessonGet`），禁止 `startsWith("review")`：错题 `POST /review/analyze`、间隔复习 `ai-learning/review/{id}/complete` 都不是本功能，误命中会把它们也塞进 150s 超时。

**验证证据**

```text
# ① 数据模型：3 张表 9 个新列（无迁移工具，必须 sync_schema）
$ cd backend && python -m scripts.sync_schema --dry-run
发现缺失列：
  - ai_learning_generated_day: ai_review, ai_reviewed_at, ai_review_model
  - custom_course: outline_ai_review, outline_ai_reviewed_at, outline_ai_review_model
  - custom_course_lesson: ai_review, ai_reviewed_at, ai_review_model
[DRY-RUN] 未修改数据库。

$ python -m scripts.sync_schema
  + ALTER TABLE "ai_learning_generated_day" ADD COLUMN "ai_review" JSON
  + ALTER TABLE "ai_learning_generated_day" ADD COLUMN "ai_reviewed_at" DATETIME
  + ALTER TABLE "ai_learning_generated_day" ADD COLUMN "ai_review_model" VARCHAR(100) DEFAULT ''
  + ALTER TABLE "custom_course" ADD COLUMN "outline_ai_review" JSON
  + ALTER TABLE "custom_course" ADD COLUMN "outline_ai_reviewed_at" DATETIME
  + ALTER TABLE "custom_course" ADD COLUMN "outline_ai_review_model" VARCHAR(100) DEFAULT ''
  + ALTER TABLE "custom_course_lesson" ADD COLUMN "ai_review" JSON
  + ALTER TABLE "custom_course_lesson" ADD COLUMN "ai_reviewed_at" DATETIME
  + ALTER TABLE "custom_course_lesson" ADD COLUMN "ai_review_model" VARCHAR(100) DEFAULT ''
[OK] 已补齐 9 个列。

# ② 新增回归测试（纯函数 + 客户端契约 + 数据库副本），105 项断言
$ python tests/test_generation_review.py
  [PASS] ×105 → 全部通过
  # 摘几条关键断言：
  [PASS] 审查客户端不是主模型单例
  [PASS] base_url 用 REVIEW_LLM_BASE_URL / model 用 REVIEW_LLM_MODEL_NAME
  [PASS] 审计 read 超时为 60s（不是生成的 120s）
  [PASS] 空串 model_name 不回落主模型名
  [PASS] __init__ 用 `is None` 而非 `or` 判断覆盖参数
  [PASS] 空串 REVIEW_LLM_API_KEY → 503（不回落主密钥）
  [PASS] 源码中不存在 complete_json( 调用 / 毒化 complete_json 后审查仍可完成
  [PASS] services/aiLearningService.ts、customCourseService.ts、proxy/[...path]/route.ts 超时常量与后端同值（150_000）
  [PASS] 未配置 → 503 / 他人课程 → 404 / 非 draft 大纲 → 409（code=not_draft）
  [PASS] 审查期间大纲被重写 → 409（code=content_changed）+ 指纹冲突时不落库
  [PASS] 重新生成大纲后结论被清空
  [PASS] 讲义被重写后结论被清空 / 学习视图仍不含 ai_review / 学习视图的 quiz 仍无 answer
  [PASS] restart 后 ai_review 被清空 / restart **不动**人工 reviewed_at
  [PASS] 写入新稿后 ai_review 被清空 / 标记失败后 ai_review 被清空
  [PASS] 审阅视图的 review 仍是复习衔接块数组（未被审查结论覆盖）

# ③ 新增 HTTP 端到端（真实路由 + 鉴权 + Pydantic 序列化；审查模型用桩，不烧钱），59 项断言
$ python tests/verify_generation_review_api.py
  [PASS] ×59 → 全部通过
  # 第 0 节专测「从未审查时的空结论契约」（见下方「交付前审查修复」①）：
  [PASS] ★ 未审过时 review 必须是 {}（不得被补齐成 verdict=warn）
  # 只在这一层才暴露的三件事：
  [PASS] ★ Pydantic 未吃掉 ai_review（GeneratedDayResponse 已扩展）
  [PASS] 讲义 GET quiz 仍无 answer / 响应体无 ai_review / 无 outline_ai_review
  [PASS] 未配置时大纲/讲义/Day 审查 → 503（×3）
  [PASS] 未配置时详情 available=false（前端隐藏按钮）
  [PASS] 内容被重写 → 409 + 冲突时不写库（仍为空结论）
  [PASS] 刷新详情后结论仍在（outline_ai_review）

# ④ 既有回归（16 个脚本）
$ for t in test_quiz_progression test_lesson_service test_ai_learning_parser test_retriever \
    test_llm_json_mode test_llm_json_parse test_generated_day_flow test_generated_day_validate \
    test_generated_day_isolation test_custom_course_progression test_custom_course_isolation \
    test_custom_course_personalization test_custom_course_validate test_custom_course_chunker \
    test_security test_generation_review; do python tests/$t.py; done
全部通过（除 test_quiz_progression 的 3 项既有失败，见「遗留」）
$ python tests/test_user_isolation.py     → 仅 L11 既有失败（与 CHG-024 记录一致）
$ python tests/verify_generated_day_api.py → [OK] 全部通过

# ⑤ 前端
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit   → TSC OK（无输出）
$ node ./node_modules/next/dist/bin/next build                     → ✓ Compiled / Finished TypeScript / 14/14 静态页
```

**⚠️ 交付前审查修复（同日，仍属本条目）**

外部模型审查指出 4 条测试没盖到的**真实用户路径**问题，均已复现并修复
（第 ① 条是 Critical：界面会给用户看一份**凭空的审查结论**）：

| # | 问题 | 根因 | 修复 |
|---|---|---|---|
| ① | **从未审查的讲义被显示成「有可疑点 / 评分 0」** | `LessonAiReviewResponse.review` 声明为**带默认值**的 `GenerationReview`（`verdict` 默认 `"warn"`），服务层返回的 `{}` 被 Pydantic **补齐成完整结论**；前端又用「`verdict` 是否存在」判断审过没有 | schema 改回**裸 `dict`**（与规格「无结论时 `review` 为 `{}`」及 `GeneratedDayResponse.ai_review` 口径一致）；前端改用 `Boolean(reviewedAt)` 作**唯一判据**，`verdict` 只用于渲染且做防御 |
| ② | **首次打开某一天，质检区停在「暂无内容可质检」且永不恢复** | 质检区与 `LessonPanel` 并行挂载，而 `GET lessons` 会**同步生成**讲义（10–40s）：讲义行尚未落库 → 404 | 404 时按 3s × 40（≈120s）**静默轮询**，讲义行一出现即停止；文案改为「讲义尚未就绪——上方正在生成时这里会自动刷新」+「立即刷新」 |
| ③ | **所有 409 都被说成「内容已更新」** | 前端只按 `status === 409` 分支，丢掉了后端已给的业务 `code` | 按 `err.code` 分支：`content_changed` →「内容已更新，请重新审查」；`not_ready` / `not_draft` **透传后端中文文案**（形如「讲义当前状态为 generating，只有已就绪的讲义可以审查」） |
| ④ | HTTP 层漏测「空结论序列化」 | 只测了「POST 之后能读回结论」，没测**从未审查**时的 body | 新增第 0 节断言（讲义只读接口 / generating 讲义 / Day 内容 的空对象契约）+ `not_ready` 的 code 断言，并做了**修复前后对比** |
| ⑤ | 切 Day 后正确性折叠状态残留（Minor） | `showCorrectness` 是面板内部状态，换天未重建 | `LessonReviewSection` 给面板加 `key={`${courseId}-${day}`}` |
| ⑥ | BFF 的 `isLessonGet` 过宽（Minor） | `segments[2] === "lessons"` 会把廉价的 `GET .../ai-review` 也套上 90s Abort，与本文件「精确白名单」原则相悖 | 补上 `segments.length === 4` |

**两条经核实不采纳（附理由）：**

- 「指纹校验与写入不是同一拍」：`set_generated_review` 内部的 `get_generated_day` 拿到的是**同一个 identity-map 实例**（SQLAlchemy 不会用库里的值覆盖已加载对象的属性），所以赋值落在刚校验过的那份快照上；真正长的窗口（LLM 40–120s）已被指纹覆盖，剩余窗口是微秒级，加 `UPDATE ... WHERE fingerprint` 属过度设计。
- 「`reviewed_at` 是无时区 ISO，前端 `new Date` 会偏几小时」：确认属实（`datetime.utcnow().isoformat()` 无 tz，JS 按**本地**解析，东八区会早 8 小时）。本次只在审查面板内补 `Z` 按 UTC 解析；错题本等其它时间戳仍是既有写法——项目尚无统一时区约定，不在本次范围。

**修复验证证据：**

```text
# ① 修复前后对比（临时把 schema 改回带默认值的模型，跑同一份断言）
$ python tests/verify_generation_review_api.py
  [FAIL] ★ 未审过时 review 必须是 {}  期望={} 实际={'verdict': 'warn', 'score': 0, 'summary': '', 'issues': []}
  [FAIL] generating 讲义不得伪装成有结论  期望={} 实际={'verdict': 'warn', 'score': 0, ...}
# 恢复修复后
$ python tests/verify_generation_review_api.py
  [PASS] 未审过的讲义只读接口 → 200 / ★ 未审过时 review 必须是 {} / reviewed_at 为空串 / model 为空串
  [PASS] generating 讲义只读接口 → 200 / generating 讲义不得伪装成有结论
  [PASS] ★ 未审过的 Day 内容 ai_review 必须是 {}
  [PASS] 无讲义行 → 404（day 3） / 讲义生成中 → 409（code=not_ready，day 2） / Day 生成中 → 409（code=not_ready，day 7）
  全部通过（59 项）

$ python tests/test_generation_review.py
  [PASS] 未审查时只读接口 review 为 {} / reviewed_at 为空 / model 为空
  全部通过（105 项）

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit   → TSC OK
$ node ./node_modules/next/dist/bin/next build                     → ✓ 构建成功（14/14 静态页）
```

**⚠️ 实测标定后的时钟修正（同日，仍属本条目）**

接上条：规格 §9.2 的四个值是**按估算**定的（「两次 read 60s ≈ 120s」）。接入真实厂商
（智谱 **GLM-5.3-Flash**）后做冒烟测试，实测数据推翻了该前提，因此按实测重定四个值。

实测发现的**两个**问题（网线层抓包证实，非推测）：

1. **`read=60s` 正好踩线。** 该模型**强制思考、关不掉**（官方文档：`thinking.type` 仅支持 `enabled`），
   reasoning token 计入 `max_tokens`。三次标定：**50.3s / 57.0s / 60.5s**（输出 5.5k token ≈ 92 token/s），
   上界已越过 60s。
2. **openai SDK 的隐藏重试让一次审查变成两次真实调用。** SDK 默认 `max_retries=2`，
   会静默重发读超时/5xx 的请求。网线层实测一次大纲审查发了 **2** 次请求
   （第 1 次 60.1s 读超时 → 第 2 次 47.0s 成功），**总耗时 108.3s 且双倍计费**。
   这使「最多 2 次 LLM 调用」的时钟口径失效——真实次数是 `我们控制的次数 × (1 + SDK 重试)`。

| 常量 | 原值 | 新值 | 依据 |
|---|---|---|---|
| `REVIEW_JSON_MAX_TOKENS` | 8192 | **16384** | 实测 reasoning 占 8192 的 60%（输出 5.4k token 时 reasoning 4.9k）；给约 3 倍余量 |
| `REVIEW_REQUEST_TIMEOUT.read` | 60s | **120s** | 实测单次 p100 = 60.5s，原值刚好踩线 |
| 单次审查最多 LLM 次数 | 2（+ SDK 隐藏 2） | **2（`max_retries=0`）** | 关掉隐藏重试，次数完全由 `_call_review_llm` 策略决定，时钟才可算 |
| BFF / 前端 `REVIEW_TIMEOUT_MS` | 150_000 | **300_000** | 覆盖 2×120s + 余量，与「生成 Day」同值；三个文件必须同值（有断言） |

**改法**：`LLMService.__init__` 新增可选 `max_retries`，**None 时不传该参数**（既有调用链行为零变化，
单测断言主模型单例仍是 SDK 默认 2）；审查客户端显式传 `REVIEW_MAX_RETRIES = 0`。

**修复验证证据：**

```text
# ① 标定（临时客户端：read=120s 且 max_retries=0，只读不写库）
$ python <timing-probe>
第 1 次：总  50.3s  网线请求 1 次  finish=stop  completion_tokens=4607  reasoning=4003  JSON 可解析=True
第 2 次：总  57.0s  网线请求 1 次  finish=stop  completion_tokens=5380  reasoning=4771  JSON 可解析=True
第 3 次：总  60.5s  网线请求 1 次  finish=stop  completion_tokens=5544  reasoning=4879  JSON 可解析=True
成功 3/3 次：耗时 min=50.3s max=60.5s avg=55.9s
reasoning_tokens：min=4003 max=4879（占 max_tokens=8192 的 60%）

# ② 网线层抓包（修复前）
审查客户端 max_retries : 2
service 总耗时 = 108.3s
网线层 HTTP 请求次数 = 2
  第 1 次：60.1s  status=None  url=https://open.bigmodel.cn/api/paas/v4/chat/completions   ← 读超时
  第 2 次：47.0s  status=200                                                              ← SDK 静默重试

# ③ 修复后复测（真实调用 × 3，副本库、合成内容）
  max_retries = 0 / read = 120.0s / REVIEW_JSON_MAX_TOKENS = 16384 / 超时 = 300000 ms
  [大纲审查]     耗时 57.6s  网线请求 1 次  verdict=warn  score=70  issues=4
  [讲义审查]     耗时 37.2s  网线请求 1 次  verdict=warn  score=78  issues=4
  [Day 内容审查] 耗时 44.1s  网线请求 1 次  verdict=fail  score=30  issues=4
  [PASS] 三个目标 × {网线只发 1 次请求 / 耗时 < 120s} / 结论都已落库 / Day 的人工 reviewed_at 未被改动
  汇总：最坏 2×120s = 240s < 300s ✓

$ python tests/test_generation_review.py      → 全部通过（新增 max_retries=0 / read=120s / 16384 / 300_000 / 三文件同值断言）
$ python tests/verify_generation_review_api.py → 全部通过
$ 既有 15 个脚本 + verify_generated_day_api  → 与基线一致
$ cd frontend && tsc --noEmit → TSC OK；next build → ✓ 14/14
```

**遗留/风险（本次新增）：**

- ★ **审查质量实测可用但不可尽信**：GLM-5.3-Flash 的审查意见具体且抓得住真问题
  （实测抓到「Day 3 超每日预算 33%」「正文漏讲 1.5 倍扩容却被小测考查」「小测与当日主题脱节」等），
  但它同样会**误报/漏报**，且不执行代码——结论仍然只是建议。
- `16384` 的理论单次上界（≈178s，按 92 token/s 推算）**大于** `read=120s`：即若某次真的把
  16384 token 用满，会读超时 → 502（可重试，**且不再有隐藏重试放大**）。这是刻意取舍——
  在 120s 就失败，而不是让用户干等 3 分钟。实测最大仅用到 5.5k token（34%），该场景极不可能。
- **`max_retries=0` 只作用于审查客户端**：主模型链路仍是 SDK 默认 2 次（既有行为未变，有断言）。
  如果哪天想让生成链路也关掉隐藏重试，需要单独评估 ADR D23 的三个生成时钟。
- 实测数据锚点（换厂商/换模型时应重新标定）：GLM-5.3-Flash ≈ 92 token/s，reasoning 占输出约 88%。

**遗留/风险：**

- ⚠️ **部署必做：`python -m scripts.sync_schema`。** `create_all()` 不给已存在的表补列，漏跑会在首次读取详情时报 `table custom_course has no column named outline_ai_review`。`sync_schema` 补出的列**实际可空**（`default=dict` 是 callable，脚本不生成 SQL default），老行为 `NULL`——所有读取点已写 `or {}` / `or ""`。
- `test_quiz_progression.py` 的 3 项失败（`无下一日 next_day` / `当前天回退到最后有题的天` / `取题带 all_done`）是**数据前置**问题，与本次改动无关：该测试断言「Day 5 无题目」，而真实库中 `huxiaodong` 已有 **CHG-023/024 生成的 Day 5 已生效内容**（`ai_learning_chunk` 3 条 question + `ai_learning_generated_day` 1 行 `active`）。用探针把副本里的 Day≥5 行删掉后，同一份代码该测试 **全部通过**（含这 3 项）。
- **未配置审查模型是「正常关闭态」而非故障**：三处按钮都不渲染，直接用 curl 打接口会得到 503。若用户报告「看不到 AI 审查」，先查 `backend/.env` 的 `REVIEW_LLM_*` 三项是否齐全（后端未配置时 `GET` 详情已返回 `ai_review_available=false`）。
- 审查是**同步阻塞**调用（最坏 ~120s）。前端与 BFF 都设了 150s 超时；若真实厂商更慢，症状是前端超时而后端仍在跑并最终落库——刷新后能看到结论。改这四个值必须同步改（已有跨端同值断言）。
- **审查模型自身的误报/漏报不可避免**（异源只能降低、不能消灭），且它**不执行代码**、看不到 materials 课的原始资料，因此审不了「讲义是否忠于资料」。UI 已明写这一点，prompt 也禁止模型声称能验证代码可运行。
- **讲义仍不能重生成**（本期无 `regenerate-lesson`），所以讲义审查 `fail` 的文案是「仅供参考，请人工核对后再作答」，而不是「建议重生成」——二期再做时必须处理「已考过小测」的取舍。
- `REVIEW_LLM_*` 目前**只写进 `backend/.env.example`**，真实 `backend/.env` 保持为空（功能默认关闭）。启用时只需填三项，无需改代码。

### CHG-025 — 登录令牌有效期 7 天 → 24 小时

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-15 |
| **范围** | `backend/.env`（`AUTH_TOKEN_TTL_HOURS`）+ `frontend/app/lib/session.ts`（`SESSION_MAX_AGE`）两处常量，校验逻辑零改动 |
| **动机** | 用户起初报告「令牌永不过期」，经全链路排查为误判：签发带 `exp`（`security.py:140`）、双端均校验（`verify_token` / `verifySessionToken`）、Cookie 带 `maxAge`、且无任何续期路径，登录满 7 天必然失效。但复查确认 7 天对「内网 http 明文传输 + JWT 无吊销机制」的现状偏长——令牌一旦被窃，可用窗口长达一周；个人自用场景下缩短到 24 小时是安全与便利的合理折中 |
| **改动** | ① `AUTH_TOKEN_TTL_HOURS=168 → 24`；② `SESSION_MAX_AGE = 60*60*24*7 → 60*60*24`，注释同步说明两处必须同值（否则出现「Cookie 未过期但令牌已失效」的错位） |

**关键设计/取舍：** 不引入令牌刷新/滑动续期机制（保持 CHG-010 最小实现），每天登录一次可接受；已登录的旧 7 天令牌自然过渡到各自 `exp`，无需强制下线。

**验证证据：**
```text
$ cd backend && python -c "（签发并解码 JWT）
TTL(hours) = 24
exp - iat = 86400 seconds
expired rejected = True        # 过期令牌仍被拒绝，校验逻辑未受影响
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
TSC OK
```

**遗留/风险：** ① 重启前后端后新 TTL 才生效（进程启动时读 `.env`）；② `SESSION_MAX_AGE` 与后端 TTL 仍是两处硬编码，将来调整时必须同步改（已在注释标注）；③ CHG-010 遗留的「无令牌吊销」问题不变，缩短 TTL 只是缩小暴露窗口。

### CHG-024 — 修复「生成 Day N+1」失败：走上游 JSON Output + 显式 `max_tokens` + 修正「剥围栏误吃代码块」

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-15 |
| **范围** | 后端 3 个服务文件（`llm_service` / `custom_course_llm` / `llm_plan_helper`）+ 2 个新单测；`AGENTS.md` 规则 16 补一句耦合说明 |
| **动机** | 用户在前端点「生成 Day 5」失败，前端提示 `JSON 解析失败: Expecting ',' delimiter: line 9 column 62 (char 245)`，该天被置 `failed`。日志显示同一次请求的两次尝试**各因不同缺陷失败**，实测探测后又暴露出第三个此前被掩盖的缺陷——三者叠加，使「能否生成成功」沦为概率事件 |
| **改动** | 见下 |

**三个根因（均已在本地复现 / 实测确认）**

| # | 症状 | 根因 |
|---|---|---|
| ① | `Expecting ',' delimiter: line 9 column 62 (char 245)` | 模型在 JSON **字符串内部**写了未转义的英文双引号（把「语义坐标系」加引号强调），字符串提前闭合。`parse_llm_json` 是裸 `json.loads`，对此无能为力 |
| ② | `Unterminated string starting at: line 31 column 27 (char 4299)` | 输出被**中途截断**。`llm_service.chat_completion` 从不传 `max_tokens`，全凭上游默认值；而一天课程（review + 3 个知识点含 Java 代码 + 练习 + 策略 + 3 题解析）远超该默认值。DeepSeek 官方 JSON Output 文档亦把「合理设置 `max_tokens`」列为使用前提 |
| ③ | `Expecting value: line 1 column 1 (char 0)`，且日志「原始内容」**以 `java` 开头** | **剥 Markdown 围栏的正则误吃 JSON 字符串内部的代码块**。旧代码 `re.search(r"```(?:json)?\s*\n?([\s\S]*?)\n?```")` 非贪婪匹配后**无条件替换**整段文本；`content_markdown` 里必然含 ```java 示例，一旦被当成外层包裹，整份 JSON 就被替换成那段 Java 代码。①修好、输出变长、真的走到代码块后，这个既有缺陷才第一次暴露 |

**改动**

| 文件 | 改动 |
|---|---|
| `backend/app/services/llm_service.py` | `chat_completion` 新增**可选**参数 `max_tokens` / `json_mode`，默认 `openai.NOT_GIVEN`；`json_mode=True` → `response_format={"type":"json_object"}` |
| `backend/app/services/custom_course_llm.py` | 新增常量 `JSON_MAX_TOKENS = 16384`；`complete_json` 改为 `max_tokens=JSON_MAX_TOKENS, json_mode=True`；模块 docstring 补「为什么走上游 JSON Output」 |
| `backend/app/services/llm_plan_helper.py` | `parse_llm_json` 改为**先按原文解析**，失败后才剥「包裹整份 JSON」的围栏，且改用贪婪匹配（回溯到**最后一个**围栏） |
| `backend/tests/test_llm_json_mode.py`（新增） | 请求体契约单测：用 `httpx.MockTransport` 接管 HTTP 层，断言**真实报文**里 `complete_json` 带 `response_format`/`max_tokens`，而普通 `chat_completion` **不带** |
| `backend/tests/test_llm_json_parse.py`（新增） | 解析契约单测：含 ```java 的 JSON（裸/被围栏包裹/围栏前后带说明文字）必须解析成功；**真非法 JSON 必须继续报错** |
| `AGENTS.md` | 规则 16 补一句：`JSON_MAX_TOKENS` 与三个超时时钟同属一套约束，调整时一并复核 |

**关键设计/取舍**

- **走上游 JSON Output，而不是在解析层自研 JSON 修复**：① 项目 ADR 明确零第三方依赖（D15）、不引重型框架（D1），`json-repair` 一类库与此相悖；② 自研「未转义引号 / 截断补全」是启发式，误修风险落在**唯一的产物**上；③ JSON Output 是上游对转义正确性的**保证**（官方支持 `deepseek-flash`，且本 prompt 已含 "json" 字样与格式示例，满足其使用前提）。故源头治理优先，解析层只修**确定是 bug** 的围栏匹配。
- **`parse_llm_json` 必须先裸解析再剥围栏**：这是「谁优先」的问题。先剥围栏 = 用正则去猜哪个 ``` 是外层包裹，猜错的代价是整份内容被替换；先裸解析则对「模型直接输出裸 JSON」这一最常见形态零风险，剥围栏退化为纯兜底。
- **剥围栏由非贪婪改贪婪**：贪婪会回溯到**最后一个**围栏，取到的才是真正包裹整份文档的那一对；非贪婪会与 JSON 串内的 ```java 片段提前配对、截出半截 JSON。改用贪婪后仍保留旧代码「容忍围栏前后有说明文字」的能力（不能用 `re.match` 锚定行首，否则「好的，以下是…」这类前缀会导致解析失败）。
- **`max_tokens` 取 16384（而不是 384K 上限）**：该值同时是**单次生成耗时的上界**。实测单次生成用 11223 token / 55 秒（见验证证据），16384 给出约 46% 余量，并把单次上界压在约 80 秒 < `REQUEST_TIMEOUT.read` 的 120 秒之内，因此**本次无需改动三个超时时钟**。
- **只覆盖 `complete_json` 这条链路**：小测判分（`ai_learning_service.py:518`）与学习计划（`llm_plan_helper.py:88`）同样是「要 JSON + 裸解析」，本次刻意不动（见「遗留」）。`chat_completion` 的新参数默认 `NOT_GIVEN`，故对其余 10+ 个调用点零影响。

**验证证据**

复现根因①（用日志原文重建的最小 JSON）：

```text
ASCII-双引号 -> line 9 col 62 char 245 | Expecting ',' delimiter     ← 与报错位置完全一致
中文弯引号   -> 解析成功
```

单测（新增 2 个，全部通过）：

```text
$ cd backend && python tests/test_llm_json_mode.py
1) complete_json 必须带上游 JSON Output 与显式 max_tokens
  [PASS] response_format=json_object / max_tokens=JSON_MAX_TOKENS / temperature 仍然透传 / 仍为非流式
2) 普通 chat_completion 不得被 JSON 模式/输出上限污染
  [PASS] 请求体不含 response_format / 请求体不含 max_tokens
3) 显式传参时可单独启用（回退路径可用）  [PASS] ×2
全部通过

$ python tests/test_llm_json_parse.py
  [PASS] 纯 JSON / JSON 内含 ```java（无外层围栏）/ 被 ```json 包裹 + 内含代码块
  [PASS] 被 ``` 包裹 + 内含代码块 / 围栏前后带说明文字 + 内含代码块
  [PASS] 真非法的 JSON 必须继续报错（不能被容错成成功）+ raw 保留原始文本
全部通过
```

★ **真实端到端探测**（1 次真实 LLM 调用，只读渲染真实 Day 5 prompt，**不写数据库**）：

```text
耗时: 55.2s | finish_reason=stop | 输出字符=10760
usage: completion_tokens=11223（其中 reasoning_tokens=5813）, prompt_tokens=1113
content 前 40 字: '{\n  "day": 5,\n  "topic": "RAG 基础：从检索到回答的'
JSON 解析: 成功
硬校验: 通过；knowledge=3 quiz=3 review=2
代码块: 已完整保留（含 ```java 的知识点均解析正常）
```

> 对比：修复前同一条链路两次尝试分别报根因①与根因②；只修①②后第三次探测报根因③（`finish_reason=stop`、输出 10627 字、日志「原始内容」以 `java` 开头），据此定位并修掉围栏匹配缺陷后全链路通过。

回归（13 个既有测试脚本，全部 OK）：

```text
test_quiz_progression / test_lesson_service / test_ai_learning_parser / test_retriever
test_generated_day_flow / test_generated_day_validate / test_generated_day_isolation
test_custom_course_progression / test_custom_course_isolation / test_custom_course_personalization
test_custom_course_validate + 本次新增 2 个 → 全部 OK
```

**遗留/风险：**

- `tests/test_user_isolation.py` 的 L11（`重复公共卡被唯一约束拒绝`）**既有失败**，与本次改动无关：
  本地 dev 库缺 `ai_learning_chunk` 的两条部分唯一索引（`rebuild_chunk_table --dry-run` 显示
  `当前索引` 只有 3 条普通索引）。已用 `git stash` 回退本次改动复现同一失败。
  修复需 `python -m scripts.rebuild_chunk_table`（敏感操作，按 AGENTS.md 需先备份），**未在本次处理**。
- JSON Output 官方已知「偶发返回空内容」→ 由既有 `complete_json` 重试 + `failed` 状态兜底，无需新增代码。
- **小测判分与学习计划两条 JSON 路径未纳入本次修复**，它们仍可能因未转义引号失败（症状是判分失败提示 / 计划生成失败，非本次报障点）。
- 若未来某天的内容量超过 16384 token，症状会是 `finish_reason=length` + 解析失败（`Unterminated string`）；
  届时**必须**按 ADR D23 同时调整三个时钟，不能只抬 `JSON_MAX_TOKENS`。

### CHG-023 — 「大模型学习」新增按需生成下一日课程：满分通过 Day N 后可生成 Day N+1（私有 + 待审 + 人工确认生效）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-14 |
| **范围** | 后端：新增 1 张表 + 4 个模块 + 5 个接口；改造 repository / service / schema / API。前端：新增 2 个组件；改造小测面板、学习面板、看板、类型与服务层 |
| **动机** | 平台笔记只覆盖 Day 1-4（`docs/ai-learning/`）。满分通过 Day 4 后 `get_current_quiz_day` 落到兜底分支返回 `all_done=True`，页面提示「下一日内容尚未生成」，学习无法继续。原系统**没有任何内容生成路径**，且 `docs/ai-learning/` 是只读数据源（AGENTS.md 第 5 条、第 12 条），因此必须新增一条「落数据库、不回写笔记」的生成链路 |
| **改动** | 见下 |

**新增文件**

| 文件 | 作用 |
|---|---|
| `backend/app/models/ai_learning_generated_day.py` | 生成记录表 `ai_learning_generated_day`（`(user_id, day)` 唯一）+ 状态常量 + `gen:` anchor 构造 |
| `backend/app/services/ai_learning_generation_constants.py` | 内容结构约束常量（知识点 3 个 / 小测 3 题 / 正文长度下限 / 生成超时） |
| `backend/app/services/ai_learning_generation_validate.py` | `normalize_generated_day` 强校验（7 类硬失败） |
| `backend/app/prompts/ai_learning_day_prompt.py` | 「生成第 N 天课程」结构化输出 prompt |
| `backend/tests/test_generated_day_isolation.py` | ★ 跨用户隔离回归（28 项） |
| `backend/tests/test_generated_day_flow.py` | 状态机 / 并发保护 / 审核前置条件回归（40 项） |
| `backend/tests/test_generated_day_validate.py` | 生成内容校验单测（34 项） |
| `backend/tests/verify_generated_day_api.py` | HTTP 端到端验证（43 项，**不调 LLM**：预置待审数据走真实路由） |
| `frontend/components/ai-learning/DayGenerationPanel.tsx` | 生成状态卡 + 轮询 + 生成/审阅/确认/弃用 |
| `frontend/components/ai-learning/GeneratedDayReview.tsx` | 待审内容全文审阅（**答案解析默认折叠**） |

> 📌 **本文档已按代码审核意见修订**（同日内，未提交前的原地修订）。修订了 4 个状态机边角，
> 均属原实现的实际缺陷，不是风格问题：① 待审态点「重新生成」是空操作；
> ② `GET /lesson`、`GET /quiz` 会静默触发付费生成；③ 超时窗口互相打架可能双开生成；
> ④ `approve` 不校验状态，生成失败后可能把上一版旧稿再物化。
> 下文描述的是**修订后**的行为。

**数据模型**

- 新增表 `ai_learning_generated_day`：`(user_id, day)` 唯一，字段含 `status` / `topic` / `stage` / `difficulty` / `content_json` / `quiz` / `raw_llm_output` / `error_message` / `generating_started_at` / `reviewed_at`。
- 由启动时 `create_all()` 自动建表，**不涉及既有表加列**，因此**不需要** `scripts/sync_schema`，也**不触碰** `ai_learning_chunk` 的两条部分唯一索引。

**API 契约变更**

| 方法 路径 | 说明 |
|---|---|
| `GET /api/ai-learning/day-content/status?day=N` | 只读查生成状态（**不触发生成**），前端轮询用 |
| `GET /api/ai-learning/day-content/{day}` | 查看本人待审/已生效内容全文（含答案与解析），他人一律 404 |
| `POST /api/ai-learning/day-content/{day}/generate` | **唯一**会调用 LLM 的接口。首生成与重新生成共用；对 `pending_review` / `failed` / `rejected` 一律**真正重新生成** |
| `POST /api/ai-learning/day-content/{day}/approve` | 确认生效 → 物化为私有 chunk。**仅接受 `pending_review`**（其它状态 409） |
| `POST /api/ai-learning/day-content/{day}/reject` | 弃用 → 撤下已物化 chunk，此后不自动重生 |

- 上述 5 个路由的 `day` 均为 `Path(ge=1, le=25)`，与 `/day-content/status` 的校验对称。
- `LessonResponse` / `QuizResponse` 新增 `generation_status` 字段。
- ⚠️ **行为变更**：`GET /lesson` 在「该天内容尚未就绪」时由 **404 改为 200 + `generation_status` 非 active**；404 现在只保留给「Day 未解锁」。这样前端才能区分「还没生成」与「Day 不存在」。
- `generate_day_content` 对**未解锁的天**（`day > current_day`）抛 `DayLockedError` → API 转 **404**，不会静默返回 `missing`。

**★ 本次一并修复的既有越权缺陷**

`list_question_days` / `get_quiz_questions` / `list_lesson_chunks` / `list_lesson_days` 原先是**全表查询、没有任何 owner 过滤**，而 `ai_learning_service.create_user_material` 的默认参数是 `day=1, section_type="knowledge"` —— 这意味着**任何用户新增一条私有资料，都会出现在所有用户的 Day 1 课程里**。本次统一按项目既定判据过滤：

```
AiLearningChunk.owner_user_id.in_([PUBLIC_OWNER, user_id])   # AGENTS.md 第 11 条
```

同时给 `get_chunk` 补上属主条件（他人 chunk 返回 `None` → 404），给 `get_day_route` 固定限定 `PUBLIC_OWNER`，给 `list_due_reviews` 补可见性纵深防御。

**语义变更（需注意）**

- `all_done`、`LessonResponse.prev_day/next_day`、`get_current_quiz_day` 的 `question_days` 含义从「**公共课程天数**」变为「**公共 ∪ 本人私有天数**」。这是私有生成路线的必然结果：用户生成的 Day N+1 会进入自己的可学天数序列。

**关键设计/取舍**

1. **待审内容用独立表，不写 `ai_learning_chunk`**。若把待审内容也写进 chunk 表，就必须在每个查询点都记得加「状态 = 已生效」的过滤——漏一处即泄漏（fail-open）。独立表让「未审不可学」成为**结构性保证**（fail-safe）：待审内容根本不在 chunk 表里，取课/取题/门控天然读不到它。
2. **生成物永远私有，晋升只能走 CLI**。API 侧只写 `owner_user_id = <当前用户>`，因此「平台课程是只读共享资产」这条约束没有被破坏；想要把内容共享给所有人，必须走二期的 `scripts/promote_day_content.py`。
3. **生成失败不抛异常**。LLM 调用或内容校验失败会被记为 `failed` 状态并**原样返回**，而不是抛 502。否则一次 LLM 抖动就会让页面整体 500。
4. **★ 只有 `POST /generate` 会调用 LLM，GET 一律只读**（审核意见 #2 修订）。
   初版让 `GET /lesson`、`GET /quiz` 也调 `ensure_day_content` 做「惰性生成」，问题有三：
   ① 满分通过 Day 4 后 Day 5 会出现在 Day 下拉里，用户**只是切过去看一眼**就会静默发起一次最长数十秒的付费生成；
   ② 前端 `getLesson` / `getQuiz` 没有对应的长超时，页面会长时间停在「加载中」，生成面板要等请求结束才出现；请求被中断时后端仍在跑；
   ③ 与「点生成按钮」这条主路径不一致，超时策略也不同。
   现在取课/取题只调只读的 `get_generation_status`，生成**只**走 POST。惰性触发被彻底移除，而不是挂在 GET 上。
5. **★ 待审态点「重新生成」会真正重新生成**（审核意见 #1）。
   初版的显式入口只是「删 chunk → 交给 `ensure_day_content`」，而后者见到 `pending_review` 会直接返回原状态——按钮因此是空操作。现在对 `pending_review` / `failed` / `rejected` 的既有记录一律 `restart_generated` 后真正再调 LLM；只有「`generating` 且未超时」才直接返回（真并发保护）。
6. **★ 超时窗口必须满足「接管阈值 > 一次生成的最长耗时」**（审核意见 #3）。
   `GENERATING_TIMEOUT_SECONDS` 从 120 提到 **300**：单次生成最长 ≈ LLM read 超时 120s × (1 + `complete_json` 重试 1) ≈ 240s，取 300 留余量。原来的 120 小于 240，会让「还在正常跑」的生成被另一次请求当成崩溃残留接管，同一天双开、两次写入互相覆盖。前端轮询上限（`DayGenerationPanel`）与 POST 超时（`aiLearningService`）都对齐到 300s。
7. **★ `approve` 只接受 `pending_review`，且失败/重启会清空旧稿**（审核意见 #4）。
   初版只校验 `content_json` / `quiz` 非空，而 `restart_generated` / `set_generated_failed` 都不清旧 JSON —— 「已生效 → 重新生成失败」之后，上一版旧稿仍在库里，`approve` 会把**旧版本**再物化一遍。现在状态不是 `pending_review` 一律 409，且重启/失败都会清空 `content_json` / `quiz` / `raw_llm_output`。注意 `approve` 因此**不再是无条件幂等**：重复调用返回 409（但 chunk 物化本身仍是整体替换，不会产生重复卡片）。
8. **★ 物化后补间隔复习行**（审核意见次要项）。
   复习行原本只在「注册播种（Day 1）」与 ingest 时创建，而 `_reschedule_after_quiz` 遇到没有 review 行的 chunk 会直接跳过——生成的 Day 5+ 知识卡因此**永远不进复习调度**。现在 `approve` 会为该天新增的 knowledge / review 卡建复习行（幂等，到期日 = 明天，与 `ensure_user_seeded` 口径一致）；exercise / strategy / question 不进复习。
9. **不走「LLM 生成 Markdown → 现有解析器」那条路**。`ai_learning_parser` 对格式不符是**静默跳过、不报错**（笔记本就是它的输入契约），LLM 产出极易变成空 chunk 且无任何失败信号。改为 JSON + 硬校验，失败可重试、可标记。
10. **生成的题目不进题库答案**。`answer` / `explanation` 只留在 `ai_learning_generated_day` 供人工审阅，物化时只写题干与选项——与平台课程「题库原文不含答案」的行为保持一致，判分链路完全不变。
11. **审阅界面的答案解析默认折叠**。审阅人就是考生本人；若一展开就看到答案，「3 题全对才进入下一 Day」的门控对生成日几乎失效。建议流程是「先核质量 → 确认生效 → 再学 → 再测」。
12. **生成有前置守卫**：只有「正好是当前待学日」且用户已至少通过 Day 1 才生成，回看旧 Day 与超前访问都不会烧钱；先 INSERT `generating` 占位并提交**再**调 LLM，并发请求撞 `(user_id, day)` 唯一约束后按状态分流。

**验证证据：**

```text
# 1) 新增三套测试
$ cd backend
$ python tests/test_generated_day_validate.py
[OK] 生成内容校验测试全部通过          （34 项）

$ python tests/test_generated_day_flow.py
[OK] 按需生成状态机测试全部通过        （40 项）

$ python tests/test_generated_day_isolation.py
[OK] 按需生成隔离测试全部通过          （28 项）

# HTTP 端到端（真实路由 + 鉴权 + Pydantic 序列化；预置待审数据,不调用 LLM）
$ python tests/verify_generated_day_api.py
[OK] 按需生成 HTTP 端到端验证全部通过
--- 5. approve 后内容可学、可出题 ---
  [PASS] 取课内容确实是 A 生成的
  [PASS] 取课的 prev_day 已把该天纳入内容序列
--- 6. ★ 生效后 B 看到的是自己的内容,不是 A 的 ---
  [PASS] ★ B 的取课不含 A 的任何内容
  [PASS] ★ B 的题面不含 A 的任何题目
--- 7. 已生效后再次 approve 被拒（409）且不产生重复卡片 ---
  [PASS] 重复 approve 返回 409
  [PASS] 重复 approve 后取课条数不变（未翻倍）
--- 8. ★ GET 取课/取题不触发任何生成 ---
  [PASS] C 取课为空且状态为 missing（GET 未生成）
  [PASS] C 取题为空且状态为 missing（GET 未生成）
  [PASS] ★ 多次 GET 后仍未产生生成记录
--- 10. 未登录访问被拒 ---
  [PASS] 无令牌返回 401

# 状态机测试中针对本次修订的关键断言（节选真实输出）
--- 2. ★ 取课/取题不触发任何生成 ---
  [PASS] 取课/取题未调用 LLM
  [PASS] 未产生生成记录
--- 4. generating 超时被接管重试 ---
  [PASS] 接管阈值 > 2×LLM read 超时（120s）
--- 5. ★ 待审态点重新生成 → 真正再调 LLM ---
  [PASS] ★ 确实再次调用了 LLM（旧实现是空操作）
--- 7. ★ 内容不合法记为 failed 并清空旧稿 ---
  [PASS] ★ 失败后旧稿已被清空
--- 8. ★ approve 仅接受 pending_review ---
  [PASS] failed 态 approve 被拒绝（409）
  [PASS] generating 态 approve 被拒绝（409）
--- 11. ★ approve 后 knowledge/review 卡进入间隔复习 ---
  [PASS] knowledge 卡已建复习行
  [PASS] review 卡已建复习行
  [PASS] exercise / strategy / question 不进复习

# 隔离测试的核心断言（节选真实输出）
--- 3. 待审内容对取课/取题/门控完全不可见 ---
  [PASS] A 取课读不到待审内容
  [PASS] A 取题读不到待审题目
  [PASS] A 的「有内容的天」不含该天
  [PASS] A 的「有题目的天」不含该天
--- 5. ★ A 生成的 Day 对 B 完全不可见 ---
  [PASS] B 取课读不到 A 生成的内容
  [PASS] B 取题读不到 A 生成的题目
  [PASS] B 的「有内容的天」不含该天
  [PASS] B 的「有题目的天」不含该天
  [PASS] B 用 A 的 chunk_id 直取一律取不到
--- 1. 用户私有资料不得出现在他人的 Day 课程里（既有缺陷回归）---
  [PASS] B 的 Day 1 课程不含 A 的私有资料
--- 9. 生成物与用户自建资料的 anchor 前缀可区分 ---
  [PASS] B 的生成物 anchor 均以 gen: 开头
  [PASS] 用户自建资料仍为 user: 前缀（不会被晋升 CLI 误伤）

# 2) 既有测试无回归（除下述既有环境问题）
$ for t in test_ai_learning_parser test_retriever test_quiz_progression \
           test_lesson_service test_security test_user_isolation; do python tests/$t.py; done
test_ai_learning_parser                exit=0  12/12 通过
test_retriever                         exit=0  13/13 通过
test_quiz_progression                  exit=0  [OK] 全部通过
test_lesson_service                    exit=0  [OK] 全部通过
test_security                          exit=0  [OK] 安全原语单测全部通过
test_user_isolation                    exit=1  [FAILED] 1 项未通过（见「遗留/风险」第 3 条）

# 3) 前端
$ cd frontend
$ node ./node_modules/typescript/bin/tsc --noEmit      # 退出码 0
$ node ./node_modules/next/dist/bin/next build         # ✓ Generating static pages (14/14)，构建成功
```

**遗留/风险：**

1. **生成的题目答案不参与判分**。`quiz.answer` / `explanation` 只用于人工审阅；用户作答后仍由 LLM 对照该 Day 知识点判分（判分链路未改动）。若 LLM 判分与生成时的答案不一致，用户会看到判定与「官方答案」不符——这是「不引入结构化解题」的既有设计取舍。审阅界面的答案解析已默认折叠，降低「先看答案再做题」对门控的削弱。
2. **每个用户各自生成一份 Day N+1**，内容不会共享。若长期无人晋升为公共课，内容会发散、检索质量参差。二期的 CLI 晋升脚本还需处理「某人把 Day 5 晋升为公共后，另一个已有私有 Day 5 的用户会同时看到两份」的重复问题。
3. ⚠️ **既有环境问题（与本次改动无关）**：真实库 `backend/exam_agent.db` **缺少 `ai_learning_chunk` 的两条部分唯一索引**（`uq_chunk_public_day_anchor`、`uq_chunk_owner_day_anchor`），导致 `test_user_isolation.py` 的 L11「重复公共卡被唯一约束拒绝」失败。该测试直接执行裸 SQL、不经过本次改动的代码，失败原因为建库时未执行 `scripts/rebuild_chunk_table.py`。**修复需人工决策**（该脚本会重建表并要求先备份），本次未擅自执行。
4. **LLM 内容质量无法保证**。校验层只保证结构与格式（题数、选项、答案域、正文不泄漏答案等），不保证技术正确性——这正是保留「人工确认才生效」环节的原因；审阅界面已显著提示。
5. **单次生成耗时可达数十秒**（最多 2 次 LLM 调用 × 120 秒 read 超时 ≈ 240 秒）。项目无后台任务设施，因此采用「同步阻塞 + DB 状态机 + 前端轮询」；`generating` 接管阈值、前端轮询上限、前端 POST 超时三者已统一为 **300 秒**（> 240 秒）。项目仍无 token/费用核算，建议后续为生成加一次性并发限制。
6. **生成期间占用请求与 SQLite 会话**（数十字秒），期间其它接口可能排队。自定义课程（CHG-015）已是同一模式，不是本次新增的债，但「25 天逐日生成」会放大它。多用户并发或「边生成边提问」时需要重新评估。
7. ⚠️ **同类超时缺陷仍存在于自定义课程**：`custom_course_constants.GENERATING_TIMEOUT_SECONDS` 仍是 **120**，同样小于其单次生成的最长耗时（共用同一个 `complete_json`，最长 ≈ 240 秒），理论上存在同样的「正常生成被接管、双开写入」风险。**本次未改动它**（超出本变更范围），建议单独修复——修法与本次第 6 条相同。
8. **接管判定仍基于墙上时钟**，没有 occupier / lease 心跳。在「接管阈值 > 最长生成耗时」的前提下，同一天被重复生成已不可能由单次请求耗时引发；但若进程在生成中被杀且另有请求在 300 秒后到达，仍会接管并为同一天重复调用一次 LLM。真正的 lease 机制留待后续按需加强。

---

### CHG-022 — 修复 `start.bat` 一键启动不可用：换行符被改回 LF，cmd 解析器整体错位（并加 `.gitattributes` 从机制上锁死 CRLF）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-14 |
| **范围** | `start.bat` 换行符；新增仓库根 `.gitattributes`（**纯运维脚本，无业务代码改动**） |
| **动机** | CHG-016 已预警的遗留风险成真：`start.bat` 头部注释要求「GBK + CRLF」，但工作区文件已被改回**纯 LF**，双击或 `cmd /c` 一跑即炸，满屏「'xxx' 不是内部或外部命令」 |
| **改动** | ① 字节级把 `start.bat` 由 LF 转回 **CRLF**（不重新解码，保住 GBK，内容零改动）；② 新增仓库根 `.gitattributes`，声明 `*.bat` / `*.cmd` 为 `text eol=crlf`，从机制上防止换行再被改回 LF |

**它是怎么坏的（可复现）：**

`start.bat` 在 CHG-016 交付时是正确的 CRLF（当时验证 `CR=238 LF=238`），后经编辑被保存为纯 LF。
本机 `core.autocrlf=false` 且**当时无 `.gitattributes`**，git 不做任何换行转换：

```text
$ git ls-files --eol start.bat
i/lf    w/lf    attr/                     start.bat      ← 索引与工作区双双是 LF
$ git config --get core.autocrlf
false
$ ls .gitattributes
ls: cannot access '.gitattributes': No such file or directory
```

**为何 LF 会炸：** cmd 的批处理解析器按字节定位，纯 LF 令其整体错位。
本脚本含大量 `call :label` / `goto :label` / `for /f` / `!延迟展开!` / 中文注释，正是最易崩的写法——与 CHG-016 的结论（「纯 LF 换行是主因」）逐字一致。

**关键设计/取舍：**

1. **只改换行，不动一个字符**：用字节级 `\n`→`\r\n` 转换，不做 `decode/encode`，GBK 与全部内容原样保留（`git diff --numstat` 为空即证）。
2. **用 `.gitattributes` 的 `text eol=crlf`，而非 `core.autocrlf`**：前者随仓库分发给所有人、行为一致；后者是个人本机设置，换台机器就失效，正是本次故障「只靠注释警示、无技术手段强制」的根因。
3. **只声明 `*.bat` / `*.cmd`**：不做仓库级换行统一，避免引发大范围 diff。

**验证证据：**

```text
# ① 结构校验：无 BOM、CRLF 238 行、0 裸 LF、GBK 依旧合法
$ python -c "d=open('start.bat','rb').read(); print('BOM:',d[:3]==b'\xef\xbb\xbf','| CRLF:',d.count(b'\r\n'),'| bare LF:',d.count(b'\n')-d.count(b'\r\n'))"
BOM: False | CRLF: 238 | bare LF: 0
$ python -c "open('start.bat','rb').read().decode('gbk'); print('GBK 解码: OK')"
GBK 解码: OK

# ② 内容零改动：git 只看到换行被规范化
$ git diff --numstat -- start.bat
（无输出 → 无内容差异）

# ③ 对照实测：同一脚本内容、仅换行不同（用拦截 start / wait_http 的 dry-run 副本，不启真实服务）
$ cmd /c _dryrun_lf.bat              # 纯 LF
'cal' 不是内部或外部命令，也不是可运行的程序
'xpansion' 不是内部或外部命令，也不是可运行的程序
'END)' 不是内部或外部命令，也不是可运行的程序
…（共 20+ 条同类报错，cmd 解析器整体错位；连 `setlocal EnableExtensions` 都被截成 `leExtensions`）
$ echo $?
1

$ cmd /c _dryrun.bat                 # CRLF（修复后）
==============================================================
  exam-agent 一键启动
==============================================================
[1/3] 环境自检
--------------------------------------------------------------
  [OK] Python : Python 3.11.9
  [OK] Node.js : v24.14.0
  [OK] backend\.env 存在
  [OK] frontend\.env.local 存在
  [OK] 前后端 AUTH_SECRET_KEY 一致
  [OK] 前端依赖已安装
  [OK] 后端 Python 依赖可用 (fastapi / uvicorn)
[2/3] 端口检查
--------------------------------------------------------------
  [OK] 端口 8000 (后端) 空闲
  [OK] 端口 3000 (前端) 空闲
[3/3] 启动前后端（各自的日志窗口即将弹出）
--------------------------------------------------------------
$ echo $?
0

# ④ .gitattributes 确实生效
$ git ls-files --eol start.bat
i/lf    w/crlf  attr/text eol=crlf      start.bat
（索引按 LF 规范化存储，checkout 到工作区时写回 CRLF）
```

**遗留/风险：**

- **`.gitattributes` 必须提交入库才对其他人生效**：本次未提交（沿用「未明确要求不提交、不创建提交记录」约定）。
  一旦入库，别的机器 clone 时 git 会自动把 `*.bat` 写成 CRLF，无需再手工转换。
- **`start.bat` 在 `git status` 里显示的 `M` 属换行规范化，不是内容变更**：`git diff --numstat -- start.bat` 为空可证。
- **仍无「内容层」强制校验**：`.gitattributes` 只约束经 git 的写入路径；若某个编辑器/工具**绕过 git 直接覆盖**成 LF，本地文件仍会是 LF。
  彻底防呆需在脚本首行自检换行，本次未做（避免脚本自我复杂化，且会引入新的解析风险）。

---

### CHG-021 — 按功能审查修复：平台课门控落到服务端、SSE 错误不再被吞、登出与错题筛选补齐

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-14 |
| **范围** | 平台课进度口径与锁定天 404；对话 SSE 错误处理；API 不再回传异常原文；登出入口；错题筛选；落地页；资料总结空壳对齐；清理重复粘贴的 Agent 类 |
| **动机** | 审查发现三件会直接误导用户的事：平台课「下一 Day」按钮和接口能提前看后续内容；路线表用 `study_date`、小测用满分，新用户两套口径分叉；对话流出错被 `catch` 吃掉后显示空白气泡 |
| **改动** | 见下 |

**关键设计/取舍：**

1. **门控只认小测满分**（与 `save_quiz_result` 注释、自定义课程 `derive_progress` 一致）。`study_date` 仍可展示「最近学习」，但不再决定 `max_unlocked_day`。`current_day = min(已通过最大天 + 1, 25)`。
2. **锁定天统一 404**（`DayLockedError`），已通过的天允许回看/重练。前端「下一 Day」按钮与下拉选项都卡在 `current_day`，不再只靠下拉框。
3. **学习计划不新增页面**：后端 API 保留，CHANGELOG 改为如实标注「无独立页」；资料总结对话入口改为与 API 相同的空壳文案。
4. **异常原文不再进响应体**：日志仍 `logger.exception`，接口返回固定中文。SSE `error` 字段同样泛化。

**改动清单：**

| 层 | 文件 | 改动 |
|---|---|---|
| 服务 | `backend/app/services/ai_learning_service.py` | `derive_unlock` / `assert_day_accessible`；`get_lesson`/`get_quiz`/`grade_quiz` 锁天抛错 |
| Prompt | `backend/app/prompts/ai_learning_prompt.py` | 可教学上限改用 `current_day`（避免 `max_unlocked_day=0` 被当成假） |
| API | `ai_learning.py` / `chat.py` / `plan.py` / `review.py` / `profile.py` / `custom_courses.py` | 捕获 `DayLockedError`；`detail` 不再插 `{e}` |
| Agent | `material/essay/planning/review_agent.py` | 去掉重复粘贴的旧类；资料总结 `run`/`run_stream` 返回空壳 |
| 前端 | `chatService.ts` | `{error}` 不再被「忽略解析失败」的 catch 吃掉 |
| 前端 | `LessonPanel` / `dayOptions` / `OutlineTable` | 下一页与选项卡在已通过+1 |
| 前端 | `LogoutButton.tsx`（新增） | 对话/错题/课程/看板共用登出 |
| 前端 | `http.ts` | 业务 401 跳 `/login?next=` |
| 前端 | `app/page.tsx` | 根路径改去 `/ai-learning` |
| 测试 | `test_quiz_progression.py` / `test_lesson_service.py` | 新增锁定天断言；无通过记录回到 Day 1 |

**验证证据：**

```text
$ cd backend && python tests/test_quiz_progression.py
--- 3. 无任何通过记录时：从第一天有题目的 Day 开始 ---
PASS | 无通过记录回到 Day 1: (1, False) (期望 (1, False))
--- 7. 锁定天不可取题 / 不可判分 / 进度口径认小测 ---
PASS | 新口径 max_unlocked=0: 0 (期望 0)
PASS | 新口径 current_day=1: 1 (期望 1)
PASS | 锁定天 get_lesson 抛 DayLockedError: 2 (期望 2)
PASS | 锁定天 get_quiz 抛 DayLockedError: 10 (期望 10)
PASS | 锁定天 grade_quiz 抛 DayLockedError: 10 (期望 10)
[OK] 全部通过

$ cd backend && python tests/test_lesson_service.py
--- 4. 未覆盖的后续天：锁定（不再因「无内容」而泄漏可探测性）---
PASS | Day 10 抛 DayLockedError: 10 (期望 10)
PASS | Day 25 抛 DayLockedError: 25 (期望 25)
--- 5. 与进度联动：status 口径与 /progress 一致 ---
PASS | Day 4 status 一致: 'unlocked' (期望 'unlocked')
[OK] 全部通过

$ cd backend && python tests/test_user_isolation.py
  （L1/L5/L8/L9/L10/L12 均 PASS；L11「重复公共卡被唯一约束拒绝」失败，
    属本机库部分唯一索引缺失，CHG-014 已登记，本次未改 chunk 表）

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
（无输出，exit 0）
```

**遗留/风险：**

- 学习计划仍无独立页面；聊天不会把计划写入 `study_plans`。若以后要做，应走 `/api/plan/generate` 而不是再在 Agent 里落库。
- 看板提问仍走非流式 `/ask`（`/ask/stream` 仍无消费者）。
- 对话历史仍只在浏览器内存，刷新即丢。
- Git 历史里的真实 LLM Key（`0d82fe0` / `a8c6ca0`）须在 DeepSeek 控制台确认已吊销，代码改不掉。
- `test_user_isolation` L11 在本机失败：库缺少部分唯一索引时重复公共卡插得进去。修复用 `python -m scripts.rebuild_chunk_table`（先备份），与本次无关。

---

### CHG-020 — 自定义课程新增「课程描述」+「自我身份」：创建时选填，注入大纲与每天讲义的 prompt

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-13 |
| **范围** | `custom_course` 表加 2 列；`CourseCreateRequest` 加 2 个选填字段；`OUTLINE_PROMPT` / `LESSON_PROMPT` 注入；前端创建表单加 2 个 textarea + 草稿页回显；**新增** `backend/tests/test_custom_course_personalization.py` |
| **动机** | 创建自定义课程时只能给「主题 + 难度/天数/每日分钟」，模型不知道**学习者是谁、想拿这门课做什么**，生成的大纲与讲义只能按通用情况写。让用户补两句自由文本即可显著提升贴合度 |
| **改动** | 见下「设计取舍」与「改动清单」 |

**四个已确认决策**

| 决策 | 结论 | 理由 |
|---|---|---|
| 存哪里 | **每门课单独存**（`custom_course` 新列） | `user_profiles` 是**考公专用画像**（target_exam=省考、weaknesses=行测模块…）。ADR D3 明确「领域身份不跨域共用」，把考公画像灌进「Java 基础」大纲正是 D3 要防的污染 |
| 必填性 | **都选填** | 不填 → prompt 显示「（未提供）」，行为与改动前完全一致，已有课程与老流程零影响 |
| 注入范围 | **大纲 + 每天讲义/小测** | 改动前讲义 prompt **完全拿不到课程级信息**（只有 `source_mode`），是「个性化收益」最大的一环 |
| 输入形式 | **各一个自由文本框**（≤500 字） | 需求就是「自由描述」，不上结构化枚举 |

**字段命名：`description` / `learner_identity`。**
刻意**避开 `identity`**——本仓库里「身份」专指鉴权身份（`get_current_user`，AGENTS 规则 7、规格 §10「身份只来自 get_current_user」），
用 `identity` 会让「学习者身份」与「鉴权身份」在代码里撞名。

**改动清单**

| 层 | 文件 | 改动 |
|---|---|---|
| 模型 | `backend/app/models/custom_course.py` | `CustomCourse` 加 `description` / `learner_identity`（`Text, nullable=False, default=""`） |
| 常量 | `backend/app/services/custom_course_constants.py` | 加 `DESCRIPTION_MAX_LEN` / `LEARNER_IDENTITY_MAX_LEN = 500` |
| 请求模型 | `backend/app/schemas/custom_course_schema.py` | `CourseCreateRequest` 加两个 `str \| None = Field(default=None, max_length=500)`；仍**不得出现 `user_id`** |
| 校验 | `backend/app/services/custom_course_validate.py` | 补双层长度校验（中文 422） |
| Prompt | `backend/app/prompts/custom_course_outline_prompt.py` | 【学习者需求】加 `{{description}}` `{{learner_identity}}`；新增【个人化要求】段 |
| Prompt | `backend/app/prompts/custom_course_lesson_prompt.py` | 新增独立**【本课背景】**块（`{{course_topic}}`/`{{course_description}}`/`{{learner_identity}}`）+ 禁止据此提前讲解后续 Day 的声明；硬约束 4 补一句 |
| 服务 | `backend/app/services/custom_course_service.py` | 加 `_text_or_empty`；`_generate_outline` 加 2 参并渲染；`create_course` 收敛后落库；`regenerate_outline` 回放存储值；`get_or_create_lesson` 补 3 个 prompt key；`get_detail` 序列化 2 字段 |
| 前端 | `frontend/types/customCourse.ts` | `CourseCreateRequest` 加 2 个可选字段；`CustomCourseDetail` 加 2 个必填字段 |
| 前端 | `frontend/app/courses/new/NewCourseForm.tsx` | 2 个 `<textarea maxLength={500}>` + state；空值发 `undefined` |
| 前端 | `frontend/components/custom-course/DraftOutline.tsx` | 草稿页回显（逐项守卫，兼容老课程） |
| 测试 | `backend/tests/test_custom_course_personalization.py` | **新增**，25 项断言 |

**关键设计/取舍：**

1. **★ 三个「静默失败」陷阱，本次专门加了断言防住：**

   - **`None` 写 NOT NULL 列会 `IntegrityError`。** `create_all()` 建出的列是 `TEXT NOT NULL` 且**无 server default**
     （Python 侧 `default=""` 不生成 SQL default），而 `sync_schema` 补出的列**不带 NOT NULL**——两种库形状不一致。
     因此 `create_course` 必须在写入前把 `None` 收敛成 `""`（`_text_or_empty`），否则「不填这两个字段」直接报错。
   - **`render()` 漏传 key 会静默泄漏 `{{占位符}}` 给模型。** `custom_course_llm.render` 是
     `mapping.get(key, m.group(0))`——key 不在 dict 里就原样留字面量，**不报错**。
     测试因此断言「渲染后的 prompt 里不含 `{{`」，这是唯一能抓住该问题的检查。
   - **注入课程级背景可能诱发「提前讲后面的天」。** 讲义模板原有硬约束「只讲第 N 天…不得展开」（教学节奏门控，
     §5.1 / ADR D17）。故新增的【本课背景】**独立成块**并显式声明「仅用于把握取舍与讲解方式，**严禁**据此讲解第 N 天之后的内容」。
     **代码侧门控（`day > current_day → 404`）一行未改**；测试断言渲染后 prompt 仍含「不得展开」。

2. **`render` 是单次替换**，故 `（未提供）` 的兜底必须在**构造 render dict 时**做——不能在模板里写默认值，
   也不能指望 `render` 处理 `None`（`str(None)` 会字面输出 `None`）。

3. **`list_courses` 不加字段**：列表页不需要，保持响应轻量。
   **`ASK_PROMPT` 不注入**：本课问答不在本次范围，也避免无谓扩大外发面（§5.2 红线）。
   **未复用 `user_profiles`**：见上表 ADR D3 理由。

4. 校验做**双层**（Pydantic `max_length` + validator 中文 422），与既有 `topic` 的做法一致——
   否则用户只会拿到 FastAPI 默认的英文校验错误。

**验证证据：**

```bash
# ① 补列（无迁移工具，create_all 不会给已存在的表补列）
$ cd backend && python -m scripts.sync_schema --dry-run
数据库：sqlite:///./exam_agent.db
发现缺失列：
  - custom_course: description, learner_identity
[DRY-RUN] 未修改数据库。

$ cd backend && python -m scripts.sync_schema
  + ALTER TABLE "custom_course" ADD COLUMN "description" TEXT DEFAULT ''
  + ALTER TABLE "custom_course" ADD COLUMN "learner_identity" TEXT DEFAULT ''
[OK] 已补齐 2 个列。

$ cd backend && python -m scripts.sync_schema --dry-run
[OK] schema 已与 ORM 定义一致，无需变更。

# ② 既有行被回填为 ''（而非 NULL）——正是上面 DEFAULT '' 的作用
$ cd backend && python -c "
import sqlite3; c=sqlite3.connect('exam_agent.db')
print('既有行 NULL 数:', c.execute('select count(*) from custom_course where description is null or learner_identity is null').fetchone()[0])
print(list(c.execute('select id,title,description,learner_identity from custom_course limit 1')))"
既有行 NULL 数: 0
[(1, '机器学习入门：7天基础课', '', '')]

# ③ 新增测试：25/25 通过
$ cd backend && python tests/test_custom_course_personalization.py
PASS | 1.1 大纲 prompt 含课程描述
PASS | 1.3 详情回显课程描述: '能独立写 CRUD，不做算法题' (期望 '能独立写 CRUD，不做算法题')
PASS | 2.1 不填不报错（None 已收敛，未触发 IntegrityError）      ← 陷阱 1
PASS | 2.2 未提供时 prompt 标注（未提供）
PASS | 2.5 纯空白被收敛为空串: ''
PASS | 3.1 大纲 prompt 无残留 {{占位符}} — render 漏传 key 会静默泄漏给模型   ← 陷阱 2
PASS | 4.1 重生成 prompt 仍含课程描述
PASS | 5.2 讲义 prompt 含课程描述
PASS | 5.4 讲义 prompt 无残留 {{占位符}}
PASS | 5.5 讲义 prompt 仍保留「不得展开」门控 — 教学节奏门控不得被本次改动削弱   ← 陷阱 3
PASS | 7.1 Pydantic 拒绝超长课程描述
PASS | 7.2 validator 拒绝超长课程描述（422）: 422 (期望 422)
PASS | 7.3 恰好等于上限放行
[OK] 全部通过

# ④ 既有四项回归全绿（多用户隔离、门控推进、校验、切块）
$ cd backend && python tests/test_custom_course_progression.py   # [OK] 全部通过
$ cd backend && python tests/test_custom_course_isolation.py     # [OK] 全部通过
$ cd backend && python tests/test_custom_course_validate.py      # [OK] 全部通过
$ cd backend && python tests/test_custom_course_chunker.py       # [OK] 全部通过

# ⑤ 前端类型与构建
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
[TSC OK]
$ cd frontend && node ./node_modules/next/dist/bin/next build
✓ Generating static pages using 11 workers (14/14)
  （/courses、/courses/new、/courses/[id] 等 17 条路由全部构建通过）
```

**遗留/风险：**

- **老课程**的两个新列为 `''`，prompt 显示「（未提供）」——符合预期，无需回填。
- **`sync_schema` 补出的列不带 `NOT NULL`**：若将来用裸 SQL 写入 `NULL`，读取侧已用 `course.description or ""` 兜底，
  但**不要**假设该列一定有 NOT NULL 约束。
- `description` / `learner_identity` 会**原文进入 LLM 请求**（各 ≤500 字，无截断）。这是 §5.2 外发面的一部分，
  故刻意**不**注入 `ASK_PROMPT`、也不在 `list_courses` 返回。
- 前端回显只在**草稿页**（`DraftOutline`）。开课后 `CourseBoard` 只显示主题，看不到这两项——
  如需在开课后也能查看，后续可在 `CourseBoard` 左侧栏补一行（当前刻意不做，避免拥挤）。

---

### CHG-019 — 修复 `/api/proxy/custom-courses` 的 401：后端实际加载 `backend/.env`，而非根目录 `.env`

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-13 |
| **范围** | `backend/.env`（**仅环境配置，无代码改动**） |
| **动机** | 前端调 `/api/proxy/custom-courses` 返回 `401 Authentication Fails, Your api key: ****25fa is invalid`——上游 LLM 明确判定密钥无效 |
| **改动** | 把新密钥写入 `backend/.env` 的 `LLM_API_KEY`（新旧密钥尾号分别 `****25fa` → `****c7e95f`） |

**根因：写错了文件。** 仓库里存在**两个** `.env`：

| 文件 | 谁在读 | 用途 |
|---|---|---|
| `backend/.env` | **FastAPI 后端**（`app/core/config.py` 的 `load_dotenv()`） | LLM 密钥 / 鉴权密钥 / 数据库 |
| 根 `.env` | 旧 Streamlit 单体（`utils/config.py`，迁移参考，非主流程） | 同上，**后端不读** |

`load_dotenv()` 走 `find_dotenv()`，从**调用方文件所在目录**逐级向上找，命中第一个 `.env` 即停。
`config.py` 位于 `backend/app/core/`，向上依次是 `backend/app`、`backend/`——**在 `backend/.env` 就命中了**，永远走不到仓库根。
故把密钥填进根 `.env` 对后端**完全无效**，后端一直在用 `backend/.env` 里的旧密钥。

**验证证据：**

```bash
# 1) 确认后端实际解析到哪个 .env，以及加载的密钥尾号
$ cd backend && python -c "
from dotenv import find_dotenv; print(find_dotenv())
from app.core.config import settings; print(settings.llm_api_key[-6:], len(settings.llm_api_key))"
D:\fdd\Git\1\exam-agent\backend\.env        # ← 命中的是 backend/.env，不是根 .env
2e25fa 67                                   # ← 正是报错里那个 ****25fa

# 2) 分别拿两个密钥打上游 /models，判定哪个才有效
$ curl -s -o /dev/null -w "%{http_code}\n" https://api.deepseek.com/models \
    -H "Authorization: Bearer <backend/.env 的密钥>"
401
$ curl -s -o /dev/null -w "%{http_code}\n" https://api.deepseek.com/models \
    -H "Authorization: Bearer <根 .env 的密钥>"
200                                         # ← 根 .env 里那把才是有效的

# 3) 把有效密钥写回 backend/.env 后复验
$ cd backend && python -c "
from app.core.config import settings
import httpx
print('loaded tail:', settings.llm_api_key[-6:])
print('models status:', httpx.get('https://api.deepseek.com/models',
      headers={'Authorization': f'Bearer {settings.llm_api_key}'}).status_code)"
loaded tail: c7e95f
models status: 200
```

**关键设计/取舍：** 不改代码、不给 `load_dotenv()` 加显式路径或加「多 `.env` 合并」逻辑——
两个 `.env` 是「新架构 vs 旧 Streamlit 参考」的既存分层，属预期状态；
本次纯属把值填错文件，最小修复即可（只改配置，不动行为）。

**遗留/风险：**
- `Settings` 的字段默认值在**导入时**由 `os.getenv()` 求值，`LLMService` 又是模块级单例，
  因此**改完 `.env` 必须重启 uvicorn**，`--reload` 不会感知 `.env` 变化。
- `.env` 已被 `.gitignore` 忽略（`.gitignore:5`），此修复不会进版本库；
  换机器/重新克隆后需**手工重建** `backend/.env` 与 `frontend/.env.local`。
- 根 `.env` 至今仍是旧 Streamlit 的配置源，容易再次误导；若后续彻底删除旧单体，应一并删掉它。

---

### CHG-018 — 新增 `scripts/import_user.py`：把另一台机器上的账号「按用户并入」本机库

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-13 |
| **范围** | 新增 `backend/scripts/import_user.py`（纯运维脚本，**无业务代码改动**） |
| **动机** | 账号 `huxiaodong`（含 Day-4 学习进度）是在**另一台机器**上创建的，本机现在是新账号 `admin`。需要把 `huxiaodong` 的数据搬过来，**同时保留本机的 `admin`**——即「并入」而非「整库覆盖」 |
| **改动** | 新增跨库并入脚本：从 `--src` 源库读取指定用户的全部行，写入本机库 |

**前置排查（结论：本机没有任何可恢复来源）**

「第四天进度」只存在各自机器的 SQLite 文件里，本机 4 个库文件全部查过，均无 `huxiaodong`：

| 数据库文件 | 账号 | 学习进度 |
|---|---|---|
| `backend/exam_agent.db`（当前） | 仅 `admin` | 仅 Day 1，且 `study_date` 为空 |
| `backend/_backup/exam_agent_20260912.db` | 仅 4 个 E2E 临时账号 | 2 行空进度 |
| `D:/fdd/Git/1/exam-agent1/backend/exam_agent.db` | **无 `users` 表** | **无 `ai_learning_progress` 表** |
| `D:/fdd/Git/exam-agent2/backend/exam_agent.db` | **无 `users` 表** | **无 `ai_learning_progress` 表** |

git 历史中亦从未提交过 `.db`，磁盘上无 SQL/dump 导出。故**唯一真实来源是另一台机器的 `backend/exam_agent.db`**。

**★ 先厘清「学习进度」在数据上是什么**（决定了搬迁清单）：

门控只看 `ai_learning_service.build_progress_context()` 的
`max_unlocked_day = max(ai_learning_progress.day where study_date 非空)`。
所以「Day 4」= `ai_learning_progress` 里 day 1~4 且 `study_date` 非空的行，
**外加**个性化数据：`weak_points` / `interval_note` / 小测成绩，以及 `ai_learning_review` 的复习调度。

**脚本做了什么：**

| 步骤 | 行为 |
|---|---|
| 前置校验 | 源库有 `users` 且该账号存在；目标库**不得**已存在同名账号（否则拒绝，防重复搬入） |
| 备份 | 实际写入前自动备份目标库到 `_backup/exam_agent_before_import_<时间戳>.db` |
| 账号本体 | 搬 `users` 行（`id` 就是用户名，**原样保留**，含口令哈希） |
| 简单表 | `ai_learning_progress` / `wrong_questions` / `user_profiles` / `study_plans` 按 `user_id` 过滤搬入 |
| 间隔复习 | `ai_learning_review` 搬入，`chunk_id` **按自然键重映射** |
| 私有卡 | 仅搬 `owner_user_id = <用户名>` 的卡；**跳过 `__public__` 公共课程卡**（本机已由 ingest 生成） |
| 自定义课程 | `custom_course` 及其 4 张子表搬入，子表 `course_id` 重映射到新建 id |

**关键设计/取舍：**

- **跨表外键按「自然键」重映射，绝不照抄 id。** 两库的自增 id 必然错位：
  - `ai_learning_review.chunk_id` → `ai_learning_chunk` 的自然键 `(owner_user_id, day, anchor)`
    （公共卡的部分唯一索引是 `(day, anchor) WHERE owner='__public__'`，私有卡是
    `(owner_user_id, day, anchor) WHERE owner<>'__public__'`，统一按三元组查即可）；
  - `custom_course_*` 的 `course_id` → 新插入的 `custom_course.id`。
  照抄 id 会让复习指向**别人的卡**，是静默的数据错乱。
- **跳过公共卡。** `ai_learning_chunk` 里 37 张 `__public__` 卡是只读共享资产
  （`AGENTS.md` 第 12 条），本机已由 `ingest_ai_learning` 生成；重复搬入会撞部分唯一索引。
- **按「源列 ∩ 目标列」插入**，容忍两库 schema 漂移（沿用 CHG-014 的教训：
  本项目无迁移工具，`create_all()` 只建表不补列，换机器极易遇到列差异）。
- **单事务 + `--dry-run` 走同一代码路径最后回滚**，因此「演练结果 == 实际结果」；
  失败自动回滚，不会留下半套数据，可安全重跑。
- **不做整库覆盖。** 本次需求明确要保留本机 `admin`；整库覆盖是另一条路径，未实现。

**用法（在 `backend/` 下执行）：**

```bash
# ① 先把另一台机器的库拷到本机任意位置（*.db 已被 .gitignore 忽略）
# ② 演练：只报告行数并回滚，不碰本机库
python -m scripts.import_user --src "D:/tmp/other_machine.db" --dry-run
# ③ 确认无误后实际写入
python -m scripts.import_user --src "D:/tmp/other_machine.db" --username huxiaodong --yes
```

**验证证据：**

在**数据库副本**上端到端验证（真实库全程未改动），并**故意制造 id 错位**以证伪「照抄 id」：

```text
# 构造「另一台机器」源库：公共卡 id 1 -> 38（删掉重插，id 已变）
#   私有卡 id=39；huxiaodong 的 custom_course 旧 id=2（与目标库新 id 1 错位）
源库伪造完成: 公共卡 id 1 -> 38（id 已变，用于验证重映射）
              私有卡 id=39, custom_course id=1

# DRY-RUN
  users                 搬入账号       1 行
  ai_learning_progress  搬入         4 行
  ai_learning_chunk     补入私有卡      1 行
  ai_learning_review    搬入         2 行
  custom_course         搬入         1 行
  custom_course_lesson  搬入         1 行
[DRY-RUN] 已回滚，目标库未改动。确认无误后加 --yes 实际执行。
dry-run 后目标库账号: ['admin'] -> 应仍只有 admin        ← 演练确实没落盘

# 实际执行 --yes 后的校验（13 项全 PASS）
  [PASS] admin 与 huxiaodong 并存 | ['admin', 'huxiaodong']
  [PASS] huxiaodong 有 Day1-4 进度且 study_date 非空 | [(1,'2026-08-21'),(2,'2026-08-22'),(3,'2026-08-23'),(4,'2026-08-24')]
  [PASS] max_unlocked_day 推导为 4 | max=4
  [PASS] admin 的进度未被破坏 | [('admin', 1)]
  [PASS] admin 的复习未被破坏 | [('admin', 2), ('admin', 3), ('admin', 4)]
  [PASS] huxiaodong 的复习行能 JOIN 到本库的卡
  [PASS] 公共卡在目标库仍是原 id | dst=1 src_new=38
  [PASS] 指向公共卡的复习已重映射到本库 id（未照抄源库新 id） | review.chunk_id=1   ★
  [PASS] 用户私有卡已补插 | (38, '私有正文')
  [PASS] 指向私有卡的复习已重映射
  [PASS] 公共卡数量未翻倍 | count=37
  [PASS] 自定义课程已搬入
  [PASS] 课程子行的 course_id 已重映射到新 id | lesson.course_id=1 new_course_id=1 (src 旧 id=2)   ★
  [PASS] 目标账号已存在时拒绝执行
[OK] 全部通过

# 真实库全程未被改动
$ python -c "..."
  users      : ['admin']
  进度行     : [('admin', 1)]
  复习行     : [('admin', 2), ('admin', 3), ('admin', 4)]
  公共卡数   : 37
  custom_course: 0
```

**遗留/风险：**

- **脚本尚未在真实源库上跑过** —— 本机没有那台机器的库文件，等文件到位后需先 `--dry-run` 再实际执行。
- **口令是随 `users` 行搬入的 PBKDF2 哈希，无法反推。** 若忘了 `huxiaodong` 的口令，
  搬过来后仍需重置：`python -m scripts.set_password --username huxiaodong`。
  注：`set_password.py` **只能改已有账号、不能建号**，账号由本脚本负责建立。
- **两库 schema 若有差异，只按列交集搬迁**：目标库缺少的列不会被补，
  源库缺少的列则留空。搬完建议跑一次 `python -m scripts.sync_schema --dry-run` 确认。
- **`ai_learning_chunk` 仍缺 2 条部分唯一索引**（既有问题，见 CHG-017）；
  本脚本已按 `(owner, day, anchor)` 去重规避，但该索引缺失本身仍未修。
- 未提供「整库覆盖」与「双向同步」；本脚本是**单向、一次性**的并入工具。

---

### CHG-017 — 修复 `POST /api/custom-courses` 的裸 500：LLM 侧异常统一映射为 502

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-13 |
| **范围** | 后端 1 个文件：`backend/app/services/custom_course_service.py`（新增 `_complete_outline_json` 并改 `_generate_outline` 调用它） |
| **动机** | 前端提交创建课程请求（`{"topic":"成人本科考试学习内容","level":"beginner","target_days":14,"daily_minutes":40,"materials":[]}`）报 **Internal Server Error**，页面只显示「创建课程失败」，无法判断原因 |
| **改动** | 把大纲阶段的 LLM 调用包一层：捕获异常后，若已是 `CustomCourseError` 则原样抛出，否则 `logger.exception` 记录后转换为 `llm_failed(str(e))`（**502**）。口径与 `get_or_create_lesson` 的讲义生成保持一致 |

**根因（分两段，缺一不可）：**

1. **配置层（真正的阻塞）**：`backend/.env` 的 `LLM_API_KEY` 已失效，DeepSeek 返回
   `401 Authentication Fails, Your api key: ****25fa is invalid`。
   ⚠️ 这与 CHG-013 的遗留项吻合——远端历史提交曾泄露真实 Key，**该 Key 应已在控制台吊销**，
   当前 `.env` 里正是这把已吊销的旧 Key。
2. **代码层（把可读错误吞成了 500）**：`create_course` → `_generate_outline` 直接调
   `custom_course_llm.complete_json`，**没有捕获异常**；而 `openai.AuthenticationError`
   不属于 `CustomCourseError`，于是穿过 API 层的 `except CustomCourseError` 逃逸；
   `app/main.py` 又没有全局 `exception_handler` → FastAPI 回裸 **500 Internal Server Error**。

**★ 影响范围远大于「自定义课程」**：所有 Agent 共用同一个 `llm_service` 单例
（`base_agent` / `ai_learning_agent` / `planning` / `review` / `essay` / `practice` /
`material` / `general` / `custom_course`），因此**这一把 Key 失效会让全站 AI 功能一起 401**，
并非自定义课程模块独有。

**关键设计/取舍：**

- **只修「异常映射」，不动「错误文案来源」。** 直接透出 provider 原始报文
  （`Error code: 401 - ... api key: ****25fa is invalid`），能一眼定位到是 Key 问题；
  与 `get_or_create_lesson` 的既有做法一致，避免为两家 provider 各写一套文案映射。
  密钥由服务端掩码（`****25fa`），不泄漏完整 Key。
- **保留 `CustomCourseError` 原样抛出**，只兜非业务异常。
  这样 `normalize_outline` 的专属文案（如「大纲结构不合法：缺少 title」）不会被二次包装成
  无信息的 `str(e)`（已用桩验证，见证据 ③）。
- **`logger.exception` 必留。** 异常被转换成 502 后调用方只看得到 message，
  没有日志就丢失了 traceback，下次排障还得重演一遍。
- **未加全局 `exception_handler`。** 那会影响所有接口、属独立改动，本次只把该模块
  与自身的兄弟路径（讲义生成）对齐，不扩大爆炸半径。

**验证证据：**

```text
# ① 直接验证 LLM 调用本身（暴露真实根因）
$ cd backend && python -c "... llm_service.chat_completion([...]) ..."
openai.AuthenticationError: Error code: 401 -
  {'error': {'message': 'Authentication Fails, Your api key: ****25fa is invalid',
             'type': 'authentication_error', ...}}
model = deepseek-flash | base_url = https://api.deepseek.com | key set = True len=67

# ② HTTP 层：修复前后对比（同一请求体）
#    修复前：500 {"detail":"Internal Server Error"}      ← 用户报障现象
#    修复后：
$ python - <<'PY'  # 用 issue_token('admin') 直接打后端 8000
  HTTP 状态码 : 502
  响应体      : {"detail": "Error code: 401 - {'error': {'message': 'Authentication Fails,
                Your api key: ****25fa is invalid', 'type': 'authentication_error', ...}}"}
PY

# ③ normalize_outline 的专属文案未被重复包装（桩掉 complete_json 返回非法结构）
$ python -c "... complete_json -> {'title':'','days':[]} ..."
[OK] normalize_outline 报错保留原样 -> 502 | 大纲结构不合法：缺少 title

# ④ 既有离线测试无回归
$ python tests/test_ai_learning_parser.py   → 12/12 通过   退出码 0
$ python tests/test_retriever.py            → 13/13 通过   退出码 0
$ python tests/test_security.py             → [OK] 全部通过 退出码 0
$ python tests/test_lesson_service.py       → [OK] 全部通过 退出码 0
```

**遗留/风险：**

- **★ 真正的阻塞未解，需人工处理**：`backend/.env` 的 `LLM_API_KEY` 必须换成
  [DeepSeek 控制台](https://platform.deepseek.com/api_keys) 新签发的 Key 并**重启后端**；
  在此之前**全站 AI 功能都不可用**，本次修复只是让报错变得可读。
- **两个既有测试失败，与本改动无关**（已确认这两个测试均不引用任何 `custom_course` 代码）：
  - `tests/test_user_isolation.py`：`ai_learning_chunk` **缺少应有的 2 条部分唯一索引**
    （现库只有 3 条普通索引），故「重复公共卡被唯一约束拒绝」失败。
    按 `AGENTS.md`，这属于「约束/索引变更须手工处理」，应执行
    `python -m scripts.rebuild_chunk_table`（**先备份**）修复。疑为 CHG-014 重建库时遗留。
  - `tests/test_quiz_progression.py`：`AttributeError: 'NoneType' ... quiz_score`，
    取不到 Day 3 的进度行，属库内数据状态问题（当前库仅 `admin` 一个账号）。
- 未验证「恢复正常 Key 后的成功路径」——手上没有可用 Key，无法端到端确认；
  换 Key 后建议直接跑一次创建课程确认。

---

### CHG-016 — 新增根目录 `start.bat`：Windows 一键启动前后端

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-13 |
| **范围** | 新增仓库根目录 `start.bat`（纯运维脚本，**无业务代码改动**） |
| **动机** | 收尾 CHG-012 的遗留项：「项目**没有一键启动脚本**，容易再出现『只起了一个服务』」。此前每次都要手开两个终端、分别 `cd` 到 `backend/` 与 `frontend/` 再敲命令 |
| **改动** | 新增 `start.bat`（Windows 批处理，双击即用）。三段式：**① 环境自检 → ② 端口检查 → ③ 启动 + 就绪探测 + 开浏览器**。前后端各起在**独立窗口**（标题 `exam-agent backend 8000` / `exam-agent frontend 3000`），日志互不干扰，可各自 Ctrl+C |

**它做了什么：**

| 阶段 | 动作 |
|---|---|
| ① 环境自检 | `python` / `node` 是否可用并打印版本；`backend\.env`、`frontend\.env.local` 是否存在；两处 `AUTH_SECRET_KEY` **是否都已配置且取值一致**；`frontend\node_modules` 是否已装；后端 Python 依赖（`fastapi`/`uvicorn`）是否可导入 |
| ② 端口检查 | 8000 / 3000 是否空闲；**被占用则直接中止**，并打印占用者 PID 与 `taskkill /F /T /PID <pid>` 命令。任一项不通过即整体中止（退出码 1），不会「起了一半」 |
| ③ 启动 | 独立窗口启动后端（`uvicorn app.main:app --reload`，**8000**）与前端（`next dev -p 3000`）；随后轮询探测至就绪（后端 `/openapi.json`、前端 `/login` 返回任意 HTTP 状态码），打印结果并打开 `http://localhost:3000` |

**关键设计/取舍：**

- **端口口径固定 8000，与 `frontend/.env.local` 的 `BACKEND_URL` 对齐**。
  这正是 CHG-012 的根因——后端起在别的端口、前端按 8000 去连，表现为登录 502 / `ECONNREFUSED`。
  脚本把两个端口提成开头常量（`BACKEND_PORT` / `FRONTEND_PORT`），避免口径再次漂移。
- **前端不用 `npm run dev`，改为 `node ./node_modules/next/dist/bin/next dev`**。
  本机 `npm`/`npx` 走 shim 会间接触发**被封禁的 `wsl.exe`**，直接调用本地 next 二进制绕开它。
- **所有路径由 `%~dp0` 推导，不写死绝对路径**。沿用 CHG-014 的教训：
  写死 `D:\fdd\...` 只是把同一个坑挪个位置，换目录 / 换副本仍会崩。
- **探测本机服务一律加 `--noproxy "*"`**。本机设有 `http_proxy`，不加会把「连接被拒」伪装成 502，误导排查方向（CHG-012 已记录该陷阱）。
- **端口被占用时中止，而不是默默接管**。CHG-012 就吃过「改动前遗留的旧后端挂在 8001」的亏；
  脚本把占用者 PID 直接打出来，把「要不要杀」的决定权交回使用者，不自作主张 `taskkill`。
- **就绪探测用 `curl.exe`，缺 curl 时降级为「跳过探测」而非误报未就绪**。
  `curl.exe` 为 Win10 1803+ 自带；缺失时打印提示并跳过，避免把「探测手段缺失」说成「服务没起来」。
- **未顺带提供停止脚本**（本次需求明确「只要启动」）。停服务靠关闭日志窗口或 Ctrl+C；
  端口冲突时脚本会给出 `taskkill` 命令。

**★ 最大的坑：`.bat` 必须是 GBK(cp936) 编码 + CRLF 换行**

本次主要调试成本在此，两次失败后才定位：

| 尝试 | 结果 |
|---|---|
| UTF-8 文件 + 脚本内 `chcp 65001` + **LF** | ✗ 炸：满屏「'xxx' 不是内部或外部命令」，`!变量!` 不展开 |
| GBK 文件（无 chcp）+ **LF** | ✗ 同样炸，片段更碎（`setlocal EnableExtensions` 被截成 `leExtensions`） |
| **GBK 文件（无 chcp）+ CRLF** | ✅ 正常，中文清晰 |

**结论：纯 LF 换行是主因**——cmd 的批处理解析器按字节定位，LF 会让它整体错位；
**在脚本中途 `chcp 65001` 切换代码页同样会让解析器错位**，所以不能靠它来支持 UTF-8。
最终形态必须是 **GBK + CRLF**，该约束已写进文件头注释。

**验证证据：**

```text
# ① 结构校验：编码 GBK、无 BOM、CRLF（CR 数 == LF 数 == 行数）
$ file start.bat
start.bat: DOS batch file, ISO-8859 text, with CRLF line terminators

$ iconv -f GBK -t UTF-8 start.bat >/dev/null && echo "是合法 GBK"
是合法 GBK

$ printf "CR=%s LF=%s\n" "$(tr -cd '\r' <start.bat|wc -c)" "$(tr -cd '\n' <start.bat|wc -c)"
CR=238 LF=238

# ② 正常启动路径（前后端端口均已释放），退出码 0
$ cmd /c start.bat
==============================================================
  exam-agent 一键启动
==============================================================
  仓库根目录 : D:\fdd\Git\1\exam-agent
  后端       : http://127.0.0.1:8000   (FastAPI / uvicorn)
  前端       : http://localhost:3000  (Next.js / Turbopack)
==============================================================

[1/3] 环境自检
--------------------------------------------------------------
  [OK] Python : Python 3.10.6
  [OK] Node.js : v22.17.0
  [OK] backend\.env 存在
  [OK] frontend\.env.local 存在
  [OK] 前后端 AUTH_SECRET_KEY 一致
  [OK] 前端依赖已安装
  [OK] 后端 Python 依赖可用 (fastapi / uvicorn)

[2/3] 端口检查
--------------------------------------------------------------
  [OK] 端口 8000 (后端) 空闲
  [OK] 端口 3000 (前端) 空闲

[3/3] 启动前后端（各自的日志窗口即将弹出）
--------------------------------------------------------------
  [OK] 已启动后端窗口 (exam-agent backend 8000)
  [OK] 已启动前端窗口 (exam-agent frontend 3000)

  等待服务就绪 ...
  [OK] 后端 已就绪 (HTTP 200)
  [OK] 前端 已就绪 (HTTP 200)

==============================================================
  [OK] 后端就绪   http://127.0.0.1:8000
  [OK] 前端就绪   http://localhost:3000
==============================================================

# ③ 两个服务确实独立常驻，且命令行/工作目录正确
$ netstat -ano | grep -E ":(8000|3000)\s" | grep -i listening
  TCP    0.0.0.0:3000    0.0.0.0:0    LISTENING    23328
  TCP    127.0.0.1:8000  0.0.0.0:0    LISTENING    21852
  TCP    [::]:3000        [::]:0       LISTENING    23328

$ Get-CimInstance Win32_Process | ? { $_.CommandLine -match 'uvicorn|next' }
PID 21852: python  -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
PID 23328: node  ./node_modules/next/dist/bin/next dev -p 3000
PID 23328: ...\frontend\node_modules\next\dist\server\lib\start-server.js

$ curl -s --noproxy '*' -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/openapi.json
200
$ curl -s --noproxy '*' -o /dev/null -w "%{http_code}\n" http://localhost:3000/login
200

# ④ 端口被占用时必须中止、并给出可执行的处置命令（后端 8000 / 前端 3000 都在跑时重跑）
$ cmd /c start.bat
[2/3] 端口检查
--------------------------------------------------------------
  [X] 端口 8000 (后端) 已被 PID 9564 占用
      请先结束它再重试:  taskkill /F /T /PID 9564
  [X] 端口 3000 (前端) 已被 PID 15140 占用
      请先结束它再重试:  taskkill /F /T /PID 15140

==============================================================
  自检未通过：共 2 项问题，已中止启动。
==============================================================
$ echo $?
1        # ← 中止，不会只起一半
```

> 注：本次捕获管道偶在行尾附加 `X`，属工具产物，非脚本输出，上文已剔除。

**遗留/风险：**

- **未提供停止脚本**（需求明确只要启动）。停服务靠关闭那两个日志窗口或 Ctrl+C；
  若端口被残留进程占用，脚本会打印 `taskkill /F /T /PID <pid>` 供手动执行（CHG-012 的「残留旧后端」场景）。
- **编码 + 换行是脆弱约束**：本工作区内多个编辑器 / AI IDE 默认按 UTF-8 保存，
  一旦把 `start.bat` 另存为 UTF-8 或改成 LF，脚本会直接炸。目前只靠文件头注释警示，**无技术手段强制**。
  （实测 Write/Edit 工具会沿袭原文件编码，不会破坏 GBK；风险主要来自人工编辑器。）
- **3000 / 8000 是脚本内常量**：若要改端口，必须同步改 `frontend/.env.local` 的 `BACKEND_URL` /
  `NEXT_PUBLIC_API_URL`，否则重现 CHG-012 的口径不一致。
- **未验证真实「双击」路径**：自动化验证走的是 `cmd /c start.bat < /dev/null`，
  与双击的唯一差别是末行 `pause` 会真正等待按键。自动开浏览器分支已在**完整不跳过**的那次运行中覆盖。

---

### CHG-015 — 新增独立「自定义课程」模块（主题出大纲 / 按天讲义与小测 / 2/3 解锁 / 本课问答）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-12 |
| **范围** | 后端新增 11 个文件、修改 2 个文件；前端新增 14 个文件、修改 6 个文件；新增 4 个后端测试 |
| **动机** | 现有两套「学」都绑死领域：考公 `study_plans` 不是课程，`/ai-learning` 只能学平台只读笔记。用户需要第三条路径——自定主题（如「Java 基础」）生成课程并按天学习 |
| **规格/计划** | `docs/specs/2026-09-12-custom-learning-plan-design.md`、`docs/plans/2026-09-12-custom-learning-plan.md` |
| **改动** | ① 新增五张表 `custom_course` / `custom_course_material` / `custom_course_chunk` / `custom_course_lesson` / `custom_course_progress`；② 新增路由 `/api/custom-courses`（创建/列表/详情/重生成/确认/删除/讲义/小测/判分/SSE 问答）；③ 新增 `CustomCourseRetriever`（按 `(user_id, course_id)` 分桶 BM25，只复用 `tokenize_zh` / `_BM25Index`，不并入平台课桶）；④ 新增三份独立 Prompt 与 `CustomCourseAgent`（不注册进 `prompt_service`，避免考公人设污染）；⑤ 前端新增 `/courses`、`/courses/new`、`/courses/[id]` 与 `components/custom-course/*`；⑥ BFF 白名单加 `custom-courses`，讲义 GET 单独 90s 超时 |

**关键设计/取舍：**

- **独立模块、零新增依赖**：不改 `ai_learning_*`、`study_plans`、`docs/ai-learning/`；不引入 LangChain / 向量库 / 新 npm·PyPI 依赖，复用 OpenAI SDK + 自研 BM25。
- **通过标准刻意区分**：本模块小测 **答对 2 题（2/3）** 即解锁下一天，与平台课「3 题全对才过」并存，UI 文案写「答对 2 题即可进入下一天」，不复用平台课满分门控函数。
- **问答不走考公 chat**：自定义课**不注册**进 chat `MODULES` / orchestrator；问答用独立 `ASK_PROMPT`（无「胡小冬」人设），并在 prompt 层禁止超前讲解与泄题。
- **身份与隔离（CHG-010 约束）**：所有接口 `Depends(get_current_user)`，请求体不含 `user_id`；service/repository 的 `user_id` 必填无默认；非属主资源一律 **404**；删除课程由 repository 显式按表级联（SQLite 默认不开 `PRAGMA foreign_keys`）。
- **SSE 遵循 L7**：`prepare_ask` 在端点内查库并转为纯 dict，生成器内不出现任何 ORM 对象。
- **草稿不可改、仅可重生成**：`draft` 状态可 `regenerate-outline`；`active` 后再确认/重生成返回 409。
- **已通过的天不回退**：`completed` 后重测失败，响应 `passed=False`，但持久化 `passed` 不回退、课程 `status` 不被改回 `active`。

**新增文件：**

```text
backend/app/services/custom_course_constants.py
backend/app/services/custom_course_errors.py
backend/app/services/custom_course_chunker.py
backend/app/services/custom_course_validate.py
backend/app/services/custom_course_llm.py
backend/app/services/custom_course_retriever.py
backend/app/services/custom_course_service.py
backend/app/models/custom_course.py
backend/app/repositories/custom_course_repository.py
backend/app/prompts/custom_course_outline_prompt.py
backend/app/prompts/custom_course_lesson_prompt.py
backend/app/prompts/custom_course_ask_prompt.py
backend/app/agents/custom_course_agent.py
backend/app/schemas/custom_course_schema.py
backend/app/api/custom_courses.py
backend/tests/test_custom_course_chunker.py
backend/tests/test_custom_course_validate.py
backend/tests/test_custom_course_progression.py
backend/tests/test_custom_course_isolation.py
frontend/types/customCourse.ts
frontend/services/customCourseService.ts
frontend/app/courses/page.tsx
frontend/app/courses/CourseList.tsx
frontend/app/courses/new/page.tsx
frontend/app/courses/new/NewCourseForm.tsx
frontend/app/courses/[id]/page.tsx
frontend/components/custom-course/CourseBoard.tsx
frontend/components/custom-course/DraftOutline.tsx
frontend/components/custom-course/OutlineNav.tsx
frontend/components/custom-course/LessonPanel.tsx
frontend/components/custom-course/QuizPanel.tsx
frontend/components/custom-course/AskPanel.tsx
```

**修改文件：** `backend/app/models/__init__.py`（导出五张模型）、`backend/app/main.py`（注册路由）、`frontend/app/api/_lib/backend.ts`（白名单）、`frontend/app/api/proxy/[...path]/route.ts`（讲义 90s 超时）、`frontend/services/http.ts`（`ApiError` / `timeoutMs` / `detail` 对象解析）、`frontend/components/chat/ChatWindow.tsx`、`frontend/app/review/page.tsx`、`frontend/components/ai-learning/AiLearningBoard.tsx`（导航加入口）。

**验证证据（真实输出）：**

```text
$ python tests/test_custom_course_chunker.py
PASS | 资料按 ## 切成 ≥2 块
PASS | 资料块元信息正确
PASS | 资料 seq 从 1 连续
PASS | 无标题长文被切块
PASS | 单块 ≤800 字（允许末块更短）
PASS | 讲义含 knowledge 块
PASS | 「动手练习」归 exercise
PASS | 小测题单独成卡
PASS | 题卡不含「正确答案」与解析
PASS | knowledge 锚点格式
PASS | question 锚点格式
[OK] 全部通过

$ python tests/test_custom_course_validate.py
PASS | days 不连续 → 502
PASS | total_days 低于 3 → 502
PASS | 合法大纲归一成功
PASS | 无进度 current_day=1
PASS | 无进度 Day1 解锁
PASS | 无进度 Day2 锁定
PASS | Day1 通过 current_day=2
PASS | Day1 done / Day2 unlocked
PASS | 全部通过 current_day=total
PASS | 全部通过无锁定
PASS | 讲义含「正确答案」→ 502
PASS | 小测非 3 题 → 502
PASS | 合法讲义归一成功
[OK] 全部通过

$ python tests/test_custom_course_progression.py
PASS | create status=draft / 列表可见
PASS | confirm status=active, current_day=1, max_unlocked_day=0
PASS | 锁定天 GET 404 且不落 lesson 行
PASS | Day1 讲义 ready 且 quiz 无 answer
PASS | 1/3 passed=False, current_day=1
PASS | 2/3 passed=True, current_day=2
PASS | Day2 讲义 ready
PASS | Day1 复用同一讲义，未二次调用 LLM
PASS | Day3 通过 → status=completed, current_day=3
PASS | 重测全错 passed=False 但 status 仍 completed, max_unlocked=3
[OK] 全部通过

$ python tests/test_custom_course_isolation.py
PASS | repo.get_course 跨用户为 None / service.get_detail 404
PASS | repo.delete_course 跨用户 False / service.delete_course 404
PASS | B 课检索命中自己资料且不含 A 资料（两课资料都含「Java」）
PASS | A 课检索不含 B 资料且能命中自己资料
PASS | 检索器源码不出现 AiLearningChunk
PASS | active 重生成大纲 409 / active 再确认 409
PASS | A 问答不含 B 资料，来源为 dict
[OK] 全部通过

$ python -m scripts.sync_schema --dry-run
数据库：sqlite:///./exam_agent.db
[OK] schema 已与 ORM 定义一致，无需变更。

$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
（无输出，exit 0）

$ cd frontend && node ./node_modules/next/dist/bin/next build
✓ Compiled successfully in 7.4s
  Finished TypeScript in 5.0s ...
✓ Generating static pages using 11 workers (14/14) in 499ms
Route (app)
├ ƒ /courses
├ ƒ /courses/[id]
├ ƒ /courses/new
（exit 0）
```

**遗留/风险：**

- **无资料讲义可能不准确**：`source_mode=llm` 时内容由模型生成，已在 `assumptions` 与问答 prompt 中声明；第一期不做外网检索。
- **同步生成阻塞请求**：讲义首次生成可能 10–40s，依赖 BFF 与前端 90s 超时 + 409「正在生成」轮询（最多约 60s）；第一期不上任务队列。
- **2/3 与平台课满分并存**：两套模块、两套文案，UI 明确写「答对 2 题即可进入下一天」。
- **未做 UI 手测**：无浏览器环境下仅以任务 15/16 单测 + `tsc --noEmit` + `next build` 作为验证，未做真实点击流程手测。

---

### CHG-014 — 修复验证脚本的硬编码绝对路径（换目录即崩），并处置本地 dev 库 schema 漂移

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-12 |
| **范围** | 测试脚本修复（`backend/tests/verify_auth_e2e.py`、`backend/tests/verify_sse_streaming.py`）；本地开发库 `backend/exam_agent.db` 处置 |
| **动机** | 本机按 CHG-010 流程启动项目后跑 `tests/verify_auth_e2e.py`，收尾清理步骤抛 `NotADirectoryError: [WinError 267] 目录名称无效`——脚本把后端根目录写死成 `r"D:\fdd\exam-agent\backend"`，而本仓库在 `D:\fdd\Git\1\exam-agent`。清理失败 → 每跑一次就残留两个 E2E 测试账号。同一文件里还发现 `verify_sse_streaming.py` 把前端端口写死成 **3100**（CHG-011 的临时实例端口），与 CHG-012 第 5.3 节「前端 3000 / 后端 8000」的口径相矛盾 |
| **改动** | ① 两处 `cwd=r"D:\fdd\exam-agent\backend"` 改为 `cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))`（由脚本位置推导后端根目录）；② `verify_sse_streaming.py` 补 `import os`，并把 `BACKEND` / `FRONTEND` 改为 `os.environ.get("E2E_BACKEND"/"E2E_FRONTEND", "http://127.0.0.1:8000"/"http://127.0.0.1:3000")`，端口口径与 `verify_auth_e2e.py` 对齐，同时可用环境变量指向临时实例 |

**关键设计/取舍：**

- **用 `__file__` 推导而非「改成新的绝对路径」**：写死 `D:\fdd\Git\1\exam-agent\backend` 只是把同一个坑挪个位置，
  换机器 / 换副本仍会崩。以脚本自身位置为锚点，是唯一与「仓库可任意复制」相容的写法。
- **端口保留环境变量覆盖**：CHG-011 用过 `:3100` 跑临时实例，硬改成 3000 会丢掉这个能力，
  因此改为「默认 3000 + 可覆盖」，而不是简单替换常量。

**★ 附带处置：本地 dev 库 schema 漂移（非代码改动，属环境状态）**

该库文件随分支从旧副本带入，`create_all()` 只建缺表、不补列，导致三张表落后于当前 ORM：
`study_plans` 缺 9 列、`wrong_questions` 缺 9 列、`user_profiles` **缺自增主键 `id`**（其现存主键是 `user_id`）。
直接症状：`POST /api/review/questions` 500 —— `sqlite3.OperationalError: table wrong_questions has no column named error_reason`。

- **为什么不用 `sync_schema`**：该脚本自述**只支持补列**。`user_profiles.id` 在 ORM 里是
  `primary_key=True, autoincrement=True`，`ALTER TABLE ADD COLUMN` 补出来的是一个**普通列、不是主键**，
  会留下「能跑但主键失效」的隐性坏状态。
- **处置**：先把库备份到 `backend/_backup/exam_agent_20260912.db`（`*.db` 已被 `.gitignore` 忽略），
  再删除 `exam_agent.db` 由 `create_all()` 重建。库内仅有 **4 个历史 E2E 测试残留账号**，
  业务表全空，无真实数据损失。
- 重建后执行 `python -m scripts.ingest_ai_learning` 重新入库课程知识卡 ——
  否则 `ai_learning_chunk` 为空，新用户播种不到 Day 1 复习卡，
  表现为 `review_total=0`（这正是修复前 E2E 第 4 项失败的真因）。

**验证证据：**

```text
# 1. 结构一致性（重建后）
$ python -m scripts.sync_schema --dry-run
数据库：sqlite:///./exam_agent.db
[OK] schema 已与 ORM 定义一致，无需变更。

# 2. 知识卡入库
$ python -m scripts.ingest_ai_learning
解析文件：5 个，知识卡 37 个 {'route': 1, 'knowledge': 12, 'exercise': 4, 'question': 12, 'strategy': 4, 'review': 4}
[OK] chunks_upserted=37 progress_upserted=0 reviews_created=0

# 3. 端到端（前后端均已启动：3000 / 8000），退出码 0，30 项全 PASS
$ python tests/verify_auth_e2e.py
  [PASS] 新用户已播种复习卡 — review_total=3          ← 修复前为 FAIL (review_total=0)
  [PASS] B 创建错题成功 — HTTP 201                    ← 修复前为 FAIL (HTTP 500)
  ...
--- 清理测试账号 ---
  已请求清理 e2ea68b19d / e2eb68b19d                  ← 修复前在此抛 NotADirectoryError
============================================================
[OK] BFF + 鉴权端到端验证全部通过

# 4. 清理确实生效 / 库无残留
残留用户: 0   wrong_questions: 0   ai_learning_chunk: 37
```

**遗留/风险：**

- `verify_sse_streaming.py` 的端口口径已修正，但**尚未在本机实跑**（SSE 用例耗时较长），
  下次回归时需确认它同样全绿。
- 本仓库**仍无迁移工具**：`sync_schema` 只补列，遇到「主键 / 唯一约束 / 索引」变更仍只能
  重建库或手工处理（另见 `rebuild_chunk_table` 的“残留 `_old` 表即拒绝执行”保护）。
- CHG-013 记录的**远端历史密钥泄露问题仍未消除**（`0d82fe0` / `a8c6ca0` 含真实 LLM Key），
  必须在 DeepSeek 控制台吊销并轮换。

---

### CHG-013 — 工作区接入 Git 与 Gitee：建立根仓库 + 密钥防泄漏 .gitignore

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 仓库结构变更。新增根 `.gitignore`；根 `.env.example` 去密钥；工作区根目录由「非 git 仓库」变为 git 仓库并接入 Gitee |
| **动机** | 用户要求把本地代码推送到 Gitee（提交信息「登录功能」）。此前根目录**不是 git 仓库**，`backend/` **完全不在版本控制内**，`frontend/.git` 是 create-next-app 的孤立骨架仓库且**无远端** |
| **改动** | ① 根目录 `git init -b master`，追加 `origin` = `https://gitee.com/cheer-up-programmer/exam-agent.git`；② 新增根 `.gitignore`（排除真实 `.env`、`*.db`、`__pycache__/`、`node_modules/`、`.next/`、`.workbuddy/`）；③ 根 `.env.example` 的真实 Key 换为占位符，并归一模型名为 `deepseek-flash`；④ `frontend/.gitignore` 增加 `!.env.example` 放行模板；⑤ 移出嵌套仓库 `frontend/.git` → `D:\fdd\_backup_frontend_git_20260911\dot-git`（保留备份） |

**关键设计/取舍：**

- **不使用强推**：本次提交以远端 `a8c6ca0`（`origin/master`）为**父提交**，推送即快进，
  Gitee 现有历史（LICENSE、初始化提交）完整保留。因两份副本历史无共同祖先，普通推送本会被拒；
  挂在远端 HEAD 之上是最干净的解法。
- **`.workbuddy/` 不入库**：那是 AI 代理工作数据（含内部排查笔记与用户名），非项目源码，
  且本仓库为**公开**仓库。
- **嵌套 `frontend/.git` 必须移出**：否则根仓库会把 `frontend/` 当成 gitlink（submodule）收录，
  产生一个缺 `.gitmodules` 的坏仓库。原目录只有一个 create-next-app 骨架提交、无远端，移出无损失。

**★ 必须先解决的历史泄露（本次并未消除）：**

远端 `origin/master` **至今仍跟踪** `.env`、`.env.example`、`backend/.env` 三个文件，
且**每一个都含真实 LLM Key**（`sk-7d32…`），另有 39 个 `.pyc`。
清理提交 `2f13eac` 只存在于 `D:\fdd\1\exam-agent` 副本，**从未推送**。

本次提交已把这四个文件从**最新版本**中移除（`.env`/`backend/.env` 不再跟踪、`.env.example` 改为占位符），
但**历史提交 `0d82fe0` / `a8c6ca0` 里的密钥依然公开可见**。
→ **唯一真正的补救是到 DeepSeek 控制台吊销并轮换该 Key。**

**验证证据：**
```text
# ① 远端 master 曾跟踪的 .env 文件（均含真实密钥）
$ git ls-tree -r --name-only origin/master | grep -iE "\.env"
.env
.env.example
backend/.env
backend/.env.example
$ git show origin/master:.env | grep -cE "sk-[A-Za-z0-9]{20,}"
1

# ② 提交前入库安检：暂存区「新增行」不含任何长密钥串（真实值 = 0）
$ git ls-files | grep -iE "\.env"
.env.example
backend/.env.example
frontend/.env.example
$ git diff --cached | grep -cE "^\+.*(sk-[A-Za-z0-9]{20,}|AUTH_SECRET_KEY=[A-Za-z0-9_-]{20,})"
0
$ git diff --cached | grep -c "^-.*sk-"             # 3（= 从最新版本里移除旧 .env，属预期）
$ git ls-files | grep -cE "\.(db|db\.bak)$"         # 0
$ git ls-files | grep -c "\.pyc$"                   # 0
$ git ls-files | grep -c "node_modules/"             # 0
$ git ls-files | wc -l                               # 268

# ③ 提交结构：父提交 = origin/master（a8c6ca0）→ 推送为快进，无需强推
$ git log --oneline -2
<本次提交> 登录功能
a8c6ca0 add LICENSE.

# ④ 远端最终状态（重新 fetch 后核验真实对象，非本地 ref）
$ GIT_TERMINAL_PROMPT=0 git fetch origin
$ git log -1 --format="%H%n作者: %an <%ae>%n信息: %s" origin/master
334b9704b10274456ec479ab613a5d68e589d893
作者: @fdd0926 <18595711427@163.com>
信息: 登录功能
$ git ls-tree -r --name-only origin/master | grep -ciE "\.pyc$|\.db$"   # 0
$ git ls-tree -r --name-only origin/master | grep -iE "\.env"
.env.example
backend/.env.example
frontend/.env.example
```

**遗留/风险：**

- ✅ **推送已完成**（含两次修正，见下方「后续修正」）。
- **密钥轮换未完成**（同 CHG-010/011 遗留项）：**历史提交** `0d82fe0` / `a8c6ca0` 里的
  真实 Key 仍公开可见，必须到 DeepSeek 控制台吊销重建。
- 本次将 `backend/` 全量纳入版本控制 268 个文件，改动量较大，建议在 Gitee 上核对。

**后续修正（同日 15:00 前后，均已推送）：**

1. **首次推送被 `403 Access denied` 挡住** —— 成因并非「账号无权限」那么简单：
   本机 `git` 实际解析到 `D:\工作\git\Git\cmd\git`，其**系统级**配置含
   `credential.helper=manager-core`（在助手链中**优先于** `~/.gitconfig` 的 `store`），
   Gitee 凭据实际存在 **Windows 凭据管理器**（`git:https://gitee.com`，用户 `395853952@qq.com`）。
   → 只改 `~/.git-credentials` **完全不生效**。已 `cmdkey /delete:git:https://gitee.com` 清除旧凭据，
   改用用户指定的 **`18595711427`** 账号重新认证后推送通过。
2. **提交作者写错成他人** —— 继承自全局 `~/.gitconfig` 的
   `user.name=yangshuai` / `user.email=395853952@qq.com`，署名显示为「杨帅」。
   **★ 提交作者（`user.name/email`，写进提交对象的纯标签）与推送凭据（决定谁有权推）
   是两套独立机制**，更换推送账号**不会**改变署名。对照远端历史，本项目正确身份为
   **`@fdd0926 <18595711427@163.com>`**（邮箱前缀与 Gitee 账号同号，互为印证）。
   → 已 `git config --local` 设为该身份（**不动全局**，避免影响其它项目），并
   `git commit --amend --author="..."` 修正后**强制推送**（`--force-with-lease`，非 `--force`）。

---

### CHG-012 — 修复「登录 502 / ECONNREFUSED」：后端端口口径统一为 8000

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 运维问题修复 + 文档口径修正。**无业务代码改动** |
| **动机** | 前端 `/login` 提交后返回 **502**，BFF 日志 `[auth/login] 后端不可达: TypeError: fetch failed` + `ECONNREFUSED` |
| **改动** | ① 后端端口口径统一为 **8000**；② 修正第 5.3 节「后端端口＝8001」的过时记载（并标注历史条目）；③ 终止 8001 上的残留后端进程 PID 26136；④ 修 `backend/tests/verify_auth_e2e.py`：端口改为环境变量可覆盖（默认 **3000/8000**，原硬编码 `:3100`），并加 `ProxyHandler({})` 跳过系统代理 |

**根因（与表面症状不同）：**

不是「后端没启动」，而是**端口口径不一致**——后端起在 8001，前端却按 `.env.local` 去连 8000：

| 事实 | 值 |
|---|---|
| `frontend/.env.local` 的 `BACKEND_URL` / `NEXT_PUBLIC_API_URL` | `http://localhost:8000` |
| 当时 8000 端口监听 | **无**（空） |
| 当时 8001 端口监听 | **有**（PID 26136，已加载当前代码） |
| `CHANGELOG` 5.3 记载 | 「后端端口＝**8001**」（过时，与配置矛盾） |

无人监听 8000 → `ECONNREFUSED`（`AggregateError` 里两个 `Error` =
IPv4 `127.0.0.1` 与 IPv6 `::1` 各试一次，均被拒）。

> 历史成因：CHG-011 的验证是在新起的 `:3100`/`:8000` 实例上做的，
> 而改动前遗留的旧后端一直挂在 `:8001`（CHG-011 遗留项已提示「必须重启」，本次即收尾）。

**★ 排障陷阱（务必记住）：** 本机环境设有 `http_proxy=http://127.0.0.1:54793`，
`curl` 默认走代理并被拦成 **502**，把 `ECONNREFUSED` 伪装成「上游 502」。
**探测本机服务必须加 `--noproxy '*'`**，否则会被误导去查后端。

**验证证据：**
```text
# ① 端口口径统一：8000 独占监听，8001 已释放（仅剩 TIME_WAIT）
$ netstat -ano | grep -E ":800[01]\s+.*LISTENING"
  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       28112

# ② 直连后端
$ curl -s --noproxy '*' -o /dev/null -w "HTTP:%{http_code}\n" http://127.0.0.1:8000/openapi.json
HTTP:200

# ③ 经前端 BFF 登录（故意错口令）：401 = 转发链路已通
$ curl -s --noproxy '*' -X POST http://127.0.0.1:3000/api/auth/login \
    -H "Content-Type: application/json" -d '{"username":"huxiaodong","password":"__wrong_probe__"}'
{"detail":"用户名或密码错误"}
--> HTTP:401          # ← 修复前同一请求返回 502

# ④ 后端启动日志（无 AUTH_SECRET_KEY 缺失报错）
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Application startup complete.

# ⑤ 完整 E2E（前端 :3000 / 后端 :8000）
$ cd backend && python tests/verify_auth_e2e.py
  [PASS] /login 返回 200 — HTTP 200
  [PASS] 注册 e2ea77f18a 成功 — HTTP 200 {"ok":true,"user":{"id":"e2ea77f18a",...}}
  [PASS] 下发了 session Cookie / Cookie 标记 HttpOnly / Cookie 标记 SameSite
  [PASS] 响应体不含 token（令牌只在 httpOnly Cookie 里）
  [PASS] 代理 GET progress 返回 200 — HTTP 200 {"current_day":0,...}
  [PASS] 未登录访问 BFF 代理必须 401 — HTTP 401 {"detail":"未登录"}
  [PASS] A 读/改/删 B 的错题 → 404 ×3
  [PASS] 白名单外的 auth 路径被拒 — HTTP 404
  [PASS] 连续失败后出现 429 — [401, 401, 401, 401, 429, 429]
  [OK] BFF + 鉴权端到端验证全部通过

# ⑥ 测试数据已自动清理
$ python -m scripts.list_users
账号总数: 1        # 仅剩 huxiaodong，临时账号 e2ea77f18a / e2eb77f18a 已删除
```

**遗留/风险：**

- ⚠️ **前后端仍需各自手动启动**（后端 `backend/` 下 uvicorn、前端 `frontend/` 下 `npm run dev`），
  项目**没有一键启动脚本**，容易再出现「只起了一个服务」。
  → ✅ **已于 CHG-016 解决**：根目录新增 `start.bat`，双击即按同一端口口径（8000 / 3000）拉起前后端，
  并在启动前检查端口占用。
- ⚠️ 本次的 8000 后端是**会话内后台进程**，若被回收，需在终端自行执行：
  `cd backend && uvicorn app.main:app --reload`（默认即 8000）。
- `huxiaodong` 初始密码仍为迁移时明文传入的旧值，**尚未更换**（见 CHG-011 遗留项）。

---

### CHG-011 — 用户登录与多用户数据隔离：**落地实现**（方案 CHG-010 的 P0-P5）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 新增后端 12 个文件、前端 11 个文件、脚本 2 个、测试 3 个；改动后端 16 个、前端 5 个文件。**这是 CHG-010 方案的落地实现** |
| **动机** | 执行 `docs/plans/2026-09-11-user-auth-and-data-isolation-plan.md`（v2），实现用户登录与「每个用户独立 agent 学习资料」的数据隔离 |
| **改动** | 见下方分阶段清单 |

**新增文件**

```text
backend/
  app/models/user.py                      User ORM（id = 用户名，决策 A1）
  app/repositories/user_repository.py     用户数据访问
  app/services/security.py                PBKDF2 + HS256 自签令牌（零第三方依赖）
  app/services/auth_service.py            注册 / 登录 / 口令升级
  app/services/login_throttle.py          登录失败限流（进程内存）
  app/schemas/auth_schema.py              认证请求/响应模型
  app/core/deps.py                        ★ get_current_user（唯一身份来源）
  app/api/auth.py                         /api/auth/* 4 个端点 + /config
  scripts/rebuild_chunk_table.py          chunk 表重建（两条部分唯一索引）
  scripts/migrate_default_user.py         default → 真实账号归属迁移
  scripts/list_users.py                   查看账号（不显示口令哈希）
  scripts/set_password.py                 修改账号密码（交互式，避免留在命令行历史）
  tests/test_security.py                  安全原语单测（25 项）
  tests/test_user_isolation.py            ★ 多用户隔离回归（34 项）
  tests/verify_auth_e2e.py                BFF 鉴权端到端验证
  tests/verify_sse_streaming.py           SSE 真流式验证

frontend/
  app/lib/session.ts                      Cookie + JWT 验签（node:crypto，无新依赖）
  app/lib/dal.ts                          verifySession / getCurrentUser
  proxy.ts                                ★ Next16 Proxy，含 matcher 排除规则
  app/login/page.tsx                      登录页（Server Component 外壳）
  app/register/page.tsx                   注册页
  components/LoginForm.tsx                登录表单（客户端）
  app/api/auth/{login,register,logout,me,config}/route.ts
  app/api/proxy/[...path]/route.ts        ★ 统一 BFF 代理（含 SSE 透传）
  app/api/_lib/backend.ts                 白名单 + 上游 URL 拼装
  services/http.ts                        同源请求封装
```

**13 个风险点的修复对照（方案第三节 → 实现）**

| 编号 | 问题 | 实现 |
|---|---|---|
| L1 | 检索索引是全局单例，会跨用户复用 | `Retriever` 改为**按用户分桶**（每用户一份「公共 ∪ 私有」语料），缓存键 `user_id`，签名含 (公共卡版本, 私有卡版本, 该用户 review 版本) |
| L2 | `is_weak` 双语义混淆 | chunk 上的标记降级为**课程结构属性**；用户薄弱点以新增的 `ai_learning_review.is_weak` 为权威；检索结果取并集并标注 `weak_from` |
| L3 | ingest 端点无鉴权 | **端点下线**，仅保留 CLI |
| L4 | `user_id` 查询参数可伪造 | 删除 `api/plan.py`、`api/profile.py` 的全部 `user_id` 参数；28 处 service/repo 默认值改为**必填** |
| L5 | `save_quiz_result` 静默丢成绩 | 改为 upsert（无行则创建） |
| L6 | `complete_review` 透传默认值 | 改为强制传 `user.id` |
| L7 | 流式端点 Session 生命周期 | 两个流式端点改**同步 `def`** + **端点内完成全部查库**，生成器不接触任何 DB 对象；Agent 不再自建 `SessionLocal()` |
| L8 | **错题本按 ID 越权** | `get_by_id/update/delete` 全部加属主条件，他人资源返回 **404**；`list` 补传 `user_id` |
| L9 | 错题写入 `default` | `analyze`/`create` 由服务端强制写入 `user.id` |
| L10 | `ingest --rebuild` 抹用户数据 | 改为只删 `owner_user_id='__public__'` 的公共卡；不再为任何隐式用户写进度 |
| L11 | NULL 唯一约束失效 | 公共卡改用哨兵 `'__public__'`（NOT NULL）+ **两条部分唯一索引** |
| L12 | 新用户复习无人播种 | `ensure_user_seeded()` 播种 Day 1 进度行 + Day 1 复习卡，以 `users.seeded_at` 幂等 |
| L13 | 密钥校验不在启动时生效 | `app/main.py` 的 startup 显式调用 `validate_config()`，**缺密钥拒绝启动** |

**关键实现决策（与方案的偏差）**

1. **`secure` Cookie 派生自 `NODE_ENV` 会在内网 http 下失效**（方案 R10 的实证）。
   `next start` 下 `NODE_ENV=production` → `secure=true` → 浏览器不回传 Cookie，
   表现为「登录成功但跳转后仍未登录」，且**日志无任何报错**。
   因此新增 `SESSION_COOKIE_SECURE` 显式开关兜底（内网设 `false`）。
2. **复习播种限定 Day 1**（方案 §6.6 未限定）。若一次播种 Day1-4，
   新用户刚注册就会看到 16 条跨 4 天的到期复习，与「Day 1 才解锁」的教学节奏门控自相矛盾，
   也会让注入 prompt 的进度摘要谎报「有 16 项到期」。现改为只种 Day 1（3 张卡），到期日=明天。
3. **`/login` 不能用 `useSearchParams()`**：Next 16 静态预渲染要求在 Suspense 边界内，
   否则 `next build` 直接失败（missing-suspense-with-csr-bailout）。
   改为 **Server Component 解析 searchParams + 客户端表单组件**，并顺带做了开放重定向防护。
4. **`server-only` 包不引入**：方案 §8.3 已声明零新增依赖，因此去掉该 import，
   靠运行边界（`next/headers` 被客户端导入会立即报错）保证服务端执行。

**验证证据（实际输出）**

```text
① 后端全量测试：6 个套件，126 项断言，0 失败
   test_ai_learning_parser    exit=0  PASS=12  FAIL=0
   test_retriever             exit=0  PASS=13  FAIL=0
   test_quiz_progression      exit=0  PASS=21  FAIL=0
   test_lesson_service        exit=0  PASS=21  FAIL=0
   test_security              exit=0  PASS=25  FAIL=0
   test_user_isolation        exit=0  PASS=34  FAIL=0

② L11 唯一约束语义实测（公共卡哨兵 + 部分唯一索引）
   [PASS] 重复公共卡被拒绝（IntegrityError）
   [PASS] 不同用户可拥有同名 anchor 的私有卡
   [PASS] 同一用户重复 anchor 被拒绝
   owner 分布: [('__public__', 37)]，孤儿 review 行 0

③ ingest 幂等性：连续两次 ingest → chunk=37（公共 37）不变

④ L10 实测：--rebuild 前后
   前: progress=4 review=16 chunk=37
   后: progress=4 review=16 chunk=37（用户数据零丢失），孤儿 0

⑤ 历史数据迁移（真实库）
   ai_learning_progress 4 行 / ai_learning_review 16 行 / wrong_questions 3 行 / user_profiles 1 行
   回填 is_weak 10 行；残留 default 行 0
   迁移后：用户 ['huxiaodong']，chunk owner ['__public__']

⑥ 前端：node ./node_modules/typescript/bin/tsc --noEmit → 0 错误
   node ./node_modules/next/dist/bin/next build → ✓ Compiled successfully
     路由含 ƒ /api/auth/{login,register,logout,me,config}、ƒ /api/proxy/[...path]、
     ƒ /ai-learning、ƒ /login，并注册 ƒ Proxy (Middleware)
     （注：next build 在本沙箱下需放宽权限——它会 spawn 带管道 stdio 的子进程，
       在 workspace-write 下报 spawn EPERM，属 AGENTS.md 已记录的限制）

⑦ BFF 鉴权端到端（真实 http，前端 :3100 + 后端 :8000）：全部 PASS
   未登录 /ai-learning → 307 → /login?next=%2Fai-learning
   /login、/register → 200（matcher 排除生效，无重定向死循环）
   注册 → 200，Set-Cookie: session=…; HttpOnly; SameSite=lax，响应体不含 token
   带 Cookie 代理 GET progress → 200，新用户 max_unlocked_day=0、review_total=3
   未登录访问代理 → 401 且响应为 JSON（不是 HTML 登录页）
   白名单外路径 → 404（不会成为开放转发器）
   ★ A 读/改/删 B 的错题 → 全部 404；A 列表不含 B 记录；伪造 ?user_id= 无效
   登出 → 200，随后访问被拒 401
   登录失败 6 次 → [401,401,401,401,429,429]（限流生效）

⑧ SSE 真流式（含 BFF 透传）
   后端直连：首字节 1.27s / 总时长 1.81s / 分块 111 / [DONE]=True
   BFF 代理：首字节 1.16s / 总时长 1.82s / 分块 131 / [DONE]=True
   （代理未引入额外缓冲；判定依据是分块数而非首字节比例——
     LLM prefill 占大头时比例天然偏大，只看比例会误判）
```

**遗留/风险：**

- ⚠️ **`huxiaodong` 的初始密码是我在执行迁移时通过命令行明文传入的**（`--password` 参数），
  因此它出现在本次会话记录与命令行历史中，**应立即用
  `python -m scripts.set_password --username huxiaodong`（交互式、不回显）更换**。
  该脚本已做冒烟验证：改密后新口令可用、旧口令立即失效。
- **前端 :3000 与后端 :8001 是改动前启动的进程，必须重启**才能加载新代码与新配置。
  本次验证用的是新起的 :3100 / :8000 实例，未干扰既有进程。
  （→ 已于 **CHG-012** 收尾：端口统一为 **8000**，8001 残留进程已终止。此处 8001 为当时实况。）
- **无令牌吊销**：JWT 无状态，登出只删 Cookie，已泄露的 Bearer 在 7 天有效期内仍可用。
  最小补救方案是加 `token_version` 列（下一轮）。
- 登录限流是**进程内存**实现，多 worker 各自计数、重启即重置。
- 无找回密码、无邮箱验证、无刷新令牌、无多设备会话管理。
- 私有资料**只有 API，没有上传/编辑 UI**（对齐既有「不做笔记上传」决策）。
- `users.id = 用户名` ⇒ **用户名不可修改**（改名需级联五张业务表 + 私有卡 + 已签发令牌）。
- `frontend/.env.local` 现含明文 `AUTH_SECRET_KEY`（与后端同值）；`.env.example` 为占位符。
  若将来 `git init`，需把 `.env.local` 一并纳入忽略（`AGENTS.md` 已记录 `.env` 处理的待决问题）。

---

### CHG-010 — 用户登录与数据隔离：实施方案 v2 落档 + 审计出 13 个隔离风险点（L1-L13）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 新增 `docs/plans/2026-09-11-user-auth-and-data-isolation-plan.md`（v2，1402 行 / 58.9 KB）。**本条目为纯文档改动，不含任何代码变更**，运行时行为零变化。v2 为同日代码评审后的修订版 |
| **动机** | 用户需求：新增登录功能并实现「每个用户拥有独立的 agent 学习资料数据」，要求先出方案再动手。审计发现现有系统是**单用户假设**：`user_id` 只有字面量 `"default"` 一个取值，且来源不可信（含多处水平越权 IDOR） |
| **改动** | 仅新增方案文档；同时记录审计结论，供后续按 P0–P5 分阶段落地 |

**审计结论：现有数据表的隔离就绪度（这是本方案改动量可控的关键前提）**

| 表 | 含 `user_id` | 当前取值 | 判定 |
|---|---|---|---|
| `ai_learning_chunk` | ❌ 无 | —— | 🔴 全站一份，无所有权维度 |
| `ai_learning_progress` | ✅（`uq(user_id,day)`） | 恒定 `"default"` | 🟡 结构就绪，取值未分化 |
| `ai_learning_review` | ✅（`uq(user_id,chunk_id)`） | 恒定 `"default"` | 🟡 同上 |
| `wrong_questions` | ✅ | 恒定 `"default"` | 🟡 同上 |
| `user_profiles` | ✅（unique） | 恒定 `"default"` | 🟡 同上 |
| `study_plans` | ✅ | 恒定 `"default"` | 🟡 同上 |

> **五张表已预留 `user_id` 列**，故改造量集中在「去掉默认值 + 加鉴权 + 修检索层」，而非重构全部数据层。

**审计出的 13 个风险点（已写入方案第三节；L8–L13 为 v2 评审新增）：**

| 编号 | 严重度 | 问题 | 证据 |
|---|---|---|---|
| L1 | 🔴 最严重 | **检索索引是进程级全局单例**：`retriever._index` 以「全表 chunk 总行数」为唯一失效依据，无用户维度。一旦按用户过滤，B 的请求会命中 A 构建的索引 → **A 的私有资料被注入 B 的 prompt（跨用户数据外发）** | `services/retriever.py:198-238` |
| L2 | 🟠 | `ai_learning_chunk.is_weak` 是全局列，但**实际承载两套语义**：parser 标课程复习块（课程结构属性）+ ingest 按进度薄弱点标知识卡（用户态）。笼统「全改读 `review.is_weak`」会让 Due 列表排序变化 | `services/ai_learning_parser.py`、`scripts/ingest_ai_learning.py:118` |
| L3 | 🟠 | `POST /api/ai-learning/ingest` 无任何鉴权，任何人可触发全量重建；内部还硬编码 `upsert_progress(db, docs, "default")` | `api/ai_learning.py:249,283,285` |
| L4 | 🟠 | **水平越权（IDOR）**：`GET /api/plan/list?user_id=<他人>` 可读取他人数据；`user_id` 由请求参数决定 | `api/plan.py:68,81`、`api/profile.py:21,34` |
| L5 | 🟡 | `save_quiz_result` 在找不到 `(user_id,day)` 进度行时**静默 `return None` 不落库** → 新用户小测成绩丢失 | `repositories/ai_learning_repository.py:254-270` |
| L6 | 🟡 | `complete_review` 的 repository 层已有 `user_id` 过滤（✅ 正确），但 API 层透传的是默认值，修 L4 后收口 | `api/ai_learning.py:235-244` |
| L7 | 🟠 | **两个流式端点的 Session 生命周期处理不当**（v2 已重写机理）：`api/chat.py` 不接收 db，生成器**第一次迭代时**才开库，且生成器被 `iterate_in_threadpool` 包裹（执行线程与端点不一致）；初稿+评审的两处机理经实测**均不成立**（详见下方 v2 修订） | `api/chat.py:42-76`、`api/ai_learning.py:80-98`、`llm_service.py:52-76` |
| **L8** | 🔴 **未覆盖的最大越权面** | **错题本按数字主键读写完全没有属主条件**：`list_questions` 未把 `user_id` 传进 repo；`get_by_id/update/delete` 仅按主键 → 登录后可**读/改/删**任意用户错题。只加 `Depends(get_current_user)` 不够 | `api/review.py:37-42,55,82,92`、`wrong_question_repository.py:18-20,24,43` |
| **L9** | 🟠 | **多用户后错题静默写入 `default` 用户**：`review_service.analyze` 与 `_persist_wrong_answers` 都取 `user_id` 默认值 → A 的小测错题进 `default` 的错题本 | `review_service.py:28`、`ai_learning_service.py:475-492` |
| **L10** | 🟡 | **`ingest --rebuild` 会清掉所有人的数据**：`:326-330` 无 where 删除三张表；`upsert_progress`/`seed_reviews` 面向单一 `--user_id` | `scripts/ingest_ai_learning.py:326-330,333,338` |
| **L11** | 🟡 | **公共卡用 NULL 表示会让唯一约束失效**：SQLite UNIQUE 视 NULL 互异，`(NULL,day,anchor)` 可重复 → ingest 幂等被绕过 → 公共课重复入库 | SQLite 语义 + `ingest_ai_learning.py:122-131` |
| **L12** | 🟡 | **新用户复习队列无人播种**：`seed_reviews` 只服务 `default`；初稿 `_ensure_user_seeded` 只保证进度行 → 新用户 Due 列表长期为空 | `ingest_ai_learning.py:206-277` |
| **L13** | 🟡 | **`AUTH_SECRET_KEY` 校验写在 `config.py` 不会生效**：`validate_config()` 仅被根目录旧 Streamlit `app.py` 调用，`backend/app/main.py` 从不调用 → 仍会无密钥启动 | `app.py:6,58`、`app/core/config.py:50` |

**另发现一处既有断链（非本次引入，但阻塞多用户化）：**
`/api/chat` 的 `route_chat()` 签名里**没有 `db`**、`context` 里**没有 `user_id`**，
`AiLearningAgent` 只能自建 `SessionLocal()` 兜底，导致聊天模块的「大模型学习」问答**永远注入 `default` 用户的进度与薄弱点**。
证据：`api/chat.py:27-33`、`services/router_service.py:17-40`、`agents/ai_learning_agent.py:50-53`。
（已核对 `orchestrator.dispatch/dispatch_stream` 只做查表后原样下传 `context`，**该文件无需改动**。）

**方案的核心决策（用户已确认）：**

1. **平台课程共享 + 用户私有资料层**：Day1-4 课程知识卡是平台公共只读资产（`ai_learning_chunk.owner_user_id = '__public__'`，**哨兵值而非 NULL**，见决策 B），
   全站一份；用户态数据与用户自建资料按 `user_id` 严格隔离。
   检索可见性统一判据：`visible(user) = (owner_user_id IS NULL) OR (owner_user_id = user.id)`。
2. **Next.js BFF + httpOnly Cookie**：令牌只存 httpOnly Cookie（JS 不可读），
   由 `app/api/proxy/[...path]/route.ts` 转发为后端 Bearer 令牌；浏览器不再直连 FastAPI，
   CORS 退出关键路径。`proxy.ts` 只做乐观重定向。
3. **第三方依赖新增 0 个**：密码哈希用标准库 `hashlib.pbkdf2_hmac`（600k 迭代 + 常量时间比较），
   令牌用标准库 `hmac` 自签 HS256（白名单硬校验 `alg`、拒绝 `none`），保留四函数替换位。

**Next.js 16 关键差异（已核对 `frontend/node_modules/next/dist/docs/`，勿照搬旧习惯）：**

| 项 | 旧习惯 | Next.js 16 |
|---|---|---|
| 路由拦截 | `middleware.ts` | **`proxy.ts`**，导出 `export default async function proxy(req)` |
| `cookies()` | 同步 | **`await cookies()`** |
| 鉴权位置 | `layout.tsx` 内检查 | **靠近数据源**（DAL + React `cache()`）；layout 在 Partial Rendering 下不会每次重渲染 |

**两个容易低估的实施陷阱（已写入方案）：**

1. **唯一约束变更无法用 `sync_schema` 处理**。`scripts/sync_schema.py` 自述「仅支持补列……
   约束变更需要手工处理」。`uq(day,anchor)` → `uq(owner_user_id,day,anchor)` **必须重建表**，
   否则用户 A 建了某 anchor 后用户 B 无法建同名卡（只在多用户场景暴露，极易漏测）。
   方案给出了保留 `id` 的四步重建流程，确保 `ai_learning_review.chunk_id` 引用不断。
2. **执行顺序约束**：`ingest --rebuild` 会清空 ai_learning 三张表，
   故必须 **P2.1 重建 → 重新 ingest → P3 归属迁移**，否则会清掉刚迁移好的用户进度。

**验证证据（文档类改动，验证其结构与落点而非运行时行为）：**
```text
文件编码检查：首 3 字节 = 35,32,231（"#" + 中文，无 BOM），UTF-8 解码正常
文档规模：741 行 / 41,943 字符
章节完整性：13 个一级章节（一~十三）、7 个风险点（L1-L7）、6 个阶段（P0-P5）齐备
代码引用核对：API 端点、service 方法、行号、前端文件路径均逐条 read/grep 核对
  · api/ai_learning.py 8 个端点、USER_ID 常量位置：已核对
  · api/plan.py:66-70 与 api/profile.py 的 user_id 查询参数：已核对
  · ai_learning_chunk uq(day,anchor)：已核对 models/ai_learning.py:34-36
  · retriever 全局单例与 _loaded_count 失效机制：已核对 services/retriever.py:198-238
  · llm_service.chat_completion_stream 为惰性生成器（首个 yield 前已发阻塞请求）：已核对
  · orchestrator.dispatch 原样下传 context（故无需改动）：已核对
  · models/__init__.py 为模型注册唯一入口（main.py:11 / sync_schema.py:30 均依赖）：已核对
未执行：方案尚未落地，10.1-10.6 的运行时验证命令均待实施阶段执行并回填
```

**遗留/风险：**
- **本条目只有方案，没有任何代码改动**，L1-L7 全部**仍然存在**；落地前系统仍是单用户、且 `?user_id=` 越权可读。
- 方案含 4 个待评审的开放问题（注册开放策略 / `default` 归属账号名 / 是否加登录限流 / CHG 登记粒度），见方案 11.3。
- 已明确本轮不做：OAuth、找回密码、刷新令牌、RBAC、私有资料上传 UI。
- 自研令牌实现存在细节漏洞风险（`alg` 混淆、时序侧信道），方案以白名单 + `compare_digest` + 专项单测缓解，并保留换库替换位。
- 方案预估约 13.5 人日（含余量 15–18 人日），落地后须按方案第十三节回填实测偏差。

**v2 修订（同日）：初稿经逐行对照现码评审后重写**

初稿经代码评审，发现 **3 处按原稿落地会直接出错**、**2 处会打坏现有流式功能**，另有 9 处事实/表述问题。
v2 已全部修订，并新增 **L8–L13** 六个此前未覆盖的风险点。方案第十四节给出逐条对照表。

**必须改（会直接出错或漏真实越权面）：**

| # | 问题 | 修订 |
|---|---|---|
| 1 | **公共卡用 NULL 表示会让唯一约束失效**：SQLite 的 UNIQUE **把 NULL 视为互不相同**，`(NULL, day, anchor)` 可多行共存 → 唯一约束对公共卡完全失效 → ingest 幂等被绕过（`ingest_ai_learning.py:122-131` 按 `(day, anchor)` 查重）→ **公共课重复入库**。表重建流程写得再清楚也救不回错误的约束语义 | 新增**决策 B**：改用哨兵 `'__public__'`（NOT NULL）+ 两条部分唯一索引；并加「连续 ingest 两次公共卡数量不变」的幂等实测 |
| 2 | **用户主键类型自相矛盾**：初稿 §5.1 写 `users.id` 是 int PK，§6.3 又写 `user.id` 是 `String(50)` 且要与业务表对齐，JWT 载荷是 `sub: user_id`——迁移脚本、`owner_user_id`、token 会全部对不上 | 新增**决策 A**：采用 **A1「用户名即身份」**（`users.id = username`，`String(50)`），与五张表零摩擦；明确**禁止** int PK + 到处 `str()` 的混合模型 |
| 3 | **错题本才是最大的 IDOR 漏网，初稿完全没写**：`api/review.py` 真实接口是 `/api/review/questions` 的 RESTful CRUD（不是初稿写的 `/api/review/list`）。`list_questions`（`:37-42`）**没把 `user_id` 传进 repo**；`get_by_id/update/delete`（`wrong_question_repository.py:18-20`）**只按数字主键，无属主条件** → 登录后仍可**读/改/删**任意用户的错题。**只加 `Depends(get_current_user)` 不够** | 新增 **L8/L9**，`get_by_id/update/delete` 加属主条件、他人资源 **404（非 403）**；§10.3 加 404 验收；§10.4 加用例 5 |
| 4 | **`ingest --rebuild` 会清掉所有人的数据**：`:326-330` 无 where 删除三张表，且 `upsert_progress`/`seed_reviews` 面向单一 `--user_id`；而初稿 §10.1 仍把它当 P2 标准步骤（危险建议） | 新增 **L10**：`--rebuild` 只重建公共卡，禁止删除用户维度数据；§10.1 修正执行顺序为「重建 → ingest 改造 → 重新 ingest → P3 迁移」 |
| 5 | **L7 的修法会把聊天流式打坏** | **L7 整节重写**（见下） |

**L7 的核实结论（采纳评审结论，但修正其机理）**：评审的两点机制在本项目依赖版本下**均不成立**，
但**结论（Session 不应跨越流式响应）正确**，故采纳结论、修正理由——

- 评审称「`get_db` 会在端点 `return` 时关闭 → Session is closed」：实测 FastAPI **0.136.3** `routing.py`
  明确注释 *"The stack outlives the streaming response"*，依赖清理发生在**流结束之后**，故不成立。
  **真正的问题是跨线程**：`api/chat.py` 的生成器被 `iterate_in_threadpool` 包裹，
  其执行线程与端点/事件循环不一致，而 SQLAlchemy `Session` **不保证跨线程安全**。
- 评审称「async 端点一定堵死事件循环」：实测 `starlette/responses.py`（**1.3.0**）对**同步**迭代器
  一律 `self.body_iterator = iterate_in_threadpool(content)`，`next()` 在 threadpool 执行，故不成立。
  初稿该论断已作废。
- 附带确认：**`api/ai_learning.py:80-98` 现状本身是安全的**（端点内查库 + `finally: db.close()` 后才返回流），
  初稿要求的「改用 `Depends(get_db)`」反而会把它改坏——已写入 §3 L7 的风险表。
- 正确修法统一为：**同步 `def` 端点内完成全部查库 → 生成器只做 LLM 流式输出、不接触任何 DB 对象**。

**重要修订：**

| # | 问题 | 修订 |
|---|---|---|
| 6 | `AUTH_SECRET_KEY` 写进 `config.py` 的 `validate_config()` **不会在 FastAPI 启动生效**——该函数仅被根目录旧 Streamlit `app.py:6,58` 调用，`backend/app/main.py` 从不调用它 | 新增 **L13**：改为在 `main.py` startup 显式校验并**拒绝启动** |
| 7 | 阶段顺序保证不了「每阶段可运行」（P0 必填密钥致部署起不来；P1 鉴权而 P4 才改前端 → 中间 UI 全 401；测试更新放 P5 但 P1 后即挂） | 新增**决策 D**：密钥随 P0 同批进 `.env`；**P1 与 P4 同一发布窗口**；**测试改写并进 P1**。已核实测试影响面：5 个测试**仅 1 个走 HTTP**（`verify_ai_learning_api.py`），其余 4 个直接调 service/repository |
| 8 | 「公共桶 + 用户桶」两套 BM25 **不能直接比分**（`idf` 相对各自语料计算，raw 分数不可比，会让公共卡与私有卡系统性偏斜） | **作废**该设计，§3 L1 改为**每用户一份索引 = 公共 ∪ 私有**，缓存键 `user_id`，签名 `(public_sig, private_sig)` |
| 9 | 前端会话模型是**两套模板揉在一起**（既说 Cookie 放后端 JWT，又照抄官方 `encrypt/decrypt`（jose 另签一层）；还说「滑动续期」但只有固定 `maxAge`） | §8.3 重写：Cookie **只存后端 JWT**、前端用**内置 WebCrypto 验签**、**不引 `jose`/`server-only`**、**本轮不做滑动续期**、**只有后端能签发** |
| 10 | `proxy.ts` **没有 matcher** → 会拦所有请求（含 `/login`），**登录页重定向死循环** | 新增 §8.4：给出 matcher 排除规则；并明确 **`/api/proxy/*` 不在 proxy 里 302，由 BFF 回 401**（否则 fetch/SSE 收到 HTML 登录页） |
| 11 | 登录入口重复（Server Action + Route Handler 两条写 Cookie 路径） | 新增**决策 C**：**只保留 Route Handler**，删除 `app/actions/auth.ts` |
| 12 | 审计清单多处接口对错 | 修正：`POST /api/profile` → 实为 **`PUT /api/profile/`**；`/api/review/list` 不存在 → 实为 **`/api/review/questions`**；ai-learning 实为 **10 个**端点（非 8）；鉴权范围补充 `/chat`、`/review`、`/material`、首页 `redirect("/chat")`。<br>**另更正初稿自身的一处错误**：§5.4 称「请求体含 `user_id`」是**反的**——`PlanGenerateRequest`/`ProfileUpdate`/`ChatRequest`/`WrongQuestionCreate` **都不含** `user_id`，它只出现在**响应**模型里 |
| 13 | 新用户复习队列**谁播种**没说清（初稿只保证 Day 1 进度行） | 新增 **L12** + §6.6：明确按公共 `knowledge` + 课程 `review` 卡播种 review 行 |
| 14 | 文首「依赖 0」会被前端实现打破（照抄官方示例需加 `jose`/`server-only`） | §8.3 明确不引这两个包；文首声明保持一致 |

**次要修订：** §10.6 判据修正（初稿 `grep '"default"'` 因 ORM 列默认值**永不可能通过**，改为两条针对调用路径的精确 grep）；
**L2 重写**（`chunk.is_weak` 实为**两套语义**：parser 标课程复习块 + ingest 标用户薄弱点，不能笼统全改读 `review.is_weak`，否则 Due 排序变化）；
§8.5 新增 BFF 转发路径映射表（漏 `/api` 前缀会整批 404）+ 白名单；§6.7 新增登录限流（600k PBKDF2 × 无限尝试 = 可爆破 + DoS）；
§11.2 补「无令牌吊销」遗留项；§10.6 加「代理层不 log Authorization」。

**新增两个需拍板项（P2 前置阻塞）：** **Q5 用户主键策略**（决策 A）、**Q6 公共卡唯一约束策略**（决策 B）。
两条均为数据模型层的不可逆决定，定了之后迁移脚本、`owner_user_id`、token `sub`、索引定义才能一次写对。

**修订后工作量：** 约 14.5 人日（含余量 16–19 人日），较初稿 13.5 增加，主要来自 L8/L9 越权修复、ingest 改造与测试改写。

**验证证据（文档类改动）：**
```text
文件编码：UTF-8 无 BOM（首3字节 35,32,231）
文档规模：方案 1402 行 / 58,868 字符；CHANGELOG 1110 行
章节完整性：方案含 14 个一级章节（一~十四）、13 个风险点（L1-L13）、6 个阶段（P0-P5）、6 个待拍板决策（A/B/C/D + Q5/Q6）
评审意见核实：14 项"必须先改/重要" + 6 项"次要" + 4 项开放问题，全部逐条读源码核对
框架行为核实（推翻评审两处机理、确认结论）：
  · fastapi 0.136.3  fastapi/routing.py → "The stack outlives the streaming response"
  · starlette 1.3.0  starlette/responses.py → 同步迭代器一律 iterate_in_threadpool
代码事实核对：
  · api/review.py 5 个 questions 接口 + analyze：已核对（L8/L9）
  · wrong_question_repository.py:18-20 get_by_id 无属主条件：已核对
  · plan_schema.py:20-27 / profile_schema.py:10-22 / chat_schema.py:34-40 / review_schema.py:10,26 均无 user_id：已核对
  · profile.py:31 为 PUT 而非 POST：已核对
  · ai_learning.py 端点计数 = 10：已核对
  · app.py:6,58 是 validate_config 的唯一调用方：已核对（grep 全仓仅 3 处定义/调用）
  · ingest_ai_learning.py:326-330 无 where 删除：已核对
  · tests/ 仅 verify_ai_learning_api.py 用 TestClient：已核对
未执行：方案仍未落地，L1–L13 全部依然存在；§10 运行时验证命令待实施阶段执行
```

---

### CHG-009 — 「向教练提问」改为左侧常驻栏：双滚动轴布局 + 侧栏可收起

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 重写 `frontend/components/ai-learning/{AiLearningBoard,AskPanel}.tsx`；无后端改动 |
| **动机** | 用户反馈：原来「向教练提问」面板**嵌在正文里**（位于路线表上方），正文一往下滑就看不见输入框；而看板正文很长（实测内容高 7563px，视口仅 950px），滑到中后段遇到问题时无法就地提问，必须先滚回顶部。用户要求把提问入口改为**左侧悬浮/固定展示**，并授权自行设计页面 |
| **改动** | 外层改 `flex h-screen overflow-hidden`；左侧栏固定且常驻，内部「导航区（固定）+ 提问区（占满剩余高度、内部独立滚动）」；正文 `main` 独立 `overflow-y-auto`；侧栏支持收起为 48px 图标条 |

**布局设计（双滚动轴）：**

```text
┌──────────────┬─────────────────────────────┐
│ aside 300px  │ main（overflow-y-auto）      │
│ ┌──────────┐ │  ┌───────────────────────┐  │
│ │导航区     │ │  │ ProgressCard          │  │
│ │(shrink-0)│ │  ├───────────────────────┤  │
│ ├──────────┤ │  │ LessonPanel           │  │
│ │AskPanel  │ │  ├───────────────────────┤  │
│ │flex-1    │ │  │ QuizPanel             │  │
│ │min-h-0   │ │  ├───────────────────────┤  │
│ │ 输入区   │ │  │ ReviewDueList         │  │
│ │ (固定)   │ │  ├───────────────────────┤  │
│ │ ├────────┤ │  │ OutlineTable          │  │
│ │ │问答区   │ │  └───────────────────────┘  │
│ │ │唯一滚动 │ │        ↑ 只有这条轴会滚     │
│ │ └────────┤ │                             │
│ └──────────┘ │                             │
└──────────────┴─────────────────────────────┘
   ↑ 高度 = 视口，永不滚动
```

**关键设计/取舍：**

1. **用 flex 高度分配而非 `position: sticky`/`fixed`**。`h-screen overflow-hidden` 外层 +
   左右各一条 `overflow-y-auto`，是纯 CSS 方案：不需要 `fixed` 定位、不受页面滚动影响、
   也不会出现「sticky 的父容器被滚出视口就失效」的经典坑。
   代价是**根容器不能有页面级滚动**，页面结构改成「看板自己管滚动」。
2. **提问面板内部再分三层：输入区/快捷问题 `shrink-0`（永不滚动）+ 问答区 `flex-1 min-h-0 overflow-y-auto`**。
   长回答（含 Markdown 表格/代码块）只在问答区内部滚动，不会把左侧栏撑高、更不会顶着输入框跑掉。
   `min-h-0` 必须写——flex 子项默认 `min-height:auto`，不加就无法收缩，滚动轴不会生效。
3. **回答到达后滚回**：用 `scrollRef.current.scrollTop = 0`，
   **不用 `scrollIntoView`**——后者会把外层也纳入滚动计算，在 `overflow-hidden` 布局下会把侧栏导航裁掉。
4. **提问记录用 `asked` 状态而非受控 input**：原实现清空 input 后「问：」那一行会跟着消失；
   改为提交时把问题存进 `asked`，input 只作为草稿。
5. **回答改用 `MarkdownView` 渲染**：与学习内容面板同一套渲染器，回答里的列表/代码块/表格能正常显示。
   注意**没有**给 `MarkdownView` 传 `className="text-xs"`——同组工具类层叠会吃掉字号，去了反而正常（13px）。
6. **正文顺序调整**：提问移出正文后，正文变为
   `ProgressCard → LessonPanel → QuizPanel → ReviewDueList → OutlineTable`（阅读/练习居中，路线表收尾）。
7. **侧栏可收起**：`coachOpen` 状态控制 300px ↔ 48px（`transition-[width]`），
   收起时只留 `»`（展开）、`💬`（对话）、`📝`（错题本）三个图标，把宽度还给正文。

**验证证据（真实浏览器，agent-browser + HeadlessChrome）：**

```text
# ① 布局度量（window.innerWidth 视口，910/950 级）
初始状态
  asideW = 300      asideH = 950（= 视口高）
  bodyScrollable = false          ← 外层无页面滚动
  mainScrollHeight = 7563 / mainClientHeight = 950   ← 正文独立可滚

# ② 正文滚到底（scrollTop = 6613，即 25 天路线表位置）
  asideTop = 0      asideBottom = 950   ← 侧栏纹丝不动
  askInputVisible = true                ← 提问输入框仍可见（核心验收项）

# ③ 收起 / 展开
  收起 → asideW = 48，文本 = "» | 💬 | 📝"
  展开 → asideW = 300

# ④ 提问链路（点快捷键「什么是 HNSW？和 IVF 什么区别」）
  等待 ~85s → 返回真实回答 + 命中来源 4 条（注入 8704 字符）
  问答区内部滚动轴：scrollHeight 2227 / clientHeight 238 → 可滚

# ⑤ 静态验证
$ cd frontend && node ./node_modules/typescript/bin/tsc --noEmit   → TSC_EXIT=0
$ node ./node_modules/next/dist/bin/next build
  ✓ Compiled successfully in 9.0s
  ✓ Finished TypeScript in 4.3s
  ✓ Generating static pages (7/7)
  Route (app) 含 ○ /ai-learning（无回归）
$ node scripts/test-markdown-blocks.mjs → ✅ 全部通过（真实笔记全量校验）

# ⑥ 后端回归（本次未改后端，确认无连带影响）
$ cd backend && python tests/test_quiz_progression.py → ✅ 全部通过（24/24）
$ cd backend && python tests/test_lesson_service.py   → ✅ 全部通过（22/22）
```

**实施中踩到的 3 个环境坑（非代码问题，记录备查）：**

| # | 现象 | 原因 / 处理 |
|---|---|---|
| 1 | `scrollIntoView` 把侧栏导航滚没了 | 改为直接设 `scrollRef.current.scrollTop = 0`（见设计点 3） |
| 2 | 浏览器验收时页面 `Failed to fetch` | 本机 `http_proxy=http://127.0.0.1:55815` 拦了 loopback 请求；且 `(cmd &)` 起的 uvicorn 随外层 shell 结束被回收。改用后台任务方式起后端，`curl --noproxy '*'` 确认 200 后再验收 |
| 3 | agent-browser 跨命令丢失会话（`open` 后下一条命令找不到 DOM） | 改为**一条命令内**完成 `set viewport` → `open` → `sleep` → `eval` → `screenshot` |
| 4 | `npm` / `npx` 报 `wsl.exe` 被安全策略拦截 | 本机 npm 走 shim 间接触发 wsl；改为**直接用 node 调本地二进制**：`node ./node_modules/typescript/bin/tsc`、`node ./node_modules/next/dist/bin/next build`、`node scripts/test-markdown-blocks.mjs` |

**遗留/风险：**

- **根容器不再整页滚动**（`h-screen overflow-hidden`）。这是有意为之，但若将来在
  `/ai-learning` 下新增需要页面级滚动的区域（如全屏弹层），需自行处理滚动容器，
  不能依赖 body 滚动（已写入 `AGENTS.md` 架构约束第 6 条）。
- 侧栏宽度固定 300px（`2xl` 起 340px），**未做自适应折行**。窄屏（<768px）下正文可用宽度偏小，
  此时可收起侧栏（48px）临时让位；若要真正适配移动端需另做一版上下布局。
- 提问为**单轮**：新问题覆盖旧问答，不保留历史（与聊天页 `/chat` 的多轮会话不同）。
  这是看板内「就地查漏」的定位，不是完整对话；如需多轮请走 `/chat`。
- 提问请求耗时实测约 85s（Day 4 命中 4 条、注入 8704 字符 + 思考模式），
  期间按钮显示「检索中」且输入框禁用，**无流式中途回显**。若体感慢，参考 CHG-003 遗留项下调 `AI_LEARNING_TOP_K`。
- 布局改动**未经真人点击验收**（自动化已覆盖布局度量、收起展开、提问链路），观感细节仍需用户确认。

### CHG-008 — 补齐「学」的入口：新增学习内容接口 + 前端阅读面板（含自研 Markdown 渲染）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 改 `backend/app/repositories/ai_learning_repository.py`、`services/ai_learning_service.py`、`schemas/ai_learning_schema.py`、`api/ai_learning.py`、`frontend/types/aiLearning.ts`、`frontend/services/aiLearningService.ts`、`frontend/components/ai-learning/{QuizPanel,AiLearningBoard}.tsx`、`frontend/package.json`；新增 `backend/tests/test_lesson_service.py`、`frontend/components/ai-learning/{LessonPanel,MarkdownView,markdownBlocks}.tsx/ts`、`frontend/scripts/test-markdown-blocks.mjs` |
| **动机** | 用户反馈：大模型学习模块**只有小测没有学习材料**——例如 Day 4 只显示 3 道练习题，看不到「Embedding 与向量检索」的知识点正文。P0-P3 把笔记切成了 37 张知识卡入库，但**只服务于检索问答（注入 prompt）**，从没有任何接口把它读出来给人看，前端自然无处展示 |
| **改动** | 新增 `GET /api/ai-learning/lesson`；前端新增学习面板（知识点手风琴）与零依赖 Markdown 渲染器 |

**现状盘点（Day 4 实例，数据早已入库、只差出口）：**

| 内容块 | 实例 | 字数 |
|---|---|---|
| `review` | Day 3 速查卡（30 秒自检） | 215 |
| `knowledge` ×3 | Embedding / 向量检索原理 / 向量库选型 | 4089 + 3336 + 3369 |
| `exercise` | 亲手实现语义检索（含 Java TODO 骨架） | 1426 |
| `strategy` | 三档判分后的下一步安排 | 174 |

**关键设计：**

1. **不做新数据源，只加读取出口**。`seq` 字段恰好就是笔记的文档顺序
   （`review(1) → knowledge(2..4) → exercise(5) → question(6..8) → strategy(900)`），
   因此 `ORDER BY seq` 直接得到正确的阅读顺序，**不需要额外维护排序规则**。
   只排除 `question`（走 `/quiz`）与 `route`（走 `/outline`），两者各有独立入口。
2. **缺省 day 与 `/quiz` 同口径**：都调 `get_current_quiz_day()`，
   保证「学」和「练」默认落在同一天，不会一个指向 Day 3、一个指向 Day 4。
3. **`prev_day` / `next_day` 只指向有内容的天**（由 `list_lesson_days()` 求得），
   而非简单的 ±1，避免翻到空白的 Day 5+。
4. **自研 Markdown 渲染，不引依赖**。项目此前零第三方运行时依赖；笔记用到的语法子集是封闭的
   （标题 / 粗体 / 行内码 / 链接 / 围栏代码块 / 表格 / 引用 / 有序无序列表 / 分隔线）。
   采用**逐行解析成 React 元素、不使用 `dangerouslySetInnerHTML`**，
   笔记正文里的任意 HTML 会被自动转义，**无 XSS 面**。
5. **解析与渲染分离**：`markdownBlocks.ts` 是纯函数（无 React 依赖），
   因此可以被 Node 脚本直接测试；`MarkdownView.tsx` 只负责渲染。
   这是本次能对解析器写测试的前提。
6. **手风琴默认展开策略**：`review` 与 `strategy` 很短，直接展开；
   知识点只展开第一个。单 Day 正文 1.2 万字，全量展开会把看板撑成一条长河。

**实施中发现并修复的 1 个真实 bug：**

`markdownBlocks.ts` 的列表分支把「缩进续行」并入上一条时，会**吞掉列表内嵌套的代码围栏**。
`ai-learning-day01.md` 第 317/321 行有一个 3 空格缩进的 ```` ```bash ```` 块，
导致该文件解析出的代码块数量为 10 而非 11。
→ 修法：缩进行的续行归并增加例外，`^(` ``` `|#{1,6}\s)` 开头时交出控制权给顶层块解析。
**这个 bug 是被测试抓出来的，不是靠人眼**（见下）。

**验证证据：**

```text
# ① 后端服务层测试（数据库副本，不碰真实库、不需 API Key）
$ cd backend && python tests/test_lesson_service.py
PASS | 缺省 day == 小测缺省 day: 4 (期望 4)
      内容块顺序 = ['review', 'knowledge', 'knowledge', 'knowledge', 'exercise', 'strategy']
PASS | 顺序单调不减（即文档顺序）: True      PASS | 不含小测/路线块: True
PASS | 总字数 == 各块之和: 12609 (期望 12609)   PASS | 知识点块带 sub_types: True
PASS | Day 1 无 prev: None / Day 1 next 为 2: 2 / Day 4 prev 为 3: 3
PASS | Day 1~4 均有内容 ×4      PASS | Day 10/25 无内容: None ×2
PASS | Day 1~4 status 与 /progress 一致 ×4
✅ 全部通过（22/22）

# ② Markdown 解析器测试（真实笔记全量校验，无测试框架、纯 Node）
$ cd frontend && npm run test:markdown
--- 语法用例 13 项：标题/代码块/表格/无序列表/有序列表/缩进续行/引用/分隔线/
    段落保留换行/段落遇新块断开/空输入/undefined 输入/裸文本 ---  全部 PASS
--- 真实笔记（docs/ai-learning/*.md）---
PASS | 2026-08-31.md        标题 4 条一致 · 表格一致 · 代码块一致 · 无未解析标记
PASS | ai-learning-day01.md 标题 27 条一致 · 表格一致 · 代码块一致 · 无未解析标记
PASS | ai-learning-day02.md 标题 25 条一致 · 表格一致 · 代码块一致 · 无未解析标记
PASS | ai-learning-day03.md 标题 28 条一致 · 表格一致 · 代码块一致 · 无未解析标记
PASS | ai-learning-day04.md 标题 25 条一致 · 表格一致 · 代码块一致 · 无未解析标记
✅ 全部通过
  （修复上述 bug 前，day01 的「代码块数量一致」为 FAIL：实际 10 / 期望 11）

# ③ 真实 HTTP（临时起 uvicorn :8011，仅 GET，不改数据）
GET /api/ai-learning/lesson        → 200 | day=4 | topic=Embedding 与向量检索基础
                                     stage=RAG | difficulty=★★☆ | prev/next=3/None
                                     knowledge_count=3 | total_chars=12609 | 6 个块
                                       [review] 复习衔接 215字
                                       [knowledge] 知识点 4089字 sub=[concept,scenario,interview]
                                       [knowledge] 知识点 3336字 sub=[concept,scenario,interview]
                                       [knowledge] 知识点 3369字 sub=[concept,scenario,interview]
                                       [exercise] 动手练习 1426字 sub=[tool]
                                       [strategy] 学习策略 174字
GET /api/ai-learning/lesson?day=1  → 200 | day=1 | prev/next=None/2 | 块=[knowledge×3, exercise, strategy]
GET /api/ai-learning/lesson?day=10 → 404 | Day 10 暂无学习内容（笔记未覆盖该 Day）
GET /api/ai-learning/lesson?day=26 → 422（Query 的 ge/le 校验生效）
from app.main import app           → routes = 28（原 27）

# ④ 前端
$ npx tsc --noEmit                 → TSC_EXIT=0
$ npm run build                    → ✓ Compiled successfully
                                     ✓ Finished TypeScript in 5.9s
                                     ✓ Generating static pages (7/7)
                                     Route (app) 含 ○ /ai-learning（无回归）

# ⑤ 回归（未受影响）
$ cd backend && python tests/test_ai_learning_parser.py  → 12/12 通过
$ cd backend && python tests/test_retriever.py           → 13/13 通过
$ cd backend && python tests/test_quiz_progression.py     → 24/24 通过（CHG-007）
```

**遗留/风险：**

- **Markdown 语法覆盖是有边界的**：未支持嵌套列表、任务清单（`- [ ]`）、图片、脚注，
  以及行内粗体嵌套（`**a __b__**`）。遇到不支持的语法会**按普通段落原样输出、不丢内容**，
  由 `frontend/scripts/test-markdown-blocks.mjs` 的真实笔记校验兜底。
  若要扩展语法，优先补测试用例再改解析器。
- **`stage` / `difficulty` 部分天为空**（Day 2、Day 3）：25 天路线表只有 Day 1 有，
  解析出的行不完整（CHG-001 已登记的遗留项）。前端对空值不渲染徽章，不影响阅读。
- 学习面板与**门控上限解耦**：`prev_day`/`next_day` 按「有内容的天」走，
  因此能翻到门控上限之内的任何一天；门控只限制上游教练的讲授范围（prompt 层），
  不阻止学习者回看已完成的天。这是有意为之（回看是复习行为，不是超前学习）。
- 知识点正文约 1.2 万字/天，前端一次全量取回（无分页）。
  当前 4 天规模无问题；Day 数增长后若首屏变慢，可改为按块懒加载。

### CHG-007 — 修复小测「Day 3 通过后不进入 Day 4」（取题按复习选天 + 缺少推进逻辑）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 改 `backend/app/services/ai_learning_service.py`、`repositories/ai_learning_repository.py`、`schemas/ai_learning_schema.py`、`api/ai_learning.py`、`frontend/types/aiLearning.ts`、`frontend/components/ai-learning/QuizPanel.tsx`、`AiLearningBoard.tsx`；新增 `backend/tests/test_quiz_progression.py` |
| **动机** | 用户报告：在前端做完 Day 3 小测、提交通过后**没有出现 Day 4 的题目**，退出重进仍是 Day 3，永远停在同一天 |
| **改动** | 取题改为「进度驱动」；满分通过后返回可推进的下一 Day；前端支持一键进入下一日与切换 Day |

**根因（两处缺陷叠加，缺一不可）：**

1. **取题天数选错了维度**。`get_quiz(day=None)` 原先取「第一条到期复习」所在的天
   （旧 `service.py:221-227`）。Day 3 有 2 张 `is_weak=True` 的卡（chunk 19/20，due 2026-09-01）
   在到期列表里排最前，于是**永远选中 Day 3**——取题与学习进度完全解耦。
   实测该天与「Day 3 是否通过」无关，退出重进必然还是 Day 3。
2. **根本不存在「通过 → 进入下一 Day」的写路径**。提交只写 `quiz_score/quiz_total/quiz_taken`
   （`repository.py:176-192`），既不标记该天通过，也不影响下一次取题；
   `max_unlocked_day` 由笔记的 `study_date` 推导而来，是**静态播种值**，运行时从不变化。

笔记的规则本身是明确的（Day 3《学习策略说明》：「**3 题全对**：Agent 架构已掌握，下次进入 RAG 阶段（Day 4）」），
数据库现状也证实用户已满足条件：`ai_learning_progress` Day 3 `quiz_score=3.0 / quiz_total=3 / quiz_taken=1`，
Day 4 有 3 道题（chunk 34-36）且从未作答。**即：数据早就够推进到 Day 4，只是没有任何代码去读这个事实。**

**修复设计：**

| 层 | 改动 |
|---|---|
| `ai_learning_repository.py` | 新增 `list_question_days()`（有题目的天）、`list_passed_quiz_days()`（`quiz_score >= quiz_total` 的天，即满分通过） |
| `ai_learning_service.py` | 新增 `get_current_quiz_day()`：① 有通过记录 → `max(已通过天) + 1`；② 无任何通过记录 → 回退到已解锁的最大天数（无进度则为第一天）；③ 算出的天没有题目（笔记只到 Day N）→ 回退到「最后一天有题的天」并置 `all_done=True`。`get_quiz()` 缺省改用它；新增 `_resolve_next_day()`，在成绩落库后算出 `next_day` |
| `ai_learning_schema.py` | `QuizResponse` 增 `all_done`；`QuizSubmitResponse` 增 `next_day` |
| `QuizPanel.tsx` | 提交后若 `next_day` 非空，显示「满分通过 · 进入 Day N →」按钮直接加载下一日；`all_done` 时展示完成提示；表头新增 Day 切换器（1 ~ 门控上限），以便回头重练旧 Day |
| `AiLearningBoard.tsx` | 小测提交成功后刷新看板（使路线表里的成绩随之更新） |

**关键取舍：** 通过判据用**满分**（`score >= total`）而非「60% 及格」，严格的依据是笔记《学习策略说明》三档规则（全对→下一日 / 2 题→原地 / ≤1 题→重讲）。同一条规则已被既有 `_next_action()` 与 `_reschedule_after_quiz()` 采用，本次只是让「取题天数」也遵守它。

**验证证据（修复前已复现，全部为真实输出）：**

```text
# ① 修复前：真实 HTTP 取题（Backend 8001）
GET /api/ai-learning/quiz            → day=3（无论 Day 3 是否已通过，永远 3）
                                        review/due 首项 = chunk 19「复习 2：上下文管理三策略（Day 2 内容）」
                                        is_weak=1, due=2026-09-01 → 排序后置顶

# ② 隔离回归测试（数据库副本 + LLM 打桩，不触碰 exam_agent.db、不需要 API Key）
$ cd backend && python tests/test_quiz_progression.py
--- 1. 用户实际状态：Day 3 已满分通过 → 应指向 Day 4 ---
PASS | 当前应练习天: (4, False)      PASS | 取题默认天: 4      PASS | Day 4 题目数: 3
PASS | all_done: False               PASS | 显式指定 day=3 仍可用: 3
--- 2. 已作答但未满分（2/3）不算通过 ---        PASS ×2
--- 3. 无任何通过记录时：回退到已解锁的最大天数，不退回 Day 1 ---  PASS
--- 4. Day 3 满分通过：next_day 应为 4 ---
PASS | 得分: 3.0   PASS | judged: 3   PASS | next_day: 4
PASS | 通过后当前应练习天: (4, False)   PASS | 再次取题已到 Day 4: 4
--- 5. 未满分判分不推进（Day 4 答错一题）---
PASS | 得分: 2.0   PASS | 未满分 next_day: None   PASS | 仍停留在 Day 4: 4
--- 6. Day 4 满分通过：Day 5 无题目 → all_done ---
PASS | 得分: 3.0   PASS | 无下一日 next_day: None
PASS | 当前天回退到最后有题的天: (4, True)   PASS | 取题带 all_done: True
✅ 全部通过（24/24）
EXIT=0

# ③ 修复后：真实 HTTP 取题（临时起 uvicorn :8011）
GET /api/ai-learning/quiz          → day = 4 | 题数 = 3 | all_done = False
                                     题目标题（首 40 字）= 「你的知识库里有文档"小微企业增值税减免政策说明"…」
GET /api/ai-learning/quiz?day=3     → day = 3 | 题数 = 3（显式指定不受影响）
GET /api/ai-learning/progress       → current_day = 4 | max_unlocked_day = 4

# ④ 回归
$ python tests/test_ai_learning_parser.py  → 12/12 通过
$ python tests/test_retriever.py           → 13/13 通过
$ python -c "from app.main import app; print(len(app.routes))"  → 27
   QuizResponse fields       = ['day','questions','answer_exposed','note','all_done']
   QuizSubmitResponse fields = [...,'persisted','next_day']

# ⑤ 前端
$ cd frontend && npx tsc --noEmit   → TSC_EXIT=0
$ npm run build                     → ✓ Compiled successfully in 14.5s
                                      ✓ Finished TypeScript in 5.0s
                                      ✓ Generating static pages (7/7)
                                      Route (app) 含 ○ /ai-learning（无回归）
```

**遗留/风险：**

- **`next_day` 只认「满分」**。若某天始终差一题，将无法通过小测入口推进（这是笔记既定策略）。
  此时可用表头新增的 Day 切换器自行跳到目标 Day 练习。
- **`save_quiz_result` 对不存在的进度行返回 None**（静默跳过）。Day 5+ 尚无笔记、无进度行，
  故成绩不会落库；等 P4 生成新内容时，需同步确认 ingest 会为新 Day 建进度行。
- **`all_done` 时回退展示最后一天有题目的 Day**（当前为 Day 4）。语义是「无新题可练」，
  不是「Day 4 未通过」；前端已用独立提示条区分。
- 未做真实 LLM 的端到端提交验证（避免污染真实库的成绩与错题本）。
  判分逻辑未改动，仅新增 `next_day` 计算，已由隔离测试覆盖。
- `max_unlocked_day`（门控上限）仍由笔记 `study_date` 推导，不受小测通过影响。
  当前值为 4，Day 5 之前无实际影响；若未来需要「通过 Day N 才解锁 Day N+1」的强门控，
  需为该值引入独立持久化字段。

### CHG-006 — 修复用局域网 IP 打开 dev server 导致「大模型学习」永远停在加载中

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-11 |
| **范围** | 改 `frontend/next.config.ts`、`backend/app/main.py` |
| **动机** | 用 `http://192.168.1.17:3000` 打开前端时 `/ai-learning` 永远显示「加载中…」；控制台报 `WebSocket connection to 'ws://192.168.1.17:3000/_next/webpack-hmr' failed: net::ERR_INVALID_HTTP_RESPONSE` |
| **改动** | 前端配置放行局域网来源；后端 CORS 放行私有网段来源 |

**根因链路（与「后端/数据库/接口」无关，纯前端 dev server 的访问方式问题）：**

1. **Next.js 16 新增跨源开发资源保护**：`next/dist/server/lib/router-utils/block-cross-site-dev.js`
   的 `blockCrossSiteDEV()` 会拦截所有 `/_next/*`（及中间件）请求——只要请求带 `Origin`
   或 `Sec-Fetch-Site: cross-site`，而来源主机不在白名单（默认只有 `localhost` / `*.localhost`），
   就直接 `403 Unauthorized`。HMR WebSocket 走的是**裸 socket** 分支，
   `socket.end('Unauthorized')` 写入的是**非 HTTP 报文**，因此 Chrome 报
   `net::ERR_INVALID_HTTP_RESPONSE`。
2. **浏览器加载 Turbopack chunk 是 CORS 模式**（`import()`，会带 `Origin` 头），
   所以页面里前 4 个 `<script no-cors>` 能 200，之后的 chunk **全部 403**。
3. **chunk 加载失败 → React 不 hydrate**。页面停留在 SSR 初始态（`loading` 初值为 `true`），
   于是永远显示侧栏「刷新中…」+ 正文「加载中…」——即用户看到的「一直加载中」。
   注意此时接口层完全正常（`/api/ai-learning/progress` 实测 11ms 返回 200）。
4. **后端 CORS 只放行 `http://localhost:3000`**，即使前端 hydrate 成功，
   从 `http://192.168.1.17:3000` 发起的请求也会因缺少 `Access-Control-Allow-Origin` 被拒。

**改动：**

| 文件 | 说明 |
|---|---|
| `frontend/next.config.ts` | 新增 `allowedDevOrigins: ["192.168.1.17", "192.168.1.*", "127.0.0.1"]` |
| `backend/app/main.py` | CORS 增加 `allow_origin_regex`，放行 `10.x` / `172.16-31.x` / `192.168.x` 的 `:3000` 来源；`allow_origins` 补 `http://127.0.0.1:3000` |

**验证证据：**

```text
# ① 用 curl 精确复现「chunk 被拦」的触发条件（同一 URL，只改请求头）
$ U=http://127.0.0.1:3000/_next/static/chunks/app_ai-learning_page_tsx_1-7dtlk._.js
$ curl -s -o /dev/null -w "%{http_code}\n" "$U"
200
$ curl -s -o /dev/null -w "%{http_code}\n" -H "Origin: http://192.168.1.17:3000" "$U"
403
$ curl -s -i -H "Sec-Fetch-Site: cross-site" -H "Sec-Fetch-Mode: no-cors" \
       -H "Referer: http://192.168.1.17:3000/ai-learning" "$U" | head -6
HTTP/1.1 403 Forbidden
Date: Fri, 11 Sep 2026 01:28:11 GMT
Connection: keep-alive
Transfer-Encoding: chunked

Unauthorized
$ curl -s -o /dev/null -w "%{http_code}\n" -H "Sec-Fetch-Site: same-origin" "$U"
200

# ② 真实浏览器对照实验（agent-browser，HeadlessChrome 151），等待 12s 后取值
#    A. http://192.168.1.17:3000/ai-learning
#       body.innerText = "🧠 大模型学习 … 刷新中…\n\n加载中…"
#       全部 chunk responseStatus = 0（网络层失败）
#    B. http://localhost:3000/ai-learning
#       全部 chunk responseStatus = 200
#       body.innerText 完整渲染：「门控上限：Day 4 / 待复习：12 项 / 薄弱点 5 条 / 小测 Day 3 · 3 题 …」
#    → 同一份代码、同一个 dev server，仅访问来源不同，结论互斥，锁定来源判定。

# ③ 修复后后端 CORS 生效（uvicorn --reload 自动重载）
$ curl -s -i -H "Origin: http://192.168.1.17:3000" http://127.0.0.1:8001/api/ai-learning/progress | grep -i access-control-allow-origin
access-control-allow-origin: http://192.168.1.17:3000
$ curl -s -i -H "Origin: http://evil.example.com" http://127.0.0.1:8001/api/ai-learning/progress | grep -ci access-control-allow-origin
0            # 非私有网段来源仍被拒，白名单未被放宽成通配

# ④ 前端类型检查
$ cd frontend && npx tsc --noEmit ; echo EXIT=$?
EXIT=0
```

**遗留/风险：**

- **改 `next.config.ts` 必须重启 `next dev` 才生效**（配置在启动时读取一次）。
- `allowedDevOrigins` 里写了 `192.168.1.*`；换网段（如 `10.x`、`172.16.x`）后需同步更新，
  否则症状复现。**最省事的做法始终是用 `http://localhost:3000` 打开**，无需任何配置。
- 从**其它设备**经局域网访问时，`NEXT_PUBLIC_API_URL=http://localhost:8001` 会指向该设备自身而失效，
  且后端只监听 `127.0.0.1`。如需跨设备访问，要同时改 `.env.local` 为局域网地址并把 uvicorn 绑到 `0.0.0.0`。
- 排障中发现 **8000 端口另有一个旧后端进程**存活，其 `/api/ai-learning/progress` 返回 `404`
  （路由不齐，属早期版本），而 `.env.local` 指向 **8001**；`.env.example` 仍写 8000，与实际不一致。
  两套端口并存极易误判，建议只保留一个并统一文档口径。

### CHG-005 — 大模型学习前端看板（P3）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-10 |
| **范围** | 新增 `frontend/app/ai-learning/page.tsx`、`components/ai-learning/*`（5 个）、`services/aiLearningService.ts`、`types/aiLearning.ts`；改 `types/chat.ts`、`components/chat/ChatWindow.tsx` |
| **动机** | P1/P2 的能力只有 API，无界面入口；需要可视化的进度、待复习、出题与看板。 |

**改动：**

| 文件 | 说明 |
|---|---|
| `frontend/app/ai-learning/page.tsx` | **Server Component**，仅导出 `metadata` 并渲染客户端看板 |
| `frontend/components/ai-learning/AiLearningBoard.tsx` | 客户端主容器：侧栏 + 五个面板的编排与数据拉取 |
| `.../ProgressCard.tsx` | 进度条、距上次学习天数（≥7 天标红预警）、薄弱点、门控上限 |
| `.../AskPanel.tsx` | 页内提问 + 显式列出命中的笔记来源与 score（便于核验 A4「有据可查」） |
| `.../QuizPanel.tsx` | 取题→作答→提交→逐题判定与依据→得分与下一步建议 |
| `.../ReviewDueList.tsx` | 到期复习列表，薄弱点优先、逾期越久越靠前，一键标记完成 |
| `.../OutlineTable.tsx` | 25 天路线表，含 done/unlocked/locked 三态与小测成绩 |
| `frontend/services/aiLearningService.ts` | 6 个接口封装，风格对齐既有 `chatService.ts` |
| `frontend/types/aiLearning.ts` | 手写类型，snake_case 字段镜像 Pydantic 响应 |
| `frontend/types/chat.ts` + `ChatWindow.tsx` | `ModuleType` 加「大模型学习」，侧栏加看板入口 |

**关于 Next.js 16 的重要约束（写前端前先读了 `frontend/node_modules/next/dist/docs/`）：**

项目使用 **Next.js 16.2.9 + React 19.2.4**，与 13/14/15 有破坏性差异。本改动遵循：

1. **`metadata` 只能由 Server Component 导出** → 因此 `/ai-learning` 页拆成
   「Server Component 页面（导出 metadata）+ 客户端组件（交互）」两层，
   沿用项目既有的 `app/review/page.tsx` → 客户端组件 模式。
2. **`params`/`searchParams` 在 v16 已完全移除同步回退**，必须 `await` 或用 `use()`。
   本次未使用路由参数，规避了该变更。
3. 客户端数据获取沿用项目既有模式（`useState` 三元组 + `useCallback` + `useEffect`），
   未引入 SWR/React Query。注：官方 docs 未记载 `useEffect`+`fetch` 这一模式，
   但它是项目既有约定且未被文档禁止（属文档缺口，非废弃）。
4. Tailwind v4（`@import "tailwindcss"`），全部内联工具类，无 CSS Modules。

**验证证据：**
```text
npx tsc --noEmit                → 无输出（0 错误）
npm run build (Next.js 16.2.9)  → ✓ Compiled successfully
                                   ✓ Generating static pages (7/7)
                                   Route (app) 含 ○ /ai-learning
前后端路径契约核对               → 6/6 匹配
```

**真实双服务端到端验证**（后端 uvicorn:8000 + 前端 next start:3000）：
```text
GET  localhost:3000/ai-learning   → HTTP 200, <title>=大模型学习 · 个人考公 Agent
                                    页面含「25 天 Agent 进阶路线」「错题本」「返回对话」
GET  localhost:3000/chat          → HTTP 200，下拉含「大模型学习」，含 /ai-learning 链接
GET  localhost:3000/{/,/review}   → HTTP 200（无回归）
OPTIONS /api/ai-learning/ask      → HTTP 200, allow-origin=http://localhost:3000
                                    allow-methods 含 POST（CORS 就绪，浏览器可直连）
GET  http://127.0.0.1:8000/api/ai-learning/progress
                                  → current_day=4 max_unlocked=4 days=25（真实 HTTP）
```
> 注：`next dev` 在沙箱下报 `spawn EPERM`（fork 子进程管道 stdio 被拦），
> 故改用已构建的产物 `next start` 完成端到端验证。

**遗留/风险：**
- **页面交互未经真人点击验证**：SSR 产物、路由、CORS、接口均验证通过，
  但「点按钮→发请求→界面更新」这条链没有浏览器自动化验证，首次使用需留意。
- `/ai-learning` 为静态预渲染页面，数据在客户端拉取；后端未启动时会显示错误横幅。

---

### CHG-004 — 大模型学习：进度、小测判分与间隔复习（P2）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-10 |
| **范围** | 新增 `repositories/ai_learning_repository.py`、`schemas/ai_learning_schema.py`、`scripts/sync_schema.py`；改 `services/ai_learning_service.py` |
| **动机** | P1 只解决了「问答」，P2 要落地笔记自带的结构化资产：进度、小测、遗忘曲线。 |

**改动：** `AiLearningRepository`（三表 CRUD + 路线表解析 + 复习推进）、
`ai_learning_schema.py`（9 组请求/响应模型）、`sync_schema.py`（补列脚本）、
服务层新增进度汇总 / 出题 / 判分 / 复习调度。

**关键设计：**

1. **判分必须对照笔记原文**：笔记里**没有小测答案**（答案是教练在对话中给的，
   成绩只落在教练日志）。因此判分把该 Day 的 `knowledge` 块原文作为判据喂给 LLM，
   并要求输出 `basis`（引用原文）与 `reason_type`（归因）。
   资料不足时必须输出「无法判定」且**不写错题本**，避免脏数据。
2. **薄弱点去重按关键词而非字面**：同一薄弱点在 Day3/Day4 记录中措辞不同
   （`Day 2 题2（错误）：重试是"治标"…` vs `Day 2: 重试治标不治本…`），
   用 2/3-gram 关键词集合的 Jaccard ≥ 0.6 判为同一条，保留信息更全的那条。
3. **间隔推进对齐笔记的教学策略**：满分前进一格、中等原地、≤1 题回退到第一档；
   薄弱点卡间隔上限压到 7 天。
4. **进度说明向前回溯**：Day4 的 `interval_note` 为空而 Day3 有，
   故取「最新的非空值」而非「最新一天的值」。

**修复的 3 个 bug：**

| # | 问题 | 影响 |
|---|---|---|
| 1 | **判分未传题干**，只传了「第 N 题作答：A」 | LLM 无题可判，3 题全部返回「无法判定」，score=0。已改为传「题干+选项+作答」 |
| 2 | **SQLite schema 漂移**：`wrong_questions` 表缺 5 个列（`correct_method`/`knowledge_point`/`secondary_error_reasons`/`similar_training`/`next_review_date`） | 落库抛 `OperationalError`。**这是既有问题**——`create_all()` 只建缺失的表、不补缺失的列，说明既有 `/api/review/analyze` 的入库路径同样是坏的。新增 `scripts/sync_schema.py` 幂等补列 |
| 3 | 判分结果的落库失败会抛异常，**吞掉整个判分结果** | 改为落库失败不影响判分返回（结果带 `persist_error`），判分是有价值的输出、写库是可重试的副作用 |

**验证证据：**
```text
python -m scripts.sync_schema --dry-run  → 发现 5 个缺失列
python -m scripts.sync_schema            → 已补齐 5 个列；复跑幂等
/api/ai-learning/progress                → current_day=4, days_since_last=10,
                                           weak_points=4 条（去重后）, review_due=13
/api/ai-learning/outline                 → total_days=25, max_unlocked_day=4
/api/ai-learning/quiz?day=2              → 3 题（2 道单选 + 1 道简答）
/api/ai-learning/quiz/submit (全选 A)    → HTTP 200, score=1.0/3, judged=3,
                                           persisted=2, 判定含依据与归因
/api/review/questions?module=大模型学习   → total=2（错题落库成功）
/api/ai-learning/review/18/complete      → interval 1→2 天, next_due=2026-09-12
```

**遗留/风险：**
- 错题本的 `knowledge_point` 存的是「题目 N」（chunk 标题），语义偏弱，
  理想值应是该题实际考察的知识点。属可接受的小瑕疵，P4 可优化。
- `sync_schema.py` 只支持补列；列的删除/类型变更/约束变更仍需人工或引入 Alembic。

---

### CHG-003 — 大模型学习：知识注入与问答接口（P1）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-10 |
| **范围** | 新增 `prompts/ai_learning_prompt.py`、`agents/ai_learning_agent.py`、`api/ai_learning.py`、`schemas/ai_learning_schema.py`；改 `services/prompt_service.py`、`agents/orchestrator_agent.py`、`schemas/chat_schema.py`、`main.py` |
| **动机** | P0 建好了检索能力但**没有任何调用方**；模型依旧靠先验知识回答，无法引用笔记、无法遵守教学节奏。 |

**改动：** 教练 prompt（含来源标注、节奏门控、只依据材料三条硬约束）、
`build_knowledge_block`（知识块 + 进度块渲染）、`AiLearningAgent`（覆盖
`_build_llm_messages` 做知识注入）、9 个 API 端点、模块三处注册。

**关键设计：**

1. **注入位置必须在 system prompt 最末**：`build_system_prompt` 新增
   `knowledge_block` 可选参数（默认 `None`，**对既有 5 个模块零影响**），
   追加在公共 prompt + 模块 prompt + 阶段指令之后——靠近末尾的指令权重更高，
   需要覆盖模块 prompt 的通用话术。
2. **数据外发面双重控制**：只注入 Top-K 命中段落，且知识块总字符受
   `AI_LEARNING_MAX_CONTEXT_CHARS`（默认 8000）约束，超出按相关度降序截尾。
   实测单次注入 8666 字符（含进度块），无整篇外发。
3. **节奏门控双保险**：prompt 层写死「禁止讲授 Day N+1 及以后」，
   数据层动态计算 `max_unlocked_day`（取已完成的最大天数）注入进度块。
4. **只依据材料**：检索为空时注入显式提示，要求模型声明「笔记未覆盖」，
   实测对「红烧肉怎么做」正确拒答并标注 `📖 来源：无（笔记未覆盖）`。

**验证证据（真实 API 调用）：**
```text
POST /api/ai-learning/ask "什么是 HNSW？和 IVF 什么区别"
  → 回答基于 Day4 知识点2，列出 4 条来源，knowledge_chars=8666
POST /api/ai-learning/ask "直接给我讲一下 Day 5 的 Chunking 策略"
  → ✅ 拒绝超前："按我们的约定，你的当前可教学上限是 Day 4，Day 5 的内容我不能提前讲"
     并复述 Day2 的两个薄弱点（A5/A6 验收通过）
POST /api/ai-learning/ask "temperature 到底该设多少？"
  → ✅ 主动纠正 Day2 题3 的薄弱点（概念混淆）
POST /api/ai-learning/ask "红烧肉怎么做才好吃"
  → ✅ 拒答 + 标注「来源：无（笔记未覆盖）」
POST /api/chat module=大模型学习        → HTTP 200，含 📖 来源标注
POST /api/chat/stream module=大模型学习 → SSE 正常
POST /api/chat module=通用（回归）      → HTTP 200，行为未变
POST /api/ai-learning/ask/stream        → 首事件推 sources，随后逐块推 text，[DONE] 收尾
```

**遗留/风险：**
- 单次注入约 8.7k 字符（≈6k token），叠加思考模式后延迟偏高。若体感慢，
  优先下调 `AI_LEARNING_MAX_CHUNK_CHARS` 或 `AI_LEARNING_TOP_K`。
- `ask/stream` 的 sources 以首事件下发，前端需先解析该事件再拼接文本。

---

### CHG-002 — 统一 LLM 模型名为官方规范名 `deepseek-flash`

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-10 |
| **范围** | `backend/.env`、`.env`、`backend/app/core/config.py` |
| **动机** | 原配置 `deepseek-v4-flash` 是**已退役模型的旧名**。官方文档明确要求使用 `deepseek-flash`。 |
| **改动** | 两处 `.env` 的 `LLM_MODEL_NAME` 改为 `deepseek-flash`；`config.py` 默认值同步，并补注释说明合法模型名。 |

**调查过程（为什么不能直接写 `deepseek-v4.1-flash`）：**

1. 查询 `GET https://api.deepseek.com/models`，返回仅两个：`deepseek-flash`、`deepseek-v4-pro`。
2. 逐个探测模型名可用性：

   | 传入的模型名 | 结果 |
   |---|---|
   | `deepseek-v4-flash`（原配置） | ✅ 接受，`returned model=deepseek-flash` |
   | `deepseek-v4.1-flash` | ❌ 400：`The supported API model names are deepseek-flash, deepseek-v4-pro` |
   | `deepseek-v4.1` | ❌ 400，同上 |
   | `deepseek-flash` | ✅ 接受 |
   | `deepseek-v4-pro` | ✅ 接受 |
   | `deepseek-chat` / `deepseek-reasoner` | ✅ 接受，均路由到 `deepseek-flash` |

3. 查阅[官方定价页](https://api-docs.deepseek.com/quick_start/pricing)原文：

   > MODEL：`deepseek-flash` / `deepseek-v4-pro`；MODEL VERSION：**DeepSeek-V4.1-Flash** / DeepSeek-V4-Pro-0813
   >
   > (1) **Use `deepseek-flash` as the model name.** The legacy names `deepseek-v4-flash` and
   > `deepseek-v4-flash-vision-exp` are still accepted, but **the corresponding models have been retired,
   > their requests are served by the DeepSeek-V4.1-Flash model** and billed at the Flash price.

**结论：用户想要的「V4.1 Flash」其正确模型名就是 `deepseek-flash`。** 原配置虽然能跑通，
但走的是「旧名 → 被路由到新模型」的路径，随时可能随旧名下线而失效，故改为规范名。

**验证证据：**
```text
config llm_model_name = deepseek-flash
service _model        = deepseek-flash
reply = 收到                      # 真实 API 调用成功
```

**遗留/风险：**
- 旧 Streamlit 单体（`utils/config.py`）的默认值是 `gpt-4o-mini`，与本次无关，未改动。
- `backend/.env.example`、`.env.example` 仍写 `deepseek-chat`（占位示例），未改动。
- **思考模式**：官方文档注明 `deepseek-flash` 默认启用 thinking 模式。本项目 LLM 调用较多，
  若后续发现延迟或成本异常，需评估关闭思考模式或对简单任务降级。
- ⚠️ `.env` 当前含明文 API Key 且位于工作区。**尚无 git 仓库**，一旦 `git init` 需先确认
  是否应加入 `.gitignore`，并建议轮换该 Key。

---

### CHG-001 — 大模型学习数据集成（P0：检索链路打通）

| 项 | 内容 |
|---|---|
| **日期** | 2026-09-10 |
| **范围** | 新增 3 模型 / 2 服务 / 1 脚本 / 2 测试；改 `config.py`、`models/__init__.py` |
| **方案文档** | `docs/plans/2026-09-10-ai-learning-knowledge-integration-plan.md`（含第十四节实施回填） |
| **动机** | 本地 `docs/ai-learning/` 有 4 天高质量学习笔记，但模型此前**没有任何知识注入点**，问答只能靠先验知识，无法引用笔记、无法追踪学习进度。 |

**改动：**

| 文件 | 说明 |
|---|---|
| `backend/app/models/ai_learning.py` | 新增 `AiLearningChunk` / `AiLearningProgress` / `AiLearningReview` |
| `backend/app/models/__init__.py` | 导出新模型；清掉原文件末尾重复粘贴的 3 行 |
| `backend/app/services/ai_learning_parser.py` | Markdown → 结构化 chunk + 进度（纯函数，代码围栏感知） |
| `backend/app/services/retriever.py` | 中文 tokenizer + BM25 + 结构先验 + 覆盖率修正 + 截断 |
| `backend/scripts/ingest_ai_learning.py` | CLI：`--rebuild` / `--dry-run` / `--check` / `--no-reviews` |
| `backend/tests/test_ai_learning_parser.py` | 12 用例（含真实笔记全量校验） |
| `backend/tests/test_retriever.py` | 13 用例 |
| `backend/app/core/config.py` | 新增 `AI_LEARNING_*` 四项配置 |
| `docs/ai-learning/` | 笔记从 `D:\fdd\1\exam-agent\docs\ai-learning\` 复制入本项目，作为唯一数据源 |

**关键设计与取舍：**

1. **不做向量检索，用 BM25**。笔记是术语密集型（HNSW / temperature / ToolRegistry），关键词召回已足够；
   语料仅约 5 万字符。更重要的理由是**数据外发面**：只注入 Top-K 段落（≤ 8000 字符），绝不整篇过网。
2. **不引入 `rank_bm25`**。实测它同样要求外部传入已分词语料，省不掉自建中文分词，而核心逻辑仅约 40 行，
   故内置纯 Python 实现，零新增依赖。
3. **新增查询词覆盖率修正**（`0.6 + 0.4 × coverage`）。初稿没有此项，实测暴露 BM25 的长文档偏好：
   query 「什么是 HNSW？和 IVF 什么区别」下，Day1「什么是 AI Agent」（2273 字符，泛泛提及 Agent）
   竟压过真正含 HNSW 的 Day4 块。修正后该块降至第 3 位。

**实施中发现方案初稿的 4 处误判（均已回填方案第十四节）：**

| 初稿假设 | 实际情况 |
|---|---|
| 练习标题是「动手练习」 | 实为 `### 练习目标：xxx` |
| 25 天路线表在二级章节，共 4 个 route 块 | 实为三级标题 `### 完整学习路线（25 天）`，且**只有 Day1 有表格** |
| Day3 有 3 个复习项 | Day4 还有 `### Day 3 速查卡`，也是复习形态，合计 4 个 |
| 每个 chunk 一个 `sub_type` | 知识点块**同时含** concept/scenario/interview 三段，字段改为 `sub_types` 列表 |

→ **分块总数由预估 39 修正为实测 37。**

**修复的 3 个真实 bug**（`_truncate`，均属「能跑但会悄悄丢内容」）：
1. 面试题锚点在全文查找 → 标题位于 limit 之后时条件永不成立，整段面试题被丢弃。
2. 尾部预算固定为限额一半 → 面试题被截成「只有 Q 没有 A」。
3. `_cut` 对已合规文本仍做切割 → 完整的 43 字符面试题段被切残。

**验证证据：**
```text
ingest --rebuild --check → chunks_upserted=37 progress_upserted=6 reviews_created=16
                           库内合计：chunk=37 progress=4 review=16
幂等复跑                 → 37/4/16 稳定，reviews_created=0
test_ai_learning_parser  → 12/12 通过
test_retriever           → 13/13 通过
检索命中率               → 10 条人工 query，Top-3 命中 10/10
app.main 导入回归        → 18 routes，OK
```

**遗留/风险：**
- **`docs/ai-learning/` 已成为后端运行时依赖**（`AI_LEARNING_DOCS_DIR` 默认 `../docs/ai-learning`，
  相对 `backend/` 解析）。独立部署时必须一并部署，否则 ingest 以退出码 2 显式失败（不会静默）。
- 本轮**未做**知识注入，`retriever` 尚无任何调用方，故对现有功能零影响。
- 遗留小瑕疵：`search()` 对同一 query 调用了两次 `tokenize_zh`，P1 接入后可合并。
- 笔记含个人/公司技术选型信息（OceanBase/ES/Redis 段），已纳入版本管理的决定见 5.2。

---

### CHG-000 — 基线（历史既有状态，补登记）

| 项 | 内容 |
|---|---|
| **日期** | 2026-06-12 起 |
| **说明** | 本文件创建前的既有工作，依据 `docs/plans/2026-06-12-exam-agent-refactor-plan.md` 补录 |

- 从单体 Streamlit 重构为 Next.js + FastAPI 前后端分离。
- 落地分层的自研 Agent 编排（Orchestrator + 专项 Agent）、Prompt 体系拆分、SQLite 持久化。
- 已实现模块：通用 / 行测 / 申论 / 学习计划 / 错题复盘；资料总结为空壳。

**已知历史问题（未修复，登记备查）：**
- `backend/app/agents/material_agent.py` 第 17 行后**重复粘贴了一份旧类**，导致 `_module_name = "资料总结"` 丢失。
- `backend/app/models/__init__.py` 原有重复粘贴行 —— **已于 CHG-001 清理**。

---

## 四、关键决策记录（ADR 摘要）

| # | 决策 | 理由 | 替代方案与否决原因 |
|---|---|---|---|
| D1 | 自研 Agent 编排，不用 LangChain/LangGraph | 稳定可控、依赖少、与现有分层契合 | 重型框架引入黑盒与版本风险 |
| D2 | 检索先用 BM25，接口预留向量替换 | 语料小、术语密集、**限制数据外发面** | 直接上 embedding：工程量大 2-3 天且需确认接口支持 |
| D3 | 大模型学习建成独立垂直域，不塞进「资料总结」 | 现有 6 模块 prompt 语义全是考公，共用身份会跑偏 | 塞进现有模块：prompt 冲突 |
| D4 | 教学模式设为「教练」而非「问答」 | 笔记自带进度/测验/遗忘曲线，是教学场景 | 纯 RAG 问答浪费了这些结构 |
| D5 | 笔记文件只读，判分结果不写回笔记 | 数据源可 diff、可版本管理 | 写回笔记：破坏可追溯性 |
| D6 | LLM 模型名用官方规范名 `deepseek-flash` | 旧名对应模型已退役，官方明确要求用规范名 | 保留旧名：随时可能随旧名下线失效 |
| D7 | 小测判分把该 Day 知识点原文作为判据喂给 LLM | 笔记**不含答案**，只能对照原文判；要求输出 `basis` 与 `reason_type` 以保证可核验 | 让模型凭通用知识判：会编造，且无法追溯 |
| D8 | 判分资料不足时输出「无法判定」且不写错题本 | 宁缺勿错，避免脏数据污染错题本与复习调度 | 强行判对错：错题本可信度崩塌 |
| D9 | 判分/落库分离：落库失败不影响判分返回 | 判分是有价值的输出，写库是可重试的副作用 | 一体事务：一次 schema 问题就丢掉全部判分结果（CHG-004 bug#3） |
| D10 | 薄弱点去重按关键词 Jaccard 而非字面相等 | 同一条薄弱点在不同天的记录里措辞不同 | 字面去重：同一条重复展示 2-3 次 |
| D11 | 前端页面拆「Server 页导出 metadata + 客户端组件做交互」 | Next.js 16 下 `metadata` 只能由 Server Component 导出 | 整页 `"use client"`：无法导出 metadata |
| D12 | 小测取题按**学习进度**选天（已通过天 + 1），不按到期复习选天 | 复习有独立面板与入口；混进取题会被长期未清的薄弱点卡死在旧 Day（CHG-007） | 继续按到期复习选天：Day 3 永久置顶，无法推进 |
| D13 | 小测「通过」判据＝**满分**（`score >= total`） | 严格对齐笔记《学习策略说明》三档规则（全对→下一日），与既有 `_next_action`/`_reschedule_after_quiz` 同一口径 | 用 60% 及格：与笔记策略冲突，且「原地复习」档失去意义 |
| D14 | 学习内容复用 `ai_learning_chunk` 并按 `seq` 排序出题 | `seq` 恰好等于笔记文档顺序（review→knowledge→exercise→question→strategy），零额外维护成本 | 新增 `order_index` 字段：与既有数据重复、需回填迁移 |
| D15 | 自研 Markdown 渲染，不引入 react-markdown | 项目此前零第三方运行时依赖；笔记语法子集封闭；渲染为 React 元素而非 HTML，无 XSS 面 | 引 react-markdown + remark-gfm：多 2 个依赖，且要处理 `dangerouslySetInnerHTML` 之外的原生化配置 |
| D16 | 解析（`markdownBlocks.ts`）与渲染（`MarkdownView.tsx`）分离 | 纯函数可被 Node 脚本直接测试，本次即靠它抓出「列表吞掉嵌套围栏」的 bug | 合在一个组件里：解析逻辑无法单测 |
| D17 | 提问侧栏用**双滚动轴**（外层 `h-screen overflow-hidden` + 左右各自 `overflow-y-auto`）常驻，不用 `position: fixed/sticky` | 纯 CSS 高度分配即可实现「滑到页面任何位置都能提问」，无定位副作用；`sticky` 会随父容器滚出视口而失效，`fixed` 需手动补偿宽度且易错位 | sticky：正文一长就失效；fixed：需处理占位与层叠 |
| D18 | 提问保持**单轮**（新问题覆盖旧问答），不引入多轮会话 | 定位是看板内「就地查漏」，单轮语义清晰、无历史管理成本；多轮对话已有 `/chat` 承载 | 看板内做多轮：状态与上下文管理成本高，与聊天页职责重复 |
| D19 | Day N+1 按需生成的产物**只落数据库、绝不回写 `docs/`**；先落独立表待审，人工确认后才物化为私有 chunk | 「笔记只读」（D5）保持成立；独立表让「未审不可学」成为**结构性保证**而非纪律要求——待审内容不在 chunk 表里，取课/取题天然读不到 | 给 `ai_learning_chunk` 加 `status` 列：每个查询点都要记得过滤，漏一处即泄漏（fail-open），且 ingest 的 upsert 必须补默认值否则公共卡会变「待审」 |
| D20 | 生成物归属**当前用户私有**，晋升为公共课只能走 CLI | API 侧永远写不了公共卡，因此「平台课程是只读共享资产」不被破坏；公共化是显式的运营动作 | 生成即公共：违反该约定，且多用户会重复生成同一天、单次质量问题影响所有人 |
| D21 | 生成内容走 **JSON + 硬校验**，不复用「LLM 生成 Markdown → `ai_learning_parser`」 | 解析器**对格式不符是静默跳过、不报错**（笔记的标题结构是它的输入契约），LLM 产出极易变成空 chunk 且无失败信号；JSON 校验是硬失败，可重试、可标记 `failed`，且答案与正文结构化分离 | 复用解析器：省一套校验，但失败不可观测、答案易混进正文 |
| D22 | Day N+1 的生成**只由 `POST /generate` 触发**，`GET /lesson`、`GET /quiz` 一律只读（初版曾让 GET 惰性生成，已按审核意见移除） | 满分通过 Day 4 后 Day 5 会出现在 Day 下拉里,「切过去看一眼」是纯浏览动作,不该发起最长数十秒的付费生成;GET 也没有对应的长超时,页面会卡在「加载中」;且与「点生成按钮」这条主路径的超时策略不一致 | 保留 GET 惰性触发:省一次点击,但把副作用、费用与超时不确定性都压在浏览路径上 |
| D23 | 生成接管阈值（`GENERATING_TIMEOUT_SECONDS`）**必须大于一次生成的最长耗时**,前端轮询上限与 POST 超时与之对齐（300s vs ≈240s） | 阈值若小于最长耗时（初版 120 < 240）,「还在正常跑」的生成会被另一次请求当成崩溃残留接管,同一天被重复调用 LLM、两次写入互相覆盖;这三个时钟属于同一套约束,必须一起改 | 只调阈值不改前端:前端先放弃轮询,后端仍可能被接管,问题只是被推迟暴露 |
| D24 | 「按审查意见修订」（CHG-027）**手动触发**,且改稿走**主生成模型**而非审查模型 | 审查仅建议、人工在环（CHG-026）——自动改稿等于「每次审出问题就静默烧一次生成费」;改稿必须满足生成侧全部硬约束（JSON 结构 / 天数 / 题数预算 / 资料节选注入）,这些只存在于生成 system prompt 与 `normalize_*` 里,审查模型既没有生成 prompt 也没有这些约束,让它改稿等于质检员越权上岗,产出还会被硬校验整单打回;修订与首生成同链路（`complete_json` + 同校验）,复用 D23 生成时钟即可 | ① 审查 fail 自动重生成:烧钱且破坏「仅建议」边界;② 用审查模型改稿:无生成约束与资料上下文,修订质量无保证;③ 新增「修订专用时钟」:与首生成同超时同链路,第四套时钟只会多一处失配点 |
| D25 | 首页新增**只读聚合** `GET /api/today`（CHG-037，反转 CHG-030「未做聚合接口」）；后端只返回语义化 `kind` + 结构化事实，**`href` 与文案由前端映射**；端点用**裸 `get_current_user`**，**禁止**挂 `ensure_seeded`，取讲义状态**只用** `get_lesson_status` | 「什么算今日待办」依赖跨域门控（满分判据 `list_passed_quiz_days`、2/3 过关 `derive_progress`、到期判据 `due_date <= as_of` 且 chunk 可见），必须**单一出处**，前端复算必然漂移（同 AGENTS.md 第 11 条）；`href` 属前端路由，后端硬编码 `/courses/{id}` 是跨层耦合且深链方案一变就要改后端；`ensure_seeded` 会写库（播种 Day1 复习行）违反「GET 只读」；`custom_course_service.get_lesson` 在讲义 ready 时写 `studied_at`，会让「看一眼首页」等于「标记已学」 | ① 纯前端重组既有 4 个接口：需在前端复算门控，必漂移；② 后端直接返回 `href`：跨层耦合；③ 挂 `ensure_seeded`：首页加载即写库；④ 复用 `get_lesson` 取状态：静默写入 `studied_at` |
| D26 | 「今日待办」**只做跳转入口**：不新增表、不新增写入、不做勾选/打卡；连续学习天数不纳入；`/ai-learning` 的 `?day=N` 深链不做。错题召回改由 D37 规定 | 无写入即无状态一致性与时区成本；`ai_learning_progress.study_date` 运行期刻意不写，与其它时间戳混用会有日界错位；深链紧邻教学节奏门控，风险不对称 | ① 打卡：需新表 + 写入；② 连续天数：数据源不可靠；③ 深链：改造面大于收益；④ 把所有未掌握错题恒列进待办：失去「今日」含义（D37 用到期日避开这条） |
| D27 | 打开后的第一动作是继续进行中的课（CHG-038，CHG-048 收窄）：未开始的公开课不进今日待办；已开始的见 D37。考公对话保持旁路。大纲确认保留、审查默认收起 | 每个新用户都被推进 25 天 Agent 课，和「今天学这一讲」相反。审查不是每天的第一课 | ① 删除 `/ai-learning`：改造面过大；② 跳过大纲确认：质量失控；③ 创建后 GET 触发生成：违反第 15 条；④ 把平台课满分改成 2/3：两套过关规则保持不动 |
| D28 | CHANGELOG 只做状态面板 + ADR + 短日志（CHG-039）；规格进 `docs/specs`，战术 bug 进 `BUGFIX_LOG`，验证只留命令与一行结论 | 3600 行无法通读；「必须贴全部输出」会让代理把 spec 再写一遍 | 拆成多年份 changelog：历史链接与提示词会断 |
| D29 | 资料地图的 ref 标识**沿用真实 anchor** `material:{id}:{seq}`（CHG-040）；索引取自**已落库 chunk**，讲义「refs 精确取块为主 + BM25 补足为辅」 | ① 另造 `m{id}:{seq}` 短名要加翻译层，且 outline 里的 refs 与 `chunk.anchor` 不同名，日后必混；② 重新 `chunk_material` 建索引会与检索语料/取块各自独立，chunker 一改就漂移；③ BM25 补齐保证老课无 refs 时行为与现状完全一致，无需迁移 | ① 短名 + 翻译：多一层映射且两个命名空间；② 只用 BM25：回到「标题召回不稳」；③ 只用 refs 不补 BM25：模型漏块即整块丢失，且老课退化 |
| D30 | 用户可见额度按「大约还能生成 N 讲」展示（CHG-041）；1 讲 = 1.5 万 token；管理员对账页仍显示 token | 用户路径是开课/生成讲义，token 数字无法决策。折算取实测讲义生成约 1.2 万再上取，避免高估剩余讲数 | ① 改 API 返回 `approx_lessons_remaining`：本期前端能算；② 人民币计价：CHG-033 已否决 |
| D31 | 进程启动把残留 `generating` 一律收成 failed（有旧大纲则回 draft）；**假定单进程** | FastAPI `BackgroundTasks` 跟进程走，杀进程后占位永不写完；启动收口让用户立刻能重试，不必干等 300s 接管阈值 | ① 等超时接管：用户空等 5 分钟；② 引入任务队列：超出当前规模；③ 多 worker 下做同样收口：会把仍在跑的任务误杀 |
| D32 | 多用户 Prompt 身份只来自认证用户的 `display_name`；无值时用「你」，禁止退回固定姓名；本轮不注入完整画像 | 写死姓名会把错误身份带进他人对话；画像含个人信息且通用聊天此前没有这项契约 | ① 继续写死姓名：多用户产品不可用；② 自动灌入 `user_profiles`：违反 D3 的域隔离，且聊天没有该契约 |
| D33 | 带时间戳的 SQLite 备份命名必须被 gitignore；真实库不得进入跟踪树。历史清理与改密是独立运维动作 | `*.db.bak` 匹配不到 `*.db.bak-日期`，备份曾进入公开远端 | 只删当前文件却宣称安全闭环：历史 blob 仍可克隆 |
| D34 | 生产构建使用系统字体栈，不在构建期请求 Google Fonts | 内网/受限网络会被 `next/font/google` 拖垮构建 | 随仓库分发未获授权的字体文件：许可风险 |
| D35 | 既定公开课按 `docs/public-courses/` + `course_slug` ingest；自建课引擎不承担公共课发布 | 第二门课会与第一门撞 `(day, anchor)` / `(user, day)`；LLM 开课违反「平台课只读共享」 | ① 塞进 `docs/ai-learning/`：覆盖公共卡；② 自建课「发布」：走付费生成且无法共享 |
| D36 | 阅读门禁的解锁标记持久化到 localStorage，并配「我已读完」逃生舱（CHG-047）；变更通知用 `useSyncExternalStore` + 自定义事件 | CHG-030 的「刷新即重置」把门禁从「督促阅读」变成「惩罚刷新」——用户已读过、重等期间不会再读，恰说明该门禁计量的是停留时间而非阅读；而讲义内容异常时无跳过入口会**永久锁死**小测。用订阅而非「父组件重渲染带动」，是因为后者是隐晦耦合（LessonPanel 一旦被 memo 即失效），且订阅顺带解决跨标签页 | ① 保持不持久化：刷新惩罚与永久锁死仍在；② effect 里读盘 + 传版本号：被 `react-hooks/set-state-in-effect` 拦下（React 亦不推荐）；③ 给后端加阅读时长字段：扩大写入面，且仍解决不了「计时≠阅读」——门禁本就是体验层不是安全边界（CHG-030） |
| D37 | 今日待办里的错题必须同时满足：学习模块、`next_review_date <= as_of`、`mastery_level < 2`（CHG-048）。小测写入时把复习日设为本地明天。空日期不召回。待办本身不写入 | 小测错题需要隔天回来，但没有日期的记录不能恒列为每天的任务 | 把所有未掌握错题都放进今日待办：没有「今日」含义，这是 D26 否决过的做法 |
| D38 | 自建课答对的小测题第一次 7 天后回到今日待办；还记得走到 30 天后结束（没记住过一次则重置为 7）；没记住则明天再出现，且不新写错题。答错不进 `custom_course_recall`。已完成的课仍产出 `recall_due`。先错后对与错题本双轨并存、两套判定独立（CHG-049） | 答对的点需要再见到一次，同时「错题」不能收对题 | ① 把答对题塞进错题本：「错题」失去含义；② 照搬公开课 1/2/4 天：与「错题明天回来」叠在同一天 |
| D39 | `/showcase` 是免登录公共页，只展示打包进前端的公开课文字（静态题库），不开免登录接口、不读用户数据；Agent 课仅 Day 1–4，第 5 天起的用户私有生成内容不上屏（CHG-051） | 公共屏幕上没有身份；页面只读公共课程内容，静态题库够，不必为展示破例 BFF 白名单或开免登录后端端点；私有生成内容出现在公共屏会泄漏用户数据 | ① 新增免登录接口 `GET /api/showcase`：后端要破例放行，且内容仍得按大屏字数截断；② 展示学习人数等跨用户统计：等于把真实使用量公开，且需要跨用户查询 |
| D40 | 首页只排「今天这一讲 / 其他在学 / 该复习了」，模块入口留在顶栏；背景图是可切换的卷首，不铺满阅读区，课程看板侧栏结构不动（CHG-052） | 四张入口卡和顶栏重复，又和待办抢注意力；全屏水墨盖住正文。全局再加一条侧栏会把看板正文挤到约 700px | ① 保留四张卡：和导航重复；② 240px 全局侧栏：看板已有大纲栏；③ 统计时长 / 连续天数 / 打卡：没有数据源，D26 已否决 |
| D41 | 路线图只留会做的事：删除旧 Streamlit 单体与「资料总结」空壳；关闭向量检索、生成物晋升公共课、自动/批量审查（CHG-053） | 空壳模块和永不开工的阶段让人误判待办；自建课 materials 模式已覆盖「按资料学」；三项路线分别与 D2（限制外发）、D35（公开课由作者维护）、D24（审查手动触发）冲突 | ① 保留空壳：名实不符，CHG-021 已只能返回「开发中」；② 把旧单体移到 `legacy/`：无人运行，git 历史已足够 |
| D42 | 未满分不再改公开课当天知识卡的间隔、到期日和本次薄弱标记；下一天开头的「没稳住的点」只读拼错题题干，不写回讲义、不再调模型。自建课备用题与在用题同一次生成，仅未通过的交卷替换做错的位置（CHG-054） | 页面曾承诺穿插复习或换角度重讲，系统实际是留在当天、错题明天进待办。未满分整组改间隔会把没通过的一天推迟复习 | ① 把两边收成同一过关线；② 因错题重写讲义；③ 交卷后再调模型出题 |
| D43 | 公开课选择题有维护答案时确定性判分，其余题校验完整模型结果后写入；服务端检索按教学上限过滤。实战自评与小测分存，复习按记得/模糊/忘记调度并保证重试幂等；Agent 25 天共用只读项目契约（CHG-057，细化 D7/D42） | 小测通过不足以证明会做；模型合法 JSON 也可能重复计题；点击完成不足以证明还记得 | 全部题交模型判分；实战自报直接解锁；无论是否记得都延长复习 |
| D44 | Agent 课每讲围绕一个核心产物，Mock 必修与真实模型扩展分开；迁移/阶段验收作为实战要求呈现，不另加小测或解锁条件。v3 验收不继承旧版自评完成声明（CHG-058） | 固定样例通过不足以证明语义质量或独立实现；旧记录不能证明新版标准，保留证据并重新核对比删除更可追溯 | 把真实付费 API 设为入门必修；迁移任务变成第四题或推进门控；自动重写私有旧稿和历史成绩 |
| D45 | 同一天有公共讲义时，默认阅读、出题、评分与教学检索使用公共稿；旧 gen: 私有稿保留但不混入，用户自建资料仍按原可见性提供（CHG-059） | 25 天公共课补齐后，新旧稿混用会重复知识点/题目，且评分答案可能错配；保存旧数据避免破坏学习历史 | 删除旧稿或重置成绩：破坏历史；公共私有各出一套题：重复学习且判分错配；继续强制逐日生成：已有公共内容仍重复付费 |
| D46 | Agent 课离线练习以 JDK 17、`--release 17` 为编译目标；示例不把 HttpClient 放进 try-with-resources（CHG-061） | 学习者环境是 JDK 17，发行版 21 会直接编译失败；HttpClient 到 JDK 21 才实现 AutoCloseable | 继续按 JDK 21 写练习：本机默认 JDK 无法复现 |
| D47 | 考公是主动开启的河南资料分析专项；固定内容须真实人工CLI发布，规则计划显式确认，执行完成与独立/延迟证据分开，教练仅按需解释（CHG-064） | 保持按天学习工作台定位，题库与时间有限，无模型也需完成闭环 | 自动给新用户排考公任务；直接让LLM生成和判分；手动掌握标记充当迁移证据；一次覆盖全科 |
| D48 | 按已确认原型采用短卷首行动首页、状态书架和分面板阅读；课程路线/教练常驻，正文仍单轴滚动，隐藏讲义暂停门禁并保留本日作答（CHG-066） | 减少堆叠，让当前天与下一步清楚；沿用真实数据和现有接口；更新 D40 对看板内部组织的约定 | 新增全局侧栏；虚构学习指标；切页签卸载作答；隐藏讲义继续计时 |
| D49 | 两类课程共用可拖宽/拖高的教练侧栏，本机记忆布局、方向键可调，手机维持抽屉（CHG-067） | 让问答可读，保留当前输入及正文空间；维持D17独立滚动 | 全页随教练扩张滚动；重挂问答丢失回答；新增分栏依赖 |
| D50 | 共享视觉采用雾青纸面主题，首页用短卷首与插画书签突出主讲；新浏览器默认雾青山水，已保存背景继续生效（CHG-068） | 用户确认原型；学习行动清晰，长文区域保持稳定浅底 | 全屏鲜艳插画覆盖阅读区；用原型示例数字替换真实进度；覆盖本机旧背景选择 |
| D51 | 本地迁移准备使用官方 PostgreSQL 17 Docker 服务、独立命名卷及本机端口；数据库安装与应用切换分步执行（CHG-069） | 用户先安装数据库；与迁移计划主版本一致，保留现有学习数据 | 直接改 DATABASE_URL：SQLite 专用结构逻辑及驱动尚未适配 |
| D52 | 本机 M1 使用 PostgreSQL、Alembic 与单 API / 单 worker；受限应用角色、只读源快照和全字段核对作为切换边界（CHG-070） | 完整保留现有数据并落实并发写入约束 | 多实例及持久化任务提前上线：M2 尚未验收 |
| D53 | 考公小白须知与资料分析训练分开：固定内容人工发布，只解释河南流程和选岗方法；阅读不进今日待办（CHG-071） | 小白要先看懂报考，但不能把政策说明写成职位推荐或训练证据 | 职位库、实时报录比、模型生成政策 |
| D54 | 顶栏「智能对话」改为「实战剧场」；`/chat` 只跳转到 `/theater`。首版用已发布固定案例和规则复盘，不调用模型；课程内单轮教练仍负责课程问题，聊天 API 保留（CHG-072） | 情境练习要能保存选择和续做，不能靠一次对话假装掌握 | 继续把多轮问答放在导航：和「今天学一讲」抢入口；首版就让模型改剧情：无法验收 |
| D55 | 花生十三资料先以本人账号原站入口及三节点映射接入；新增本站原创讲义独立待审，经真实人工核验后走既有CLI（CHG-073） | 仅核实页面元数据，未取得完整官方讲义；资料入口与教学正文分开管理 | 把转载网盘当权威语料；以搜索摘要冒充原版讲义；修改正式微课导致旧发布哈希失效 |

---

## 五、重要约定与红线

### 5.1 开发约定

- **教学节奏门控**：学习者明确约定「学完 Day N 再开启 Day N+1，不要提前推进」。
  代码侧：`get_lesson` / `get_quiz` / `grade_quiz` 对 `day > current_day` 返回 404；
  `max_unlocked_day` **只认小测满分**（CHG-021）。Prompt 层仍注入可教学上限作为教练约束。
- **按需生成不放松门控**（CHG-023）：Day N+1 的生成**只在**「该天正好是当前待学日
  且已至少通过 Day 1」时触发，回看旧 Day、超前访问一律不触发；生成结果必须先经
  人工确认才物化为可学内容，因此「不提前推进」的约定仍然成立。
- **节奏门控的解析结果**：教练日志（`2026-08-31.md`）中的显式约定优先于从「待学路线」推断。

### 5.2 数据安全红线

- `docs/ai-learning/` 笔记**含个人环境与公司技术选型信息**，已决定纳入版本管理。
  若要推送到外部远端，须先评估**仓库侧**可见性。
- LLM 检索层只注入 Top-K 段落（≤ 8000 字符），是**请求侧**外发面的控制措施。
- `backend/.env` 与 `frontend/.env.local` 含明文密钥，均已被 `.gitignore` 排除，不得入库。

### 5.3 环境事实

- **★ 一键启动：双击仓库根目录 `start.bat`**（或终端执行 `start.bat`）。
  它会先做环境自检、检查 PostgreSQL HEAD（仅旧 SQLite 补列）、再做端口检查，然后以**独立窗口**分别拉起后端（8000）与前端（3000），
  就绪后自动打开 `http://localhost:3000`。设 `EXAM_AGENT_NO_BROWSER=1` 可禁止自动开浏览器。
  ⚠️ **该文件必须是 GBK(cp936) 编码 + CRLF 换行**，用 UTF-8 或 LF 另存会让脚本直接炸（CHG-016）。

- 工作区根目录**已是 git 仓库**（CHG-013 建立，远端 `gitee.com/cheer-up-programmer/exam-agent`），
  `frontend/` 另有独立 `.git`。
  > 订正：本条原写「工作区根目录不是 git 仓库」，自 CHG-013 起已过时，2026-09-13 随 CHG-016 一并修正。
- 运行命令（均在 `backend/` 下）：
  ```bash
  uvicorn app.main:app --reload                 # 启动后端
  python -m scripts.ingest_ai_learning          # 笔记入库（幂等）
  python -m scripts.ingest_ai_learning --rebuild --check   # 重建 + 校验
  python -m scripts.sync_schema --dry-run       # 仅旧 SQLite：检查列差异
  python -m scripts.sync_schema                 # 仅旧 SQLite：幂等补列
  python tests/test_ai_learning_parser.py       # 解析器单测
  python tests/test_retriever.py                # 检索单测
  python tests/test_quiz_progression.py         # 小测通过推进回归（合成 PostgreSQL 临时库）
  python tests/test_lesson_service.py           # 学习内容服务回归测试（同上）
  python tests/verify_ai_learning_api.py        # P1/P2 接口端到端验证
  ```
- 前端：`frontend/` 下 `npm run dev`；`npx tsc --noEmit` 与 `npm run build` 用于验证；
  `npm run test:markdown` 跑 Markdown 解析器测试（纯 Node，用做真实笔记全量校验）。
  ⚠️ **请用 `http://localhost:3000` 打开**。Next.js 16 默认拦截「非 localhost 来源」对
  `/_next/*` 开发资源与 HMR WebSocket 的请求，用局域网 IP 打开会出现 chunk 403
  → React 不 hydrate → 页面永远停在「加载中…」（CHG-006）。
  确需局域网 IP 访问，须把该地址写入 `frontend/next.config.ts` 的 `allowedDevOrigins` 并**重启 dev server**。
- **★ 后端只认 `backend/.env`**：后端 `app/core/config.py` 的
  `load_dotenv()` 从自身目录（`backend/app/core/`）向上找，**在 `backend/.env` 就命中并停止**。
  后端命令须从 `backend/` 执行；根目录遗留 `.env` 不属于当前应用配置。把密钥写到别处可能无效——
  表现为上游报 `401 ... api key ****xxxx is invalid`（CHG-019）。
  改完 `.env` **必须重启 uvicorn**：`Settings` 字段在导入时求值、`LLMService` 是模块级单例，
  `--reload` 不会感知 `.env` 变化。
- **后端端口＝8000（唯一口径）**：`frontend/.env.local` 的 `BACKEND_URL` 与
  `NEXT_PUBLIC_API_URL` 均为 `http://localhost:8000`。直接
  `uvicorn app.main:app --reload` 即可（uvicorn 默认即 8000，**无需** `--port`）。
  ⚠️ **历史上曾用 8001**：本文档中 CHG-006/CHG-011 等历史条目的实证输出仍写 8001，
  属当时的真实记录，**一律以本条 8000 为准**。
  端口不一致会造成登录 **502 / ECONNREFUSED**（CHG-012）。
  ⚠️ 本机设有 `http_proxy`，探测本机服务**必须加 `--noproxy '*'`**，
  否则 `curl` 被代理拦成 502，会掩盖真实的连接被拒。
- **当前 PostgreSQL 使用 Alembic**：管理员执行 `upgrade head`，应用仅校验版本。禁止应用启动 DDL、`stamp` 或用 SQLite 补列脚本维护 PostgreSQL。
- **旧 SQLite 兼容维护**：仅显式历史数据库使用 `sync_schema` 补列；约束重建另行备份处理。上述旧命令不是当前生产库维护入口。
- 业务数据库回归使用合成数据与唯一临时 PostgreSQL 库，不复制真实账号库；完整命令、单 worker 启动及回退边界见 `docs/postgresql-local.md`。

---

## 六、附录：改动登记模板

复制以下模板，按倒序插入第三节。写完后数行数：常规应在 20–40 行。

````markdown
### CHG-<序号> — <一句话：为什么变，而不是改了哪些文件>

| 项 | 内容 |
|---|---|
| **日期** | YYYY-MM-DD |
| **范围** | 模块 / 契约（不要文件清单） |
| **动机** | 一句话 |
| **改动** | 最多 3 条**用户或约束可见**的变化；细节链到 `docs/specs/...` |

**取舍：** 做了什么、明确没做什么。已有 ADR 只写编号。

**验证：**
```text
$ <一条命令>
exit 0；<一行结论>
```

**遗留：** 没有则写「无」。部署是否要 `sync_schema` 写在这里一行。
````
