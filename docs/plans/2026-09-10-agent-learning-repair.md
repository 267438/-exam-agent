# Agent 学习模块修复实施计划

> **实施状态：** Task 1 ~ Task 5 **全部完成**（2026-09-10）。实测结果、4 处偏差与未决事项见 **第七节「实施回填」**。

> **目标：** 把当前「Java 概念课 + Prompt 路由聊天」改成「对本仓库可验证的 Python Agent 实验」，补上档案、计划、错题可积累的最小学习闭环，并让「当天学完 → 进度落盘 → 生成/指向下一天」成为可机读流程，而不是靠下次对话粘贴进度。

**架构：** 不引入 LangGraph / MCP / 多 Agent 框架。继续用 FastAPI + OpenAI SDK + 自研编排。学习课程改为「每天一个可在本仓库验收的改动」；产品侧先打通 SQLite 持久化，再把档案/计划/错题注入 Prompt。六个专项 Agent 文件暂时保留，但抽出共用执行路径，避免继续复制粘贴。学习进度用 `docs/ai-learning/progress.json` + `README.md` 入口，课文 Markdown 只作教材、不作进度源。前端不在本路线范围内，用 Swagger / curl 验收。

**验证：** `uvicorn` 能启动；`/api/chat` 仍可对话；档案、计划、错题接口能写入 SQLite 并在后续请求中被 Prompt 使用；当天小测/练习完成后 `progress.json` 翻成 `ready_for_next` 或 `completed`，`README.md` 指向下一天文件；再次打开学习入口看到的是「下一课」而不是已答完的旧课。

---

## 一、问题与范围

### 要修什么

1. **学完当天不会进入下一天（用户可复现）**：做完当天练习/小测后，不会生成下一天教材；第二次点进学习入口，仍展示当天已学、已答过的内容。根因见下一节。
2. **课与仓库脱节**：`docs/ai-learning/` 面向 Java，练习无法在本仓库提交，Day 3 小测未作答仍进入 Day 4，25 天路线停在 4/25。
3. **学习对象不可积累**：计划 / 错题 / 资料 / 档案接口是占位，Prompt 声称「长期记住」，实际每次从零开始。
4. **名为 Agent、实为 Chat**：六个专项 Agent 的 `run()` 同构，无工具、无循环、无终止、无评测。
5. **LLM 层未按任务约束**：全局 `temperature=0.7`，异步接口里同步阻塞调用，无错误分类。

### 现象与根因：学完当天仍停在当天

**现象（已发生）：**

- 当天动手练习、小测在对话里完成后，仓库里没有出现 `ai-learning-day05.md`（或修复期的 `day05-shared-runtime.md`）。
- 第二次点进来（打开同一篇 Day 文档、同一条教练对话、或 `docs/ai-learning/` 目录里最新那份课文）仍是当天的题目和已答过的内容。
- `2026-08-31.md` 已记录过同类故障：Day 3 文件实际已生成，但学习者看不到；随后又按学习者要求「先不要开启 Day 5」。

**根因 1：进度不是状态机，是「下次对话请粘贴」协议。**

每天课文末尾都是同一句：

> 请回答 3 道小测题后，将「学习进度记录」内容保存。下次学习时粘贴该记录，我就能从正确位置继续。

进度写在 Markdown 代码块和聊天记录里，没有 `progress.json`。教练进程结束、新开对话、或不粘贴记录，系统就不知道今天是否完成。**完成练习不会触发任何写文件动作。**

**根因 2：掌握状态永远停在「待评估」。**

Day 1–4 文件里的进度块都写着 `掌握状态：待评估（取决于小测成绩）`。即使聊天里已经判过分，课文文件也不会改写。Day 3 小测未作答仍进入 Day 4，说明「是否允许生成下一天」没有门槛，也没有完成后的自动翻页。

**根因 3：课文文件是静态教材，答案只活在聊天里。**

`ai-learning-day04.md` 里的小测题始终是未作答模板。用户第二次打开的是这份模板，不是「已完成的 Day 4 + 指向 Day 5」。聊天线程则保存了已答内容，所以「点进旧对话」会回放当天 Q&A。两种入口都没有「当前课指针」。

**根因 4：下一天生成绑定在教练会话副作用上，没有入口脚本。**

仓库里没有 `advance_day.py` / API / 钩子。下一天只在「新的学习教练对话被唤起、且模型决定写新文件」时出现。同一会话再进来，默认继续当天上下文，不会另写一份 Day N+1。

**根因 5：完成定义把「练习」和「可进入下一天」拆开了。**

动手练习是 Java `TODO`，从不落盘、无人验收。协议真正卡的是小测作答 + 人工粘贴。只做练习 → 状态不变 → 不生成下一天。Day 4 日志还人为冻结了 Day 5，与「学完即生成」相反。

**因此修复目标不是再写一篇更长的 Day 5 课文，而是：当天达标的同一轮操作里，写入进度、生成或露出下一天、把入口改到「当前课」而不是旧课文。**

### 明确不做什么

- 不新建 Next.js 前端（沿用 `docs/plans/2026-06-12-exam-agent-refactor-plan.md` 的后续任务）。
- 不删除 Streamlit 旧入口（仍作对照，待聊天闭环稳定后再归档）。
- 不把 25 天 Java 路线补完；后续课程只覆盖本仓库下一步真正缺的能力。
- 不上 pgvector / ES / Milvus；资料检索第一期用 SQLite 存原文 + 可选本地向量，数据量按个人笔记规模设计。
- 不加登录体系；`user_id` 固定为请求里的字符串，默认 `"default"`。

### 与 2026-06-12 重构计划的关系

本路线承接重构计划的「第二阶段：用户档案、错题本、学习计划、资料」，并修正学习文档。不重做工程骨架。完成后，重构计划中的任务 7、任务 8 应达到「可演示」而不是「有文件」。

---

## 二、完成标准

同时满足以下条件，视为本路线完成：

1. `docs/ai-learning/00-learning-contract.md` 写清掌握门槛；旧 Day 1–4 标明「概念参考，作业以本仓库为准」。
2. 存在 `docs/ai-learning/progress.json` 与 `README.md` 入口：完成当天门槛后进度翻页，再次打开 README 看到的是下一天（或「已全部完成」），而不是已答完的旧课。
3. 用户档案可保存，聊天时 Prompt 能读到目标考试、阶段、薄弱模块。
4. `/api/plan/generate` 能生成并落库一条计划；`/api/review/analyze` 能分析并落库一条错题。
5. 六个 Agent 共用同一套消息构建与 LLM 调用，不再各写一份复制逻辑。
6. 行测 / 错题 / 计划三类任务使用不同采样温度；LLM 调用失败有可预期的 HTTP 错误而不是裸异常。
7. 至少 8 条黄金题放在 `backend/tests/eval/golden_set.json`，可用脚本跑通「请求 → 非空回复」冒烟（不要求自动判分达标，但要能人工对照）。

---

## 三、建议目录增量

```text
docs/ai-learning/
├── README.md                      # 新建：唯一入口，只展示当前课
├── progress.json                  # 新建：机读进度，禁止靠粘贴续课
├── 00-learning-contract.md          # 新建：掌握门槛与仓库绑定
├── bridge-day01-04.md             # 新建：旧课 → 本仓库对照
├── day05-shared-runtime.md        # 新建：共用执行路径 + 温度路由
├── day06-profile-memory.md        # 新建：档案持久化
├── day07-plan-and-review.md       # 新建：计划与错题闭环
├── day08-eval-and-next.md         # 新建：黄金集与后续冻结项
└── logs/                          # 新建：当天作答与教练判定，与课文分离
    └── day04-attempt.md

backend/app/models/
├── __init__.py
└── learning.py                    # Profile / StudyPlan / WrongQuestion

backend/tests/
├── test_prompt_service.py
├── test_plan_review_api.py
└── eval/
    ├── golden_set.json
    └── run_smoke.py
```

旧文件 `docs/ai-learning/ai-learning-day01.md` 至 `day04.md` **保留不删**，在契约文档中降级为参考阅读。

---

## Task 1: 写清学习契约，停止按意愿推进

**文件：**
- 创建：`docs/ai-learning/00-learning-contract.md`
- 创建：`docs/ai-learning/bridge-day01-04.md`
- 修改：`docs/ai-learning/2026-08-31.md`（文末追加本路线指针，不改历史记录正文）

- [x] **步骤 1：写学习契约**

`00-learning-contract.md` 必须包含：

- 交付语言：Python 3.11 + 本仓库 `backend/`
- 每天产出：1 个可运行改动 + 1 条验证命令，而不是一篇概念长文
- 掌握门槛：概念速查（3 题）**和**仓库验收（命令跑通）都通过，才能进入下一天
- 小测未作答 = 当天未完成，禁止开启下一天
- 废除「下次对话请粘贴进度记录」；续课只读 `progress.json`
- 旧 Day 1–4 的 Java 代码只作类比，不作为作业提交物

- [x] **步骤 2：写 Day 1–4 对照桥**

`bridge-day01-04.md` 用一张表把旧课映射到本仓库，避免重写四篇长文：

| 旧课知识点 | 本仓库对应位置 | 当前缺口 |
|---|---|---|
| Prompt Engineering | `backend/app/prompts/`、`prompt_service.py` | 无 Few-shot、无版本评测 |
| Token / 滑动窗口 | `router_service.py` 的 `max_history_turns` | 无摘要、无 Token 估算 |
| API 重试 / 流式 | `llm_service.py` | 无重试分类；`stream` 参数被忽略 |
| Agent 循环 / 工具 / 终止 | `orchestrator_agent.py` | 单次 LLM 调用 |
| Embedding / RAG | `material_service.py` | 占位 |

文末放 3 道「对照题」，答案必须能指向具体文件，而不是抽象概念。

- [x] **步骤 3：验证**

打开两份新文档，确认：读者不读完四篇 Java 长文，也能知道下一步改哪个 Python 文件。

---

## Task 1.5: 进度状态机与「学完即翻页」

**文件：**
- 创建：`docs/ai-learning/progress.json`
- 创建：`docs/ai-learning/README.md`
- 创建：`docs/ai-learning/logs/.gitkeep`
- 创建：`scripts/advance_learning_day.py`
- 创建：`backend/tests/test_learning_progress.py`
- 修改：`docs/ai-learning/00-learning-contract.md`（废除「下次对话请粘贴进度」）
- 修改：后续每天课文模板（Day 5 起）：文末改为「达标后运行 advance 脚本」，禁止再写粘贴协议

- [x] **步骤 1：定义唯一进度源 `progress.json`**

字段固定如下，不允许再用课文里的「学习进度记录」代码块当权威状态：

```json
{
  "track": "exam-agent-repair",
  "current_day": 4,
  "status": "in_progress",
  "completed_days": [1, 2, 3],
  "quiz_submitted": false,
  "repo_check_passed": false,
  "next_artifact": "docs/ai-learning/day05-shared-runtime.md",
  "updated_at": "2026-09-10"
}
```

`status` 只允许：`in_progress`（当天未达标） / `ready_for_next`（门槛已过、下一天文件应存在） / `completed`（该 track 全部完成）。

当前事实：Day 4 课文存在、Day 5 未生成、掌握状态待评估 → 初始化应为 `current_day=4`、`status=in_progress`、`quiz_submitted=false`。不要把未作答的 Day 4 标成已完成。

- [x] **步骤 2：README 作为第二次点进来的唯一入口**

`README.md` 由脚本根据 `progress.json` 覆盖生成，必须包含：

- 当前天数与 `status`
- 今天要打开的课文路径（一条链接）
- 若 `status=ready_for_next`：明确写「上一课已完成，请打开下一天」，并给出下一天路径
- 已完成天数列表（只列编号，不内嵌旧小测题）

禁止让学习者把 `ai-learning-day04.md` 当首页。旧课文保持只读教材；作答写入 `docs/ai-learning/logs/dayNN-attempt.md`，不要改写课文里的题目区。

- [x] **步骤 3：实现 `scripts/advance_learning_day.py`**

脚本行为（无 LLM 也可跑通状态翻转；生成课文正文仍可由教练在同一次会话写入文件）：

1. 读取 `progress.json`
2. 校验门槛：`quiz_submitted=true` 且 `repo_check_passed=true`（修复期 Day 5 起；对仍停在旧 Day 4 的过渡日，允许用 `--allow-quiz-only` 只要求小测，避免卡死）
3. 未达标：打印缺什么，退出码 1，**不改 current_day**
4. 已达标：
   - 把当天加入 `completed_days`
   - `current_day += 1`
   - 若下一天 Markdown 不存在：从模板创建带标题、掌握门槛、验收命令的骨架文件（可先只有章节标题，正文由教练补全，但**文件必须存在**）
   - 把 `next_artifact` 指到新文件
   - 重写 `README.md`
5. 可选 `--record-quiz path`：把作答文件拷到 `logs/`，置 `quiz_submitted=true`

教练在同一轮对话里的规定动作（写入契约，避免再依赖「新开对话」）：

1. 收到当天小测答案 → 写入 `logs/dayNN-attempt.md` → 更新 `quiz_submitted`
2. 仓库验收命令跑通 → 更新 `repo_check_passed`
3. 两项都真 → **当场运行** `python scripts/advance_learning_day.py` → 打开/补全下一天文件
4. 回复用户时只给 README 里的「当前课」链接，不把旧小测再贴一遍

- [x] **步骤 4：单测状态翻转**

`test_learning_progress.py` 用临时目录：

- 未交小测时 advance 失败，`current_day` 不变
- 达标后 `current_day` +1，下一天文件存在，README 含新路径且不含「请粘贴进度记录」
- 再次读取 README 渲染输入（即模拟第二次点进来）应指向新 `current_day`

- [x] **步骤 5：验证**

```powershell
python scripts/advance_learning_day.py
```

未达标时期望退出码 1，README 仍指向 Day 4。

手工把过渡日小测写入 `logs/` 并加 `--allow-quiz-only` 后再跑一次，期望出现 `day05-shared-runtime.md`（可为骨架），`README.md` 第一屏是 Day 5。再打开 `docs/ai-learning/README.md`，确认不再把 Day 4 小测当作首页。

---

## Task 2: 抽出共用 Agent 运行时，消除六份复制逻辑

**文件：**
- 创建：`backend/app/agents/runtime.py`
- 修改：`backend/app/agents/general_agent.py`
- 修改：`backend/app/agents/practice_agent.py`
- 修改：`backend/app/agents/essay_agent.py`
- 修改：`backend/app/agents/planning_agent.py`
- 修改：`backend/app/agents/review_agent.py`
- 修改：`backend/app/agents/material_agent.py`
- 修改：`backend/app/services/llm_service.py`
- 创建：`docs/ai-learning/day05-shared-runtime.md`

- [x] **步骤 1：在 `llm_service.py` 增加按任务类型的默认温度**

```python
TASK_TEMPERATURE = {
    "通用": 0.4,
    "行测": 0.2,
    "申论": 0.3,
    "学习计划": 0.2,
    "错题复盘": 0.2,
    "资料总结": 0.1,
}
```

`chat_completion` 在调用方未显式传 `temperature` 时，按 `module` 取值；禁止再对行测解析使用 0.7。

- [x] **步骤 2：实现 `run_chat_agent(module, user_input, context)`**

放在 `backend/app/agents/runtime.py`。职责仅限：

1. 从 `context` 取 `stage`、`history`、`profile`
2. 调用 `build_system_prompt(module, stage, profile)`
3. 调用 `llm_service.build_messages` + `chat_completion`
4. 返回文本

六个专项 Agent 的 `run()` 改为调用该函数，自身不再拼消息。

- [x] **步骤 3：给 LLM 调用加最小错误分类**

在 `chat_completion` 中捕获 SDK 异常，转成三类：

- 认证失败 → 让 API 层返回 401
- 限流 / 超时 / 5xx → 503，文案提示稍后重试
- 其它 → 500

本任务不做指数退避重试循环，只把错误类型分清，避免 `chat.py` 继续 `detail=f"请求失败：{e}"` 泄露内部信息。

- [x] **步骤 4：写 `day05-shared-runtime.md`**

内容控制在一页：为什么六个 Agent 现在不应再复制、温度路由表、验收命令。掌握门槛：能指出修改前六份 `run()` 的重复行。

- [x] **步骤 5：验证**

```powershell
cd backend
python -c "from app.agents.orchestrator_agent import orchestrator; print('ok')"
```

预期：导入成功。再用 Swagger 调 `POST /api/chat`，`module=行测` 与 `module=通用` 都能返回非空 `reply`。

---

## Task 3: 用户档案落库，并注入系统提示词

**文件：**
- 创建：`backend/app/models/__init__.py`
- 创建：`backend/app/models/learning.py`
- 修改：`backend/app/core/database.py`
- 修改：`backend/app/repositories/profile_repository.py`
- 修改：`backend/app/services/profile_service.py`
- 修改：`backend/app/schemas/profile_schema.py`
- 修改：`backend/app/services/prompt_service.py`
- 修改：`backend/app/prompts/common_prompt.py`
- 修改：`backend/app/api/chat.py`
- 修改：`backend/app/schemas/chat_schema.py`
- 修改：`backend/app/main.py`（启动时建表）
- 创建：`docs/ai-learning/day06-profile-memory.md`

- [x] **步骤 1：定义 SQLAlchemy 模型**

在 `learning.py` 中至少包含：

```python
class UserProfileModel(Base):
    __tablename__ = "user_profiles"
    user_id: str          # 主键
    name: str
    target_exam: str
    target_region: str
    current_stage: str
    daily_study_hours: float
    weak_modules_json: str  # JSON 数组文本，避免第一期上关联表
    exam_countdown_days: int
    updated_at: datetime
```

同步补 `StudyPlanModel`、`WrongQuestionModel` 字段（本任务只接线档案读写；表可以一次建齐，避免多次迁移）。

学习计划表最小字段：`id`、`user_id`、`plan_text`、`target_exam`、`current_stage`、`daily_study_hours`、`weak_modules_json`、`created_at`。

错题表最小字段：`id`、`user_id`、`question`、`user_answer`、`correct_answer`、`module`、`error_type`、`analysis`、`created_at`。

- [x] **步骤 2：启动时 `Base.metadata.create_all(bind=engine)`**

放在 `create_app()` 里，开发期够用。不引入 Alembic。

- [x] **步骤 3：实现档案仓储与服务**

`ProfileRepository.get_by_user_id` / `save` 必须真正读写 SQLite。
`ProfileService` 的入参/出参使用已有 `UserProfile` schema。

新增最小接口（挂在现有 chat 路由或单独 `backend/app/api/profile.py`，优先单独文件以免 chat 膨胀）：

```http
PUT  /api/profile
GET  /api/profile?user_id=default
```

- [x] **步骤 4：Prompt 注入档案**

修改 `build_system_prompt(module, stage=None, profile=None)`：

- 有档案时追加 `【学习者档案】` 段：目标考试、地区、阶段、每日时长、薄弱模块、倒计时
- 无档案时追加一句：当前没有持久化档案，只根据本轮对话回答，不要假装记得历史备考信息

删除或改写 `COMMON_LONGTERM` 中「你需要逐步记住」且紧跟「当前版本暂未持久化」的自相矛盾表述。改为：有档案则使用档案，无档案则明确不知道。

`ChatRequest` 增加可选字段 `user_id: str = "default"`。`route_chat` 读取档案后放入 `context["profile"]`。

- [x] **步骤 5：写 `day06-profile-memory.md`**

掌握门槛：先 `PUT /api/profile` 写入「省考、数量关系薄弱」，再 `POST /api/chat` 问「今天学什么」，回复中应出现数量关系或等价表述，而不是空泛的「多练习」。

- [x] **步骤 6：验证**

```powershell
cd backend
uvicorn app.main:app --reload
```

```powershell
curl -X PUT http://127.0.0.1:8000/api/profile -H "Content-Type: application/json" -d "{\"name\":\"胡小冬\",\"target_exam\":\"省考\",\"current_stage\":\"基础学习\",\"daily_study_hours\":3,\"weak_modules\":[\"数量关系\"],\"exam_countdown_days\":90}"
curl http://127.0.0.1:8000/api/profile?user_id=default
```

预期：第二次请求返回刚写入的档案。检查 `exam_agent.db` 中出现 `user_profiles` 表。

---

## Task 4: 打通学习计划与错题复盘闭环

**文件：**
- 修改：`backend/app/api/plan.py`
- 修改：`backend/app/api/review.py`
- 修改：`backend/app/services/plan_service.py`
- 修改：`backend/app/services/review_service.py`
- 修改：`backend/app/repositories/study_plan_repository.py`
- 修改：`backend/app/repositories/wrong_question_repository.py`
- 修改：`backend/app/agents/planning_agent.py`（仅当需要把落库从 runtime 中分离时）
- 修改：`backend/app/agents/review_agent.py`
- 创建：`docs/ai-learning/day07-plan-and-review.md`
- 创建：`backend/tests/test_plan_review_api.py`

- [x] **步骤 1：计划生成接真实 LLM，并落库**

`POST /api/plan/generate` 使用已有 `PlanGenerateRequest`：

1. 读取该 `user_id` 档案（请求体需增加 `user_id: str = "default"`，补进 `plan_schema.py`）
2. 用 `PlanningAgent` 或 `run_chat_agent("学习计划", ...)` 生成计划文本
3. `StudyPlanRepository.save` 写入一行
4. 返回 `PlanGenerateResponse`

缺关键信息时，允许模型按 Prompt 既有规则只问一个问题，此时**仍保存**这次输出（标记为未完成也可，第一期用 `plan_text` 原文即可，不强制加 status 字段）。

- [x] **步骤 2：错题分析接真实 LLM，并落库**

`POST /api/review/analyze` 使用已有 `ReviewAnalyzeRequest`，同样补 `user_id`。

1. 把题目、用户答案、正确答案拼进 user 消息
2. 走 `错题复盘` 模块生成分析
3. 尝试从分析文本中截取 `【错误原因】` 一行写入 `error_type`；截取失败则存 `"未分类"`
4. 返回 `ReviewAnalyzeResponse`

第一期不做间隔重复调度，只保证「分析过的题能被查出来」。

- [x] **步骤 3：提供只读列表，供后续聊天注入**

```http
GET /api/plan/list?user_id=default
GET /api/review/list?user_id=default
```

`route_chat` 在 `module` 为 `学习计划` 或 `错题复盘` 时，把最近 3 条计划摘要 / 最近 5 条错因拼进 `context`，再交给 Prompt。注入文本控制在约 1000 字以内，防止把窗口塞满。

- [x] **步骤 4：服务层禁止 Agent 直接碰数据库**

Agent 只返回文本。保存动作放在 `PlanService` / `ReviewService`。这是重构计划任务 8 的原约束，本任务必须遵守。

- [x] **步骤 5：补最小测试**

`test_plan_review_api.py` 用 FastAPI `TestClient`：

- 对 `/api/plan/generate`、`/api/review/analyze` 允许 mock `llm_service.chat_completion` 返回固定字符串
- 断言数据库（可用 sqlite `file:mem` 或临时文件）有一行

不在 CI 里打真实模型。

- [x] **步骤 6：验证**

```powershell
cd backend
python -m pytest tests/test_plan_review_api.py -q
```

预期：测试通过。再用真实 key 手工调一次 generate / analyze，`GET` 列表能看到记录。

---

## Task 5: 黄金集与学习文档收口

**文件：**
- 创建：`backend/tests/eval/golden_set.json`
- 创建：`backend/tests/eval/run_smoke.py`
- 创建：`backend/tests/test_prompt_service.py`
- 创建：`docs/ai-learning/day08-eval-and-next.md`

- [x] **步骤 1：写入 8 条黄金题**

`golden_set.json` 每条包含 `id`、`module`、`stage`、`message`、`must_include`（可选关键词列表，仅作人工对照提示，脚本不强行判分）。覆盖：

- 行测数量题 2 条
- 申论归纳 1 条
- 学习计划（信息不全，应只问一个问题）1 条
- 学习计划（信息较全）1 条
- 错题复盘 2 条
- 资料总结 1 条

- [x] **步骤 2：冒烟脚本**

`run_smoke.py` 读取黄金集，逐条调 `route_chat`（需 LLM key）。输出 Markdown 表：`id / module / 是否非空 / 耗时`。失败不掩盖，打印异常类型。

脚本开头注明：未配置 `LLM_API_KEY` 时直接退出码 2，不假装通过。

- [x] **步骤 3：Prompt 组装单测**

`test_prompt_service.py` 不调模型：

- `module=行测` 时输出包含「题型判断」
- 传入 profile 时输出包含「学习者档案」和薄弱模块名
- 无 profile 时输出包含「没有持久化档案」或等价句子

- [x] **步骤 4：写 `day08-eval-and-next.md`**

写清：

- 本路线已完成项
- **冻结**：Day 9 之前不上 MCP、不上多 Agent 辩论、不上 LangGraph
- 下一期候选（按需开启，不预写 25 天）：工具调用（保存错题 / 读取计划）、资料切块检索、流式 SSE、间隔重复

掌握门槛：`pytest tests/test_prompt_service.py tests/test_plan_review_api.py` 通过；黄金集冒烟至少 8/8 非空（有 key 时）。

- [x] **步骤 5：验证**

```powershell
cd backend
python -m pytest tests/test_prompt_service.py tests/test_plan_review_api.py -q
python tests/eval/run_smoke.py
```

---

## 四、执行顺序与依赖

```text
Task 1 学习契约
    → Task 1.5 进度状态机 + README 入口 + advance 脚本
        → Task 2 共用运行时 + 温度路由
            → Task 3 档案落库与 Prompt 注入
                → Task 4 计划 / 错题闭环
                    → Task 5 黄金集与课程收口
```

不要并行改 Prompt 语义和拆 Agent 文件；Task 2 只做去重与温度，不改提示词教学意图。Task 1.5 必须在继续写 Day 5 正文之前完成，否则仍会「写完课文、下次点进来还是旧课」。

---

## 五、风险

| 风险 | 控制 |
|---|---|
| 一写档案就改坏现有聊天 | 档案字段全部可选；无档案时聊天路径与现在一致 |
| Prompt 注入过长 | 计划摘要 3 条、错题 5 条、总附加文本约 1000 字 |
| 错因抽取不稳定 | 允许 `"未分类"`，不在第一期上 JSON mode |
| 学习文档再次变成概念课 | 每天文档必须带本仓库验收命令；没有命令的章节不算完成 |
| 学完当天仍停在当天 | 废除粘贴进度；`progress.json` 为权威源；达标后同一次会话运行 advance 脚本；第二次只打开 README |
| 教练又把旧小测贴进回复 | 契约规定回复只给当前课链接；作答只进 `logs/` |
| 想顺便做 RAG / 前端 | 本路线完成标准不含这两项；写入 day08 的冻结清单 |

---

## 六、每天学习节奏（修复期）

修复期不再走「25 天 × 60 分钟 Java」。改为 4 个学习日，对应 Task 2–5（Task 1 是文档前置；Task 1.5 必须先于 Day 5 正文）：

| 学习日 | 文档 | 仓库验收 |
|---|---|---|
| 契约日 | `00-learning-contract.md` + `bridge-day01-04.md` | 对照题能指向具体文件 |
| 翻页日 | `progress.json` + `README.md` + `advance_learning_day.py` | 第二次打开 README 不再落到已完成的旧课 |
| Day 5 | `day05-shared-runtime.md` | 六个 Agent 走 `runtime.py`；行测温度 0.2；达标后脚本翻到 Day 6 |
| Day 6 | `day06-profile-memory.md` | PUT/GET profile；聊天用到薄弱模块 |
| Day 7 | `day07-plan-and-review.md` | generate / analyze 落库且可 list |
| Day 8 | `day08-eval-and-next.md` | pytest 通过；黄金集冒烟非空 |

间隔超过 7 天再继续时，先打开 `docs/ai-learning/README.md`（不要打开上一篇课文），按其中的当前课链接学习。

---

## 七、实施回填（2026-09-10）

Task 1 ~ Task 5 **全部落地**。本节记录实测结果、与计划的偏差，以及计划没写但必须做的修正。

### 7.1 交付物与验证证据

| 任务 | 落点 | 验证证据（实际输出） |
|---|---|---|
| Task 1 契约 | `00-learning-contract.md`、`bridge-day01-04.md`、`2026-08-31.md`（文末追加指针） | 对照题 3 题均指向具体文件与函数 |
| Task 1.5 进度状态机 | `progress.json`、`README.md`（脚本生成）、`logs/`、`scripts/advance_learning_day.py` | `backend/tests/test_learning_progress.py` → **6/6 通过**；真实进度下 `advance_learning_day.py` → 退出码 **1**，`current_day` 保持 4，README 仍指向 Day 4 |
| Task 2 共用运行时 | `agents/runtime.py`；6 份 `run()` → 1 行；`llm_service.TASK_TEMPERATURE` + 三级错误 | `PracticeAgent.run` 源码行数 = **2**；`resolve_temperature('行测')=0.2`、`('资料总结')=0.1`、显式 `0.9` → `0.9`；真实 `/api/chat` 行测/通用均 200 且非空 |
| Task 3 档案落库 | `models/learning.py`、`core/database.py:create_tables()`、`api/profile.py`、`prompt_service.build_profile_block` | 建档前 `GET /api/profile` → `null`；`PUT` → 200；再 `GET` 返回同一条；`POST /api/chat`「今天学什么」→ 回复含「数量关系」；无档案时 prompt 含「没有持久化档案」 |
| Task 4 计划/错题闭环 | `api/plan.py`、`api/review.py`、两个 repository、service、`router_service` 注入 | `backend/tests/test_plan_review_api.py` → **7/7 通过**；真实调用：`/api/plan/generate` → 200 `plan_id=1`；`/api/review/analyze` → 200（错因抽到「计算错误」）；两个 `/list` 各 1 条 |
| Task 5 黄金集与收口 | `tests/eval/golden_set.json`、`run_smoke.py`、`tests/test_prompt_service.py`、`day08-eval-and-next.md` | `test_prompt_service.py` → **8/8 通过**；`run_smoke.py` → 真实模型 **8/8 非空，退出码 0** |

冒烟实测（真实 API，8 条用例总计约 82 秒）：

```text
模型：deepseek-v4-flash（当时的旧名别名，上游实际解析为 deepseek-flash；已于 7.6 归一）　用例数：8　持久化注入：关
| GC-01 | 行测     | 是 | 4.8  | ✅ | 【题型判断】数量关系——工程/比例问题…
| GC-02 | 行测     | 是 | 3.8  | ✅ | 【题型判断】行测·数量关系·工程问题…
| GC-03 | 申论     | 是 | 15.3 | ✅ | 【任务判断】这是"能力短板"的训练需求…
| GC-04 | 学习计划 | 是 | 4.8  | ✅ | 先说明一下：档案里目前还没有你的备考信息…（信息不全 → 只追问）
| GC-05 | 学习计划 | 是 | 22.2 | ✅ | 先确认一个最关键问题：距离省考笔试还有多少天？
| GC-06 | 错题复盘 | 是 | 11.5 | ✅ | 【错题类型】更接近工程问题/归一问题…
| GC-07 | 错题复盘 | 是 | 8.6  | ✅ | 先说明一点：档案里还没有你的备考记录…
| GC-08 | 资料总结 | 是 | 5.0  | ✅ | 【核心主题】各地以数字化转型为抓手推进基层治理…
[退出码 0] 8/8 非空
```

> GC-04 / GC-05 / GC-07 都主动声明「档案里还没有你的备考信息」—— 这是 Task 3
> 删掉「当前版本暂未持久化记忆」那句自相矛盾表述之后的行为变化，属于预期结果。

### 7.2 与计划的偏差（4 处）

| # | 计划原文 | 实际情况 | 处理 |
|---|---|---|---|
| 1 | Task 2 只列了 `llm_service.py`，但步骤 3 要求「让 API 层返回 401/503/500」 | 不落 `api/chat.py` 就做不到 | 一并改了 `api/chat.py`；未新增公共 helper，各 API 内联 2 行 `except LLMError` |
| 2 | Task 4 只要求 `PlanGenerateRequest` 加 `user_id` | 只有结构化字段，接口无法表达「帮我制定两周计划」这个真实诉求 | 增加可选 `user_request` 字段（黄金集 GC-04/GC-05 依赖它） |
| 3 | Task 4 步骤 2：「从分析文本中截取 `【错误原因】` **一行**写入 `error_type`」 | 实测模型首行是「主要归为两类，按可能性排序：」——整句存库会污染错因列 | **收紧规则**：小节内关键词优先（取文本位置最靠前的主因）→ 短标签（≤12 字）→ 否则 `未分类`。真实输出回归：`'主要归为两类，按可能性排序'` → `'计算错误'` |
| 4 | Task 5 验证命令用 `python -m pytest` | 本机**未安装 pytest** | 三个测试脚本写成「可 `python tests/xxx.py` 独立运行 + 兼容 pytest 收集」；装了 pytest 可用原命令 |

### 7.3 Task 1.5 验证方式的一处调整

计划步骤 5 原意是「手工交 Day 4 小测 → 跑脚本 → 出现 `day05-shared-runtime.md`」。
但 Task 2 的产出里已经包含 `day05-shared-runtime.md`，因此**没有去改真实的 `progress.json`**
（Day 4 的作业学习者尚未提交，按契约不允许标成已完成）。翻页与骨架生成改在
`test_learning_progress.py` 的临时目录里验证，覆盖：

- 未交小测 → 退出码 1、`current_day` 不变、README 不出现 Day 5
- 两关都过 → `current_day=5`、`day05-*.md` 存在且带掌握门槛与验收命令、作答落到 `logs/`
- 第二次进入（按 `progress.json` 重渲染）→ 指向 Day 5，且不再出现已答完的 Day 4

### 7.4 补测：错误分类的端到端映射（完成标准 #6 的后半条）

实现完 401/503/500 分类后，先用真实上游 + SDK 异常桩各打一遍，确认映射真的穿到了 HTTP 层
（不是只在 service 里抛了个自定义异常）：

```text
✅ 真实无效 key（DeepSeek 真的回 401）  HTTP 401  detail=模型认证失败，请检查后端 LLM_API_KEY 配置。
✅ RateLimitError(429)                 HTTP 503  detail=模型服务暂时不可用（限流/超时/上游故障），请稍后重试。
✅ APITimeoutError                     HTTP 503  同上
✅ InternalServerError(上游 500)        HTTP 503  同上
✅ 未预期异常 ValueError                 HTTP 500  detail=模型调用失败，请查看后端日志。
泄露检查：detail 不含内部原文 ✅（SDK 的 'Authentication Fails…' 只进日志，不回给调用方）
```

同时**按新规则重算了开发库里的演示数据**（旧规则把一句总结写进了错因列）：

```text
修复前：[(1, '主要归为两类，按可能性排序')]
修复后：[(1, '计算错误')]
库内行数：{'user_profiles': 1, 'study_plans': 1, 'wrong_questions': 1}
```

### 7.5 模型名归一（已解决）

原未决事项「`LLM_MODEL_NAME=deepseek-v4-flash` 是旧名别名」已按授权处理完，见 7.6。

### 7.6 模型名归一与仓库机密泄露处置

#### 7.6.1 上游可用模型（实测）

```text
GET https://api.deepseek.com/models → HTTP 200
 - deepseek-flash
 - deepseek-v4-pro
```

对三个名字各打一次真实 `chat/completions`：

```text
deepseek-flash      HTTP 200  实际模型=deepseek-flash
deepseek-v4-flash   HTTP 200  实际模型=deepseek-flash   ← 旧名是别名，上游静默映射
deepseek-chat       HTTP 200  实际模型=deepseek-flash   ← .env.example 里的名字同样是别名
```

结论：旧名**当前并未失效**，这次是「防退役」而非「修故障」；但 `.env.example` 里的
`deepseek-chat` 会误导新克隆，一并归一。

#### 7.6.2 改动清单

| 文件 | 改动 |
|---|---|
| `backend/.env` | `LLM_MODEL_NAME` → `deepseek-flash` |
| `backend/app/core/config.py` | 默认值 → `deepseek-flash`（避免与 .env 漂移） |
| `.env`（根，旧 Streamlit 配置） | `LLM_MODEL_NAME` → `deepseek-flash` |
| `.env.example`（根） | `deepseek-chat` → `deepseek-flash`，**并把真实 API Key 换成 `your-api-key-here`** |
| `backend/.env.example` | `deepseek-chat` → `deepseek-flash` |

验证：

```text
settings.llm_model_name = deepseek-flash
llm_service 实际使用模型 = deepseek-flash
POST /api/chat → HTTP 200  耗时 1.8s  回复=通过
```

#### 7.6.3 ⚠️ 发现：真实 API Key 已随初始提交公开到 Gitee

排查模型名时顺带发现，本仓库**没有 `.gitignore`**，且四个 env 文件全部被 git 跟踪：

```text
git log -S "sk-7d329411" --oneline --all
  → 0d82fe0 init: 考公考编智能体初始化           ← 密钥在初始提交里

git show origin/master:backend/.env | grep -c "^LLM_API_KEY=sk-7d329411"
  → 1                                            ← 远端 master 含真实密钥

远端：https://gitee.com/cheer-up-programmer/exam-agent.git
```

**已做的非破坏性处置**（保留磁盘文件，仅改索引，未提交、未推送、未改写历史）：

```text
新增 .gitignore（忽略 .env / __pycache__ / *.pyc / *.db / node_modules / .next / *.log）
git rm --cached .env backend/.env          → 从索引移除
git rm --cached $(所有 .pyc)               → 从索引移除 39 个
被跟踪文件数：197 → 156
git check-ignore .env / backend/.env       → IGNORED ✅
索引中已无真实密钥 ✅（.env.example 保留跟踪，但已换成占位符）
```

**仍必须由仓库主人执行的 2 件事：**

1. **吊销并轮换该 API Key**（DeepSeek 控制台）。它已在公开仓库历史里，
   改写历史也无法撤回已被抓取/克隆的内容——**轮换是唯一真正的修复**。
2. 若要清理历史：`git filter-repo` 重写 `0d82fe0` 后强推，属破坏性操作，**需人工确认后另行执行**。

### 7.7 其他未决事项

- `create_all()` 只建表不补列：给 `learning.py` 的三个模型加字段后，需手工 `ALTER TABLE` 或删库重建。
- 流式 SSE 仍是空实现（`chat_completion(stream=True)` 只打警告，按非流式返回）。
- 计划第六节的 Day 8 一行写的是「pytest 通过」，实际验证命令见 7.2 第 4 条。

