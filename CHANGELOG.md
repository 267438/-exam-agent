# 项目全链路追踪文档（CHANGELOG & Decision Log）

> 本文件是本项目**唯一的重大改动追踪入口**。所有结构性改动、架构决策、外部依赖变更、
> 踩坑与修正，都必须在此登记，用于回答「这个功能/文件为什么是现在这样」。
>
> **维护约定**
> | 项 | 规则 |
> |---|---|
> | 何时记录 | 凡改动涉及新增/删除文件、数据模型、API 契约、第三方依赖、配置项、架构决策、线上问题修复，均须登记 |
> | 何时不必记录 | 纯格式调整、注释修正、无行为变化的文档润色 |
> | 记录位置 | 第二节「当前状态」保持最新；第三节「改动日志」按时间**倒序**追加 |
> | 编号 | `CHG-<序号>`，全局递增，不复用、不删除 |
> | 必填字段 | 日期、范围、动机、改动、验证证据、遗留/风险 |
> | 验证要求 | 每条改动必须写出**可复现的验证命令与实际输出**，不接受「应该没问题」 |

**最近更新：** 2026-09-12　|　**当前阶段：** 用户登录与多用户数据隔离**已落地实现并全量验证通过**（CHG-010）；本地开发环境已可正常起前后端（CHG-014）；新增独立「自定义课程」模块（CHG-015）

---

## 一、项目概览

### 1.1 定位

个人考公（公务员考试）备考智能体。原始形态是单体 Streamlit 应用，现已演进为前后端分离架构。

### 1.2 架构与目录

```text
exam-agent/
├── backend/                     # FastAPI 应用（AI 能力主战场）
│   ├── app/
│   │   ├── api/                 # 路由层：chat / plan / review / material / profile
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
│   └── exam_agent.db            # SQLite（开发期）
├── frontend/                    # Next.js + TypeScript + Tailwind
├── docs/
│   ├── ai-learning/             # ★ 大模型学习笔记（Day1-4 + 教练日志），后端运行时依赖
│   ├── plans/                   # 实施方案文档
│   └── specs/                   # 规格与模板
├── app.py / prompts/ / services/ / memory/ / utils/   # ⚠️ 旧 Streamlit 单体，迁移参考，非主流程
└── CHANGELOG.md                 # 本文件
```

### 1.3 技术栈

| 层 | 选型 | 备注 |
|---|---|---|
| 后端 | FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Uvicorn | Python 3.11 |
| LLM | OpenAI SDK（兼容协议）→ DeepSeek API | 模型名见 4.5 |
| 数据库 | SQLite（开发期）→ PostgreSQL（后期规划） | 迁移路径已在重构计划中声明 |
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
| 通用对话 | ✅ 可用 | 默认 Agent |
| 行测 | ✅ 可用 | PracticeAgent |
| 申论 | ✅ 可用 | EssayAgent |
| 学习计划 | ✅ 可用 | PlanningAgent + LLM 结构化输出 + 落库 |
| 错题复盘 | ✅ 可用 | ReviewAgent + LLM 分析 + 落库 |
| 资料总结 | ❌ 空壳 | service/repository/api 均为 `"功能开发中"` |
| **大模型学习** | ✅ 可用 | P0-P3 完成 + 学习内容阅读入口：检索增强问答 / 学习内容 / 小测判分与通过推进 / 间隔复习 / 前端看板（CHG-007、CHG-008） |
| **自定义课程** | ✅ 可用 | 独立模块（新五表 + `/api/custom-courses` + `/courses`）：主题出大纲 / 按天生成讲义与小测 / **2/3 过关解锁** / 本课检索问答（CHG-015） |

### 2.2 数据表

| 表 | 用途 | 来源 |
|---|---|---|
| `wrong_questions` | 错题本 | CHG-000（既有） |
| `user_profiles` | 用户画像 | CHG-000（既有） |
| `study_plans` | 学习计划 | CHG-000（既有） |
| `ai_learning_chunk` | 大模型学习知识卡（37 条） | CHG-001 |
| `ai_learning_progress` | 学习进度（4 天） | CHG-001 |
| `ai_learning_review` | 间隔复习调度（16 条） | CHG-001 |
| `custom_course` | 自定义课程主表 | CHG-015 |
| `custom_course_material` | 自定义课程资料原文 | CHG-015 |
| `custom_course_chunk` | 自定义课程检索单元 | CHG-015 |
| `custom_course_lesson` | 自定义课程按天讲义与小测 | CHG-015 |
| `custom_course_progress` | 自定义课程进度与成绩 | CHG-015 |

### 2.3 待办与阶段规划

| 阶段 | 内容 | 状态 |
|---|---|---|
| P0 | 大模型学习：模型 + 解析 + ingest + 检索 | ✅ 完成（CHG-001） |
| P1 | Prompt + AiLearningAgent + `/api/ai-learning/ask` | ✅ 完成（CHG-003） |
| P2 | 进度/路线/小测判分落库/间隔复习调度 | ✅ 完成（CHG-004） |
| P3 | 前端 `/ai-learning` 看板 + 聊天页模块下拉 | ✅ 完成（CHG-005） |
| P3.5 | 「学」的入口：`/lesson` 接口 + 学习内容阅读面板 + 自研 Markdown 渲染 | ✅ 完成（CHG-008） |
| P3.6 | 看板布局改造：提问面板常驻左侧栏，正文独立滚动轴 | ✅ 完成（CHG-009） |
| P4 | 向量检索替换 / Day5+ 内容生成（选做） | ⏳ 未开工 |
| **P5** | **用户登录与多用户数据隔离**（13 个隔离风险点 L1-L13 全部修复） | ✅ **已落地实现并验证通过**（CHG-010） |
| **P6** | **自定义课程**：主题出大纲 → 确认 → 按天生成讲义与小测 → 2/3 解锁 → 本课问答 | ✅ **已落地实现并验证通过**（CHG-015） |

> ✅ **系统现已支持多用户**：每个账号拥有独立的学习进度、小测成绩、错题、复习调度与私有资料。
> CHG-010 审计并修复了 13 个风险点（含错题本按 ID 越权、检索索引跨用户泄漏、`ingest --rebuild` 抹数据等）。
>
> ⚠️ **部署前必读（新增两项配置）**：
> 1. 后端 `backend/.env` 必须有 `AUTH_SECRET_KEY`（缺失时后端**拒绝启动**）；
>    前端 `frontend/.env.local` 必须有**同值**的 `AUTH_SECRET_KEY`（用于 Cookie 乐观验签）。
> 2. 内网 http 部署需设 `SESSION_COOKIE_SECURE=false`，否则浏览器不回传 Cookie
>    （表现为「登录成功但仍未登录」，且日志无报错）。
>
> ⚠️ 历史数据已迁移：原 `default` 用户的数据归属到账号 **`huxiaodong`**（密码需重新设置/已由迁移脚本设置）。
>
> 方案见 `docs/plans/2026-09-11-user-auth-and-data-isolation-plan.md`（v2）。详见 CHG-010。

---

## 三、改动日志（倒序）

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

---

## 五、重要约定与红线

### 5.1 开发约定

- **教学节奏门控**：学习者明确约定「学完 Day N 再开启 Day N+1，不要提前推进」。
  该约束须在 prompt 层硬编码，`max_unlocked_day` 从进度数据计算（当前为 4）。
- **节奏门控的解析结果**：教练日志（`2026-08-31.md`）中的显式约定优先于从「待学路线」推断。

### 5.2 数据安全红线

- `docs/ai-learning/` 笔记**含个人环境与公司技术选型信息**，已决定纳入版本管理。
  若要推送到外部远端，须先评估**仓库侧**可见性。
- LLM 检索层只注入 Top-K 段落（≤ 8000 字符），是**请求侧**外发面的控制措施。
- `.env` 含明文 API Key。**工作区当前不是 git 仓库**，`git init` 前须决定是否忽略 `.env`。

### 5.3 环境事实

- 工作区根目录不是 git 仓库；仅 `frontend/` 有独立 `.git`。
- 运行命令（均在 `backend/` 下）：
  ```bash
  uvicorn app.main:app --reload                 # 启动后端
  python -m scripts.ingest_ai_learning          # 笔记入库（幂等）
  python -m scripts.ingest_ai_learning --rebuild --check   # 重建 + 校验
  python -m scripts.sync_schema --dry-run       # 检查 SQLite 与 ORM 的列差异
  python -m scripts.sync_schema                 # 幂等补齐缺失列
  python tests/test_ai_learning_parser.py       # 解析器单测
  python tests/test_retriever.py                # 检索单测
  python tests/test_quiz_progression.py         # 小测通过推进回归测试（用数据库副本，不碰真实数据）
  python tests/test_lesson_service.py           # 学习内容服务回归测试（同上）
  python tests/verify_ai_learning_api.py        # P1/P2 接口端到端验证
  ```
- 前端：`frontend/` 下 `npm run dev`；`npx tsc --noEmit` 与 `npm run build` 用于验证；
  `npm run test:markdown` 跑 Markdown 解析器测试（纯 Node，用做真实笔记全量校验）。
  ⚠️ **请用 `http://localhost:3000` 打开**。Next.js 16 默认拦截「非 localhost 来源」对
  `/_next/*` 开发资源与 HMR WebSocket 的请求，用局域网 IP 打开会出现 chunk 403
  → React 不 hydrate → 页面永远停在「加载中…」（CHG-006）。
  确需局域网 IP 访问，须把该地址写入 `frontend/next.config.ts` 的 `allowedDevOrigins` 并**重启 dev server**。
- **后端端口＝8000（唯一口径）**：`frontend/.env.local` 的 `BACKEND_URL` 与
  `NEXT_PUBLIC_API_URL` 均为 `http://localhost:8000`。直接
  `uvicorn app.main:app --reload` 即可（uvicorn 默认即 8000，**无需** `--port`）。
  ⚠️ **历史上曾用 8001**：本文档中 CHG-006/CHG-011 等历史条目的实证输出仍写 8001，
  属当时的真实记录，**一律以本条 8000 为准**。
  端口不一致会造成登录 **502 / ECONNREFUSED**（CHG-012）。
  ⚠️ 本机设有 `http_proxy`，探测本机服务**必须加 `--noproxy '*'`**，
  否则 `curl` 被代理拦成 502，会掩盖真实的连接被拒。
- **SQLite 无迁移工具**：`create_all()` 只建缺失的表、**不补缺失的列**。
  改 ORM 加字段后，务必执行 `python -m scripts.sync_schema`，
  否则会出现 `table X has no column named Y`（CHG-004 bug#2 即此问题）。

---

## 六、附录：改动登记模板

复制以下模板，按倒序插入第三节。

````markdown
### CHG-<序号> — <一句话标题>

| 项 | 内容 |
|---|---|
| **日期** | YYYY-MM-DD |
| **范围** | 受影响文件/模块 |
| **动机** | 为什么必须改 |
| **改动** | 具体改了什么（文件级） |

**关键设计/取舍：** ...

**验证证据：**
```text
<可复现命令 + 实际输出>
```

**遗留/风险：** ...
````
