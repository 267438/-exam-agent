# 自定义学习计划 Implementation Plan

> Goal: 用户输入科目（如「学 Java」），由大模型生成一份按天拆好的课程；之后用与 Agent 学习模块相同的闭环学习：当前课、小测、练习关、达标翻页、聊天注入、对话工具落盘。

Architecture: 不改动 `exam-agent-repair` 轨道（`docs/ai-learning/progress.json` + `DAY_SPECS` 仍专管「修本仓库 Agent」）。不复用 `/api/plan/generate`（那是考公向自由文本，没有 day 状态机）。新增 SQLite 自定义课程表 + `/api/custom-learning/*`，LLM 一次生成大纲 JSON、当天课文按需生成。练习关用「提交练习文本」替代仓库验收命令。Agent 仍只返回文本，写库全部在 service。

Verification: `cd backend && python tests/test_custom_learning_service.py` 与 `python tests/test_custom_learning_api.py` 全绿；原有 `test_learning_progress.py` / `test_learning_api.py` / `test_plan_review_api.py` 不回归；Streamlit 能生成 Java 课、交小测与练习、翻到 Day 2，聊天里能看到「当前自定义课程」指针。

---

## 〇、背景与方案选择

仓库里已经有两套「学习」，规划时不要混：

| 系统 | 现状 | 与本需求的关系 |
|---|---|---|
| **A. Agent 学习轨道** | 固定 8 天 `exam-agent-repair`；`progress.json` + 小测 + **真跑仓库命令**；`/api/learning/*`；Streamlit 侧栏 | 要复用的是**闭环形态**，不是课程内容 |
| **B. 考公学习计划** | `POST /api/plan/generate` → 一段 Markdown 落 `study_plans`；Prompt 写死国考/行测/申论 | 有 LLM 生成，但**没有按天状态机**，不能当 Java 课表 |

用户要的是：输入「学 Java」→ LLM 出课表 → 其余像 A。今天没有这条通路。

### 备选方案

1. **扩展 A（多 track 文件）**：LLM 把 `DAY_SPECS` + 课文写进 `docs/custom-learning/<slug>/`，泛化 `learning_progress_service`。复用最多，但会把产品数据写进文档目录，且 Java 课没有可跑的仓库验收命令。
2. **只扩展 B（自由文本）**：`user_request="学 Java"` 仍存一段 `plan_text`。改动最小，但**不像** Agent 学习模块（无当前课、无门槛、无翻页）。
3. **新产品表 + 复用 A 的状态机语义（推荐）**：SQLite 存课程/天/进度；API 形态对齐 `/api/learning`；练习关改为提交文本；`docs/ai-learning` 与 `/api/plan` 原样保留。

**采用方案 3。** 一期假设（若与产品意图不符，实施前改这一段即可）：

- 每个 `user_id` 同时只有 **1 份 active 自定义课程**；可列表切换；新生成的自动激活。
- 默认 **7 天**，允许 3–14 天；程度：`零基础 / 入门 / 进阶`。
- 门槛两关：**小测 ≥ 3 题落盘** + **练习文本非空**。不做 LLM 判分，也不跑 subprocess。
- 课文按天懒生成：生成课表时立刻写 Day 1 正文；其余天在第一次 `GET /current` 或翻到该天时再调模型。
- 不加登录；`user_id` 默认 `"default"`。不上 Alembic：新表靠 `create_all`。
- 不把「学 Java」偷偷改写进考公 `/api/plan/generate`。
- 不加 LangGraph / MCP / Next.js。

---

## 一、完成标准

同时满足以下条件，视为本路线完成：

1. `POST /api/custom-learning/generate`，body 含 `topic="Java"`（可用假 LLM），落库一份 7 天课表，`current_day=1`，Day 1 有课文。
2. `GET /api/custom-learning/current` 第二次进入仍是当天未完成课，而不是已翻过的旧课。
3. 只交小测就 `POST /advance` → **409** 且 `current_day` 不变；小测 + 练习都交后翻页成功，返回 Day 2 课文。
4. `/api/chat` 在存在 active 自定义课程时，system prompt 末尾出现 `【当前自定义课程】`；公共考公人设不得把 Java 辅导拽回行测/申论。
5. 对话工具 `submit_custom_quiz` / `submit_custom_practice` / `advance_custom_day` 能落库；Agent 自己不写 SQL。
6. Streamlit 能生成、读课、交两关、翻页；原「Agent 学习」侧栏行为不变。
7. 原 Agent 学习测试与考公计划测试仍然通过。

---

## 二、数据与分层

```text
用户输入 topic
    → CustomCurriculumService.generate()
        → llm_service.chat_completion(module="自定义课程") 得到大纲 JSON
        → 校验 → 写入 custom_curricula + custom_curriculum_days
        → 再调一次 LLM 写 Day 1 lesson_markdown
    → GET /current 读 current_day 课文（缺正文则懒生成）
    → POST /quiz、/practice 落盘作答
    → POST /advance 两关都过才 current_day += 1
聊天
    → router 注入当前自定义课指针
    → runtime 附加 3 个自定义工具（有 active 课时）
```

约束（与现有模块一致）：

- Agent / runtime **不碰数据库、不改 `current_day`**。
- API 只做 HTTP 适配；状态机在 service。
- 生成课表**不要**走 `PlanningAgent`（那条链路是考公自由文本，且开不开工具都不返回可解析 JSON）。直接调 `llm_service.chat_completion`。

表结构（新表，不改 `study_plans` 列）：

`custom_curricula`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | PK | |
| `user_id` | str, index | 默认 `default` |
| `topic` | str | 用户输入科目，如 `Java` |
| `title` | str | 模型起的课表标题 |
| `level` | str | `零基础` / `入门` / `进阶` |
| `total_days` | int | 3–14 |
| `daily_hours` | float | 可选 |
| `user_request` | text | 原始诉求 |
| `status` | str | `in_progress` / `completed` |
| `current_day` | int | 从 1 起 |
| `quiz_submitted` | bool/int | 当天小测 |
| `practice_submitted` | bool/int | 当天练习（对应 A 的 `repo_check_passed`） |
| `completed_days_json` | text | 如 `[1,2]` |
| `is_active` | bool/int | 同一 `user_id` 仅一行可为 1 |
| `created_at` / `updated_at` | datetime | |

`custom_curriculum_days`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | PK | |
| `curriculum_id` | FK | |
| `day` | int | 1..total_days，与 curriculum 唯一 |
| `title` / `focus` / `gate` | str | |
| `objectives_json` | text | 字符串数组 |
| `quiz_json` | text | `[{"q": "...", "hint": "..."}, ...]` 至少 3 题 |
| `practice_prompt` | text | 当天练习说明 |
| `lesson_markdown` | text | 可空，懒生成 |
| `quiz_answers` / `practice_answers` | text | 作答留痕 |

SQLite 无真布尔：用 `Integer` 0/1，与现有风格一致即可。

---

## 三、API 契约

新路由前缀 `/api/custom-learning`，**不要**改现有 `/api/learning/*`。

| 方法 | 路径 | 请求 | 成功 | 失败 |
|---|---|---|---|---|
| POST | `/generate` | `CustomGenerateRequest` | 新课 + Day 1 `lesson` | 400 校验；LLM 按现有 `LLMError` → 401/503/500 |
| GET | `/current` | `user_id` | 与进度响应同形 | 404 没有 active 课 |
| GET | `/list` | `user_id` | 列表（含是否 active） | |
| POST | `/{id}/activate` | `user_id` | 切换 active，其它行 `is_active=0` | 404 |
| POST | `/quiz` | `{answers, user_id}` | 进度 | 400 不足 3 题 |
| POST | `/practice` | `{content, user_id}` | 进度 | 400 空内容 |
| POST | `/advance` | `{user_id}` | 新课，`advanced=true` | **409** + `missing`；不改 `current_day` |

`CustomGenerateRequest`：

```python
topic: str                    # 必填，strip 后长度 ≥ 1，最长 80
total_days: int = 7           # ge=3, le=14
level: str = "零基础"         # 零基础 | 入门 | 进阶
daily_hours: float = 0
user_request: str = ""
user_id: str = "default"
```

进度响应对齐 `LearningProgressResponse`，差异字段：

- 有 `curriculum_id` / `topic` / `title` / `total_days` / `level`
- `practice_submitted` 替代（不要复用名字）`repo_check_passed`
- `lesson` 仍用 `LessonPayload` 形：`day, title, path, content, exists, created`
  - `path` 对自定义课可固定为 `custom://{curriculum_id}/day/{n}`（仅展示，不是文件系统）
  - `exists` = `lesson_markdown` 非空
  - `created` = 本次请求刚懒生成

`POST /generate` 会：把该用户其它课 `is_active=0`，新课 `is_active=1`。

---

## 四、LLM 输入输出（必须可解析）

模块名：`自定义课程`。在 `TASK_TEMPERATURE` 登记 `0.2`。

### 4.1 大纲 JSON

Prompt 文件：`backend/app/prompts/custom_curriculum_prompt.py`。

系统提示要点：

- 只输出 **一个 JSON 对象**，不要 Markdown 解释。
- 按 `topic` / `level` / `total_days` / `daily_hours` 生成从零或进阶的**按天课表**。
- 不要写成考公行测/申论计划；不要提「胡小冬备考」作为课程内容。
- 每天必须有：标题、2–4 条 objectives、focus、gate（人话掌握标准）、恰好 3 道 quiz、一段 practice_prompt（可在本地完成的小练习，不要求本仓库命令）。
- 课文正文**不要**放在这次 JSON 里（控制体积）。

期望 JSON：

```json
{
  "title": "Java 零基础 7 日入门",
  "topic": "Java",
  "total_days": 7,
  "days": [
    {
      "day": 1,
      "title": "环境与 Hello World",
      "objectives": ["安装 JDK", "运行第一段程序"],
      "focus": "编译与入口方法",
      "gate": "能独立写出并运行 Hello World，并解释 main 方法",
      "quiz": [
        {"q": "JDK 和 JRE 的区别？", "hint": "编译 vs 运行"},
        {"q": "public static void main 各部分含义？", "hint": "入口约定"},
        {"q": "javac 与 java 分别做什么？", "hint": "两步命令"}
      ],
      "practice": "写一个 HelloWorld，贴出源码和你实际使用的两条命令。"
    }
  ]
}
```

解析步骤（写在 service，可单测）：

1. `strip()`，若被 ```json 包裹则去掉围栏。
2. `json.loads`。
3. Pydantic 模型校验：`days` 长度必须等于请求的 `total_days`；每天 `day` 为 `1..n` 不重复；每题 `q` 非空；`quiz` 长度 ≥ 3。
4. 失败则 **再调一次** LLM，user 消息带上原始输出与校验错误，要求只返回修正后的 JSON。第二次仍失败 → `LLMError` 公开文案「课程生成结果无法解析，请重试」。

### 4.2 当天课文

第二次调用：输入该天的 title/objectives/quiz/practice，输出 **Markdown 课文**（不是 JSON）。结构固定：

```markdown
# Day {n} · {title}

## 今日目标
## 核心讲解
## 动手练习
## 概念小测（3 题）
## 掌握标准
```

小测题必须用大纲里的 3 道题原文，不要另出一套。禁止要求改本仓库 `exam-agent` 代码。

`llm_service` 现有 `chat_completion` 足够，不必上 JSON mode。

---

## Task 1: 表、Schema、仓储

Files:
- Modify: `backend/app/models/learning.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/app/schemas/custom_learning_schema.py`
- Create: `backend/app/repositories/custom_curriculum_repository.py`

Steps:
- [ ] 在 `learning.py` 追加 `CustomCurriculumModel`、`CustomCurriculumDayModel`（见第二节）。SQLite 外键可只在 ORM 声明 `curriculum_id` 整数 + 索引，不必上复杂 cascade。
- [ ] `__init__.py` 导出这两个模型，确保 `create_tables()` 能建新表。
- [ ] Schema：`CustomGenerateRequest` / `CustomProgressResponse` / `CustomQuizRequest` / `CustomPracticeRequest` / `CustomAdvanceRequest` / `CustomCurriculumListResponse`。`LessonPayload` 可从 `learning_schema.py` 复用，不要复制一份。
- [ ] Repository 方法（全部带 `db: Session`）：
  - `create_with_days(user_id, curriculum_fields, days: list[dict])`：先把该用户其它课 `is_active=0`，再 insert。
  - `get_active(user_id)`、`get_by_id(user_id, id)`、`list_by_user(user_id)`
  - `activate(user_id, id)`
  - `get_day(curriculum_id, day)`、`save_day_lesson(...)`、`save_quiz(...)`、`save_practice(...)`
  - `update_progress(...)`（current_day / flags / completed_days / status）
- [ ] 布尔字段读写用 0/1；`completed_days` 用现有 `_load_str_list` 同类的 int list helper（脏数据降级 `[]`）。
- [ ] Verify: 启动时 `create_tables()` 后 SQLite 出现两张新表；旧三张表不变。本地已有 `exam_agent.db` 时 `create_all` 只会建缺失表，**不要**给 `study_plans` 加列。

---

## Task 2: 生成课表服务（假 LLM 可测）

Files:
- Create: `backend/app/prompts/custom_curriculum_prompt.py`
- Create: `backend/app/services/custom_curriculum_service.py`
- Modify: `backend/app/services/llm_service.py`（只加温度表一项）

Steps:
- [ ] Prompt 常量：`CURRICULUM_OUTLINE_PROMPT`、`DAY_LESSON_PROMPT`。模块指令一句话：「当前任务是生成可执行的按天课程，输出必须可被程序解析。」
- [ ] `TASK_TEMPERATURE["自定义课程"] = 0.2`。
- [ ] `custom_curriculum_service.py` 实现：
  - `_extract_json(text) -> dict`
  - `_validate_outline(data, total_days) -> Outline`（Pydantic）
  - `generate(db, request) -> progress payload`：拼 user 消息（topic/level/days/hours/user_request）→ `chat_completion(module="自定义课程")` → 校验（失败重试一次）→ `create_with_days` → `_ensure_lesson(db, row, day=1)` → `to_progress_payload`。
  - `_ensure_lesson`：若 `lesson_markdown` 已有则跳过；否则调课文 prompt，写入该天。
- [ ] **禁止** `enable_learning_tools`，**禁止** `run_chat_agent("学习计划", ...)`。
- [ ] `topic` 去掉首尾空白后为空 → `ValueError`，API 转 400。
- [ ] Add tests: `backend/tests/test_custom_learning_service.py`（独立可跑，模式抄 `test_plan_review_api.py`：临时 `DATABASE_URL` + 假 `chat_completion`）。覆盖：合法 JSON 落 7 天；带围栏的 JSON；缺题触发重试后成功；两次非法 → 抛错且不落库；`topic` 为空不调模型。
- [ ] Verify: `cd backend && python tests/test_custom_learning_service.py`

假 LLM 第一枪返回合法 JSON（`total_days` 与测试请求一致，建议测 3 天以加快）；课文调用返回含 `# Day 1` 的短 Markdown。

---

## Task 3: 当前课 / 小测 / 练习 / 翻页

Files:
- Modify: `backend/app/services/custom_curriculum_service.py`

Steps:
- [ ] `get_current(db, user_id)`：无 active → 自定义 `CurriculumNotFound`；有则 `_ensure_lesson(current_day)` 后返回 payload。
- [ ] `submit_quiz(db, user_id, answers)`：复用 A 的判定思路——编号题 `1. 2. 3.` 或至少 3 个非空行。不足 → `ProgressError`。写入当天 `quiz_answers`，`quiz_submitted=1`。
- [ ] `submit_practice(db, user_id, content)`：`strip` 后长度 ≥ 10（防止点一下空过关）。写入 `practice_answers`，`practice_submitted=1`。
- [ ] `gate_missing(row) -> list[str]`：缺小测 / 缺练习。
- [ ] `advance_if_ready(db, user_id)`：缺关抛 `GateNotPassed`（带 `missing` + `current_day`）；通过则把当天推进 `completed_days`，`current_day += 1`，两关标志归零；若 `current_day > total_days` → `status=completed`，不再生成课文；否则 `_ensure_lesson` 下一天。
- [ ] 已 `completed` 时 `advance` 再调用：400「已经完成」。`quiz`/`practice` 在 completed 上同样 400。
- [ ] Add tests（同一测试文件）：未达标 advance 不改 `current_day`；两关后进入 Day 2 且 Day 1 在 `completed_days`；全部完成 `status=completed` 且 GET 不再要求课文。
- [ ] Verify: `cd backend && python tests/test_custom_learning_service.py`

小测计数可直接 import `learning_progress_service` 里的 `_QUIZ_NUMBERED` / `QUIZ_MIN_ANSWERS`，或抽一个 8 行以内的共享函数；**不要**为了共用去改 A 的翻页逻辑。

---

## Task 4: HTTP 适配层

Files:
- Create: `backend/app/api/custom_learning.py`
- Modify: `backend/app/main.py`

Steps:
- [ ] Router `prefix="/api/custom-learning", tags=["custom-learning"]`。异常映射抄 `backend/app/api/learning.py`：
  - `CurriculumNotFound` / 自定义 `ProgressError` → 404 或 400
  - `GateNotPassed` → 409 `{message, missing, current_day}`
  - `LLMError` → `exc.status_code` + `public_message`（与 `plan.py` 相同）
- [ ] `Depends(get_db)` 注入；`generate` / `current` / `list` / `activate` / `quiz` / `practice` / `advance` 七个端点。
- [ ] `create_app()` 里 `include_router`。
- [ ] Create: `backend/tests/test_custom_learning_api.py`（TestClient + 假 LLM + 临时库）。覆盖：
  - generate → current 看到 Day 1 正文
  - quiz 不足 3 题 400
  - 只 quiz 就 advance → 409
  - quiz + practice + advance → Day 2
  - 无课程时 GET /current → 404
  - list / activate 切换后 current 跟着变
- [ ] Verify: `cd backend && python tests/test_custom_learning_api.py`；再跑 `python tests/test_learning_api.py` 确认 `/api/learning` 未受影响。

---

## Task 5: 聊天注入、模块 Prompt、工具

Files:
- Create: `backend/app/prompts/custom_learning_prompt.py`
- Create: `backend/app/agents/custom_learning_agent.py`
- Create: `backend/app/agents/custom_learning_tools.py`（或扩 `learning_tools.py`，优先新文件以免和 A 的三工具缠在一起）
- Modify: `backend/app/schemas/chat_schema.py`
- Modify: `backend/app/agents/orchestrator_agent.py`
- Modify: `backend/app/services/prompt_service.py`
- Modify: `backend/app/services/router_service.py`
- Modify: `backend/app/agents/runtime.py`
- Modify: `backend/app/agents/learning_tools.py`（仅当选择合并工具表时）
- Modify: `backend/tests/test_prompt_service.py`
- Modify: `backend/tests/test_learning_api.py`（聊天注入断言：Agent 课指针仍在；有自定义课时两条都在）

Steps:
- [ ] `ModuleType` 增加 `CUSTOM = "自定义课程"`。Streamlit 与黄金集其它模块不要误删。
- [ ] 专项 Prompt 必须写明：本模块辅导 **active 自定义课程的科目与当天课文**；公共人设里的考公约束**让路**；不要把话题纠正成行测/申论；进度动作必须调工具，禁止口头假装已落盘。
- [ ] `custom_day_note(db, user_id) -> str | None`：无课返回 None；完成则声明已完成；否则 `【当前自定义课程】《title》Day n：{day_title}，状态 in_progress。辅导以这一天为准。`
- [ ] `_build_injected_notes`：**所有模块**都追加这条（与 `current_day_note()` 并列，文案前缀不同，避免模型搞混两套课）。
- [ ] 工具（命名禁止与 A 冲突）：
  1. `submit_custom_quiz(answers)`
  2. `submit_custom_practice(content)`
  3. `advance_custom_day()`
  - 内部 `SessionLocal()` 自行开关会话（runtime 不传 db，与当前学习工具写文件的方式对称）。
  - 返回 JSON：`ok` + 进度字段；`GateNotPassed` 时 `ok=false` + `missing`。
- [ ] `run_chat_agent`：当 context `enable_custom_learning_tools=True` 时，把自定义工具 schema 与 hint **追加**到现有学习工具之后（A 的三工具仍在）。无 active 课时 router 传 `False`，避免空课还暴露翻页工具。
- [ ] Router：`get_active` 成功则 `enable_custom_learning_tools=True`。`plan_service` / `review_service` 仍 `enable_learning_tools=False`；这两处也保持自定义工具关闭（它们自己构造 context，不要漏开）。
- [ ] 一期 **不做** `generate_custom_curriculum` 对话工具（需要在 Agent 里开库生成，边界更容易糊）。生成只走 API / Streamlit。
- [ ] Tests：组装 prompt 含自定义模块指令；聊天假 LLM 的 messages 里能搜到 `【当前自定义课程】`；无课时没有该前缀；`test_learning_tools.py` 风格覆盖未知工具名与成功 JSON。
- [ ] Verify: `cd backend && python tests/test_prompt_service.py` && `python tests/test_custom_learning_api.py` && `python tests/test_learning_api.py` && `python tests/test_learning_tools.py`

---

## Task 6: Streamlit 入口

Files:
- Modify: `app.py`

Steps:
- [ ] 主区域 radio 改为 `["当前课", "自定义课", "聊天"]`。不要把自定义课文渲染进 Agent 的「当前课」（两套课表必须分屏，避免 Day 数字撞车）。
- [ ] 侧栏新分组「自定义学习」（放在现有「Agent 学习」下面）：
  - 输入：科目、天数（3–14，默认 7）、程度、可选补充说明
  - 按钮「生成课程」→ `custom_curriculum_service.generate`；成功 `st.rerun` 并切到「自定义课」
  - 展示 active 课标题、Day n / 共 N、两关状态
  - 文本框 +「提交小测」「提交练习」「进入下一天」
  - 若 `list` 多于 1 份：`selectbox` 切换 `activate`
- [ ] 「自定义课」主区：标题 + Markdown 课文；`completed` 时成功提示没有新课。
- [ ] 聊天模块下拉增加「自定义课程」。用户在该模块提问时走新 Agent。
- [ ] 捕获 `LLMError` / `GateNotPassed` / 校验错误，用 `st.error`，不要让整页 traceback。
- [ ] Agent 学习侧栏代码路径不改行为（仍调 `learning_progress_service`）。
- [ ] Verify（无浏览器工具时用手动 + API）：`streamlit run app.py` 后生成「Java」3 天课（可把测试环境 `total_days=3` 先跑通），确认翻页与聊天指针。若本机无 key，用 TestClient 走完 Task 4 清单并在回复里写明未做 UI 点击验收。

---

## Task 7: 回归与收口

Files:
- Modify: `backend/tests/eval/golden_set.json`（可选加 1 条 `自定义课程` 冒烟，不强制判分）
- Modify: `docs/ai-learning/00-learning-contract.md` **不要改规则**；若需说明，只在文末加一句「产品侧自定义课程见 `docs/plans/2026-09-11-custom-learning-plan.md`，与本 track 进度文件无关」。

Steps:
- [ ] 跑全套学习相关测试：

```bash
cd backend
python tests/test_custom_learning_service.py
python tests/test_custom_learning_api.py
python tests/test_learning_progress.py
python tests/test_learning_api.py
python tests/test_learning_tools.py
python tests/test_plan_review_api.py
python tests/test_prompt_service.py
```

- [ ] 预期：全部 exit 0；无对真实 `docs/ai-learning/progress.json` 或开发库 `exam_agent.db` 的写入（测试必须用临时目录 / 临时 SQLite，抄现有测试的 env 注入方式）。
- [ ] 手工 curl（有 key 时）生成 Java 课，抽查 Day 1 Markdown 是否像 Java 而不是行测。

---

## 五、明确不做什么

- 不改 `DAY_SPECS`、不往 `docs/ai-learning/` 写 Java 课文、不让自定义翻页脚本去动 `progress.json`。
- 不把 `/api/plan/generate` 改成结构化课表；考公自由文本计划保留。
- 不做登录、不做多用户权限、不做 Alembic、不上向量库。
- 不对小测/练习做自动判分；与现有 Agent 学习一样，提交即过关。
- 不为 Java 练习在本仓库执行 `javac`（环境不可控，且会把产品课和仓库轨道再次绑死）。
- 不在一期做「根据掌握情况动态插天/删天」。
- 不新建 Next.js。

---

## 六、风险与实施顺序

| 风险 | 处理 |
|---|---|
| 大纲 JSON 不稳定 | 围栏剥离 + Pydantic + 一次修复重试；测试覆盖脏输出 |
| 一次生成 14 天正文超时 | 正文懒生成；读超时已是 120s，大纲 JSON 应远小于课文 |
| 公共 Prompt 把 Java 拉回考公 | 自定义模块 Prompt + 注入笔记放在 system prompt **最末**（现有 `build_system_prompt` 已保证 notes 在最后） |
| 两套进度工具互相误调 | 工具名加 `custom_` 前缀；hint 写清「仓库 Agent 课用旧三工具，自定义课用新三工具」 |
| 旧 SQLite 无新表 | `create_tables()` 只建缺失表，首次请求前 `create_app` 已调用 |

建议实施顺序：**Task 1 → 2 → 3 → 4 → 5 → 6 → 7**。2 和 3 可在同一 service 文件里连续做，但测试要先绿生成再绿翻页。Task 6 依赖 4 的 service 函数，Streamlit 与现有 Agent 学习一样**直接调 service**，不强制走 HTTP。
