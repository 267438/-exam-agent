# 自定义学习计划设计规格

> **目标：** 在现有考公 Agent / 大模型学习之外，新增独立的「自定义课程」能力：
> 用户给出主题（可选附资料），大模型生成学习大纲，用户确认后按天学习；
> 当天讲义与小测按需生成，小测达到 2/3 才解锁下一天；支持对本课做检索增强问答。
>
> **架构决策：** 独立模块、独立数据表、独立路由。复用分层与前端组件模式，
> **不改** `ai_learning_*` 三张表、`study_plans`、`docs/ai-learning/`。
>
> **文档日期：** 2026-09-12　| **版本：** v1　| **前置阅读：** `AGENTS.md`、`CHANGELOG.md` 第 1.5 / 2 / 四节、CHG-010
>
> **实施状态：** 规格待用户审阅。本文件是设计规格，尚未落地代码。
> 批准后由 writing-plans 技能拆成实施方案（`docs/plans/`）。

---

## 一、问题与范围

### 1.1 要解决的问题

现有两套「学」都绑死了领域：

| 现有能力 | 能做什么 | 做不到什么 |
|---|---|---|
| `study_plans` + PlanningAgent | 按考公画像生成 7 天任务清单 | 不是课程；无讲义、无小测、无按天解锁 |
| `/ai-learning` | 平台课程（Day1–4）的讲义 / 小测 / 门控 / 检索问答 | 课程内容来自只读笔记，用户不能自定主题 |

用户需要第三条路径：例如「学 Java 基础」→ 生成该主题的计划 → 按计划学。

### 1.2 已确认的产品决策

| 项 | 决策 |
|---|---|
| 学习深度 | 先出大纲，学到哪一天再生成当天讲义 + 小测 |
| 材料来源 | 混合：有资料基于资料；无资料纯模型生成 |
| 与大模型学习关系 | 可同时多门自定义课，每门独立进度；大模型学习第一期不合并 |
| 推进规则 | 当天小测 **≥ 2/3** 才解锁下一天（与大模型学习的「满分才过」不同，刻意区分） |
| 大纲确认 | 预览后确认才开始学；第一期不可改大纲，不满意则草稿态重新生成 |
| 教练问答 | 要。检索本课全部已生成内容 + 资料；prompt 禁止超前教学 |
| 架构 | 独立模块（方案 A），新表新路由，复用 Markdown / 看板布局模式 |

### 1.3 做 / 不做（第一期）

**做：**

- 课程 CRUD（创建时生成大纲、草稿重生成、确认开课、列表、详情、删除）
- 按天按需生成讲义 + 3 道选择题，持久化后可重复阅读 / 重复作答同一套题
- 进度门控：`max_unlocked_day` 由「已通过天数」推导
- 本课 BM25 检索问答（SSE），索引与大模型学习隔离
- 前端：`/courses` 列表、`/courses/new` 创建、`/courses/[id]` 看板
- 多用户隔离：身份只来自 `get_current_user`；他人课程一律 404

**不做：**

- 不把大模型学习收成「平台课」；不给 `ai_learning_*` 加 `course_id`
- 不改考公 `study_plans` / PlanningAgent 语义
- 不支持确认后改大纲、不支持未通过天「重新生成讲义」按钮（生成失败可重试除外）
- 不做 PDF / 图片 / multipart 上传（资料只走 JSON 文本：粘贴或前端读 `.md` / `.txt`）
- 不做间隔复习表、不写入 `wrong_questions`
- 不做归档 / 完成态专接口（可用删除；`completed` 仅在最后一天通过后由系统写入）
- 不引入 LangChain、向量库、新 npm / PyPI 依赖
- 不回写 `docs/ai-learning/`

---

## 二、模块边界

```text
                    ┌─────────────────────────────────────────┐
  考公域（不动）      │ /chat  /api/plan  study_plans           │
                    └─────────────────────────────────────────┘
                    ┌─────────────────────────────────────────┐
  平台课（不动）      │ /ai-learning  ai_learning_*  公共 chunk │
                    └─────────────────────────────────────────┘
                    ┌─────────────────────────────────────────┐
  本模块（新增）      │ /courses  /api/custom-courses            │
                    │ custom_course / material / chunk         │
                    │ lesson / progress                        │
                    │ CustomCourseRetriever（按 user+course 分桶）│
                    └─────────────────────────────────────────┘
```

三条域只在「当前登录用户」这一点相交。自定义课的检索语料 **不得** 进入大模型学习的 BM25 桶，反之亦然（CHG-010：不同语料的 idf 不可比，混排会系统性偏斜）。

分层仍走既有约定：

```text
API（鉴权、查库、组纯数据 context）
  → Service（生成 / 判分 / 检索）
    → Repository
    → Agent / llm_service（不碰 Session）
```

流式问答的生成器内不得出现 ORM 对象。

---

## 三、产品闭环

```text
创建（topic + 可选资料/程度/天数提示）
  → 解析资料为 material + chunk
  → LLM 生成大纲（status=draft）
  → 用户预览：确认 | 重新生成大纲 | 删除草稿
  → 确认（status=active，大纲与资料冻结，Day 1 可学）
  → 打开 Day N 讲义：无则同步生成并落库
  → 小测（固定 3 题，答案不提前下发）
      ≥2 分 → 该天 passed，解锁 N+1
      ≤1 分 → 留在当天，再测仍是同一套题
  → 侧栏问答：检索本课资料 + 全部已生成讲义；prompt 禁止讲锁定期内容
  → 最后一天通过 → status=completed
```

状态机：

| status | 含义 | 允许的操作 |
|---|---|---|
| `draft` | 已有大纲，未开课 | 预览、重新生成大纲、确认、删除 |
| `active` | 已开课 | 读讲义、小测、问答、删除 |
| `completed` | 最后一天已通过 | 只读复习（讲义/问答/再看题）、删除 |

非法迁移返回 409：例如对 `active` 再确认、对 `active` 重生成大纲。
`completed` 允许再交卷以更新该天分数展示，但不得把 `status` 改回 `active`，也不得回退 `max_unlocked_day`。

---

## 四、数据模型

五张新表（course / material / chunk / lesson / progress）。全部带 `user_id`（用户名，`String(50)`，与 CHG-010 一致）。
**不改既有表**；启动时 `create_all()` 会建缺失表。

> ⚠️ **订正（CHG-020，2026-09-13）**：原文写「因此不走 `sync_schema` 补列」——该结论只对**建表**成立。
> CHG-020 给已在运行的 `custom_course` 加了 `description` / `learner_identity` 两列，
> **确实走了 `python -m scripts.sync_schema`**（`create_all()` 不会给已存在的表补列）。
> 今后对本模块的既有表加字段，一律按此流程补列。

### 4.1 `custom_course`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | int PK | 课程 ID |
| `user_id` | str, index | 属主，必填 |
| `topic` | text | 用户原始需求，如「Java 基础」 |
| `title` | str(200) | LLM 生成的课程名，预览时展示 |
| `level` | str(20) | `beginner` / `intermediate` / `advanced`；用户未填则 LLM 按 beginner 假设，写入 `assumptions` |
| `target_days` | int, nullable | 用户提示的天数；未填则由模型决定 |
| `daily_minutes` | int, nullable | 用户提示的每日分钟数；未填则假设 45，写入 `assumptions` |
| `description` | text, not null, default `''` | **CHG-020**：选填的课程描述（想从这门课得到什么），≤500 字；空串=未提供 |
| `learner_identity` | text, not null, default `''` | **CHG-020**：选填的自我身份/背景（在职/应届、基础、每日投入），≤500 字；空串=未提供 |
| `source_mode` | str(20) | `llm`（无资料）或 `materials`（创建时带了资料） |
| `status` | str(20) | `draft` / `active` / `completed` |
| `outline` | JSON | 锁定后的大纲，见 §5.1；草稿可被重生成覆盖 |
| `assumptions` | JSON list | 模型声明的假设 |
| `follow_up_question` | text | 信息不足时的一句追问；不阻塞确认 |
| `raw_outline_llm` | text | 大纲原始 JSON，便于追溯 |
| `confirmed_at` | datetime, nullable | 确认开课时间 |
| `created_at` / `updated_at` | datetime | |

索引：`(user_id, status)`、`(user_id, created_at)`。

`outline` 用 JSON 而不拆 `outline_days` 表：确认后大纲只读，详情接口总是整份加载。

### 4.2 `custom_course_material`

用户在 **创建时** 提交的原文。确认后冻结，第一期不可再追加。

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | int PK | |
| `course_id` | int FK → custom_course.id ON DELETE CASCADE | |
| `user_id` | str | 冗余，隔离查询不依赖 join |
| `name` | str(200) | 显示名，粘贴为 `粘贴-1`，文件为原文件名 |
| `content` | text | 全文 |
| `char_count` | int | |
| `created_at` | datetime | |

约束：单条 ≤ 80_000 字符；单课合计 ≤ 3 条且合计 ≤ 200_000 字符；仅 UTF-8 文本。

### 4.3 `custom_course_chunk`

本课检索单元。与 `ai_learning_chunk` **分表**，避免污染平台课索引。

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | int PK | |
| `course_id` | int FK CASCADE | |
| `user_id` | str | 属主 |
| `origin` | str(20) | `material` / `lesson` |
| `day` | int, nullable | 资料为 NULL；讲义为对应 Day |
| `section_type` | str(20) | `knowledge` / `exercise` / `question` / `material` |
| `seq` | int | 同 origin 内顺序 |
| `title` | str(300) | |
| `content` | text | |
| `anchor` | str(200) | 稳定键，见下 |
| `char_count` | int | |
| `created_at` | datetime | |

唯一约束：`(course_id, anchor)`。

锚点规则：

- 资料：`material:{material_id}:{seq}`
- 讲义知识点：`day{N}:knowledge:{seq}`
- 讲义练习：`day{N}:exercise:1`
- 小测题：`day{N}:question:{seq}`（入库但不参与问答检索，与平台课一致）

### 4.4 `custom_course_lesson`

按天生成的讲义 + 小测。`(course_id, day)` 唯一。

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | int PK | |
| `course_id` | int FK CASCADE | |
| `user_id` | str | |
| `day` | int | 1..outline.total_days |
| `status` | str(20) | `generating` / `ready` / `failed` |
| `lesson_markdown` | text | 给前端阅读的正文，**不含答案** |
| `knowledge_points` | JSON list | |
| `quiz` | JSON | 含 `answer` / `explanation`，仅服务端使用 |
| `raw_llm_output` | text | |
| `error_message` | text | `failed` 时的原因 |
| `generating_started_at` | datetime, nullable | 用于崩溃后超时回收，见 §5.3 |
| `created_at` / `updated_at` | datetime | |

### 4.5 `custom_course_progress`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | int PK | |
| `course_id` | int FK CASCADE | |
| `user_id` | str | |
| `day` | int | |
| `quiz_score` | int, nullable | 0..3，整数（对一题得 1 分） |
| `quiz_total` | int | 恒为 3 |
| `quiz_taken` | bool | |
| `passed` | bool | `quiz_score >= 2` |
| `answers` | JSON | 最近一次提交，便于复盘展示 |
| `studied_at` | datetime, nullable | 首次成功返回讲义的时间 |
| `created_at` / `updated_at` | datetime | |

唯一约束：`(user_id, course_id, day)`。

### 4.6 推导字段（不落库）

```text
max_unlocked_day = max({day | passed}) 或 0
可学当天 current_day = min(max_unlocked_day + 1, total_days)；若最后一天已通过则为 total_days 且 status=completed
locked        = day > current_day
可生成讲义     = status∈{active,completed} 且 day <= current_day
```

确认开课后尚无通过记录：`max_unlocked_day = 0`，`current_day = 1`。这与平台课「新用户 max_unlocked_day=0、Day1 可学」对齐，但 **通过标准不同**（本模块 2/3，平台课满分）。

---

## 五、生成流水线

### 5.1 大纲

**输入（创建 / 重生成共用）：**

- `topic`（必填，1..200 字）
- `level`、`target_days`、`daily_minutes`（可选）
- `description`、`learner_identity`（**CHG-020** 新增，可选，各 ≤500 字）：课程描述 / 自我身份。
  两者在 prompt 中为「（未提供）」时按通用情况处理，**不得**据此编造学习者背景
- 若有资料：按 chunk 截取，注入预算 **合计 ≤ 8_000 字符**（优先靠前的资料块；超长块截断并在 prompt 声明「已截断」）

**天数钳制：** 最终 `total_days` 必须在 **3..14**。用户给了 `target_days` 则钳入该区间后作为硬约束；未给则由模型自定，仍钳入 3..14。超出则服务端拒绝落库并视为生成失败，允许用户重试。

**输出 JSON（服务端校验，缺字段即失败）：**

```json
{
  "title": "Java 基础",
  "total_days": 7,
  "days": [
    {
      "day": 1,
      "title": "JDK 与第一个程序",
      "objectives": ["能说明 JDK/JRE 差别", "能运行 Hello World"],
      "estimated_minutes": 45
    }
  ],
  "assumptions": ["按零基础处理"],
  "follow_up_question": ""
}
```

校验：`days.length == total_days`；`day` 为 1..N 连续；每项 `title` 非空；`objectives` 1..5 条。

`source_mode = materials` 时 prompt 要求：主题与节奏必须能从资料覆盖；资料不足的天必须写入 `assumptions`，禁止编造资料中不存在的具体 API/定理当成「资料原话」。`source_mode = llm` 时允许生成，但 `assumptions` 必须包含「内容由模型生成，可能有错」。

重生成只允许 `status=draft`：覆盖 `title` / `outline` / `assumptions` / `follow_up_question` / `raw_outline_llm`。资料与 chunk 不动。

### 5.2 确认开课

`POST .../confirm`：

1. 课程必须是当前用户的 `draft`，否则 404 / 409
2. `outline.days` 合法
3. `status=active`，`confirmed_at=now`
4. **不**预生成 Day 1 讲义

此后资料、chunk（material）、大纲只读。

### 5.3 按天生成讲义 + 小测

触发：`GET /lessons/{day}` 时该天无 `ready` 行。

前置：课程属主且 `active|completed`；`day` 在 1..total_days；`day <= current_day`。否则 404（锁定期）或 409（草稿未确认）。

**并发与崩溃：**

1. `INSERT status=generating`（吃 `(course_id, day)` 唯一约束）
2. 插入失败：若已有 `ready` 则直接返回；若 `generating` 且 `now - generating_started_at < 120s` 则 409「正在生成」；若超时或 `failed` 则本请求接管，把状态改回 `generating` 并重试
3. 调 LLM，校验后写入 markdown / quiz / knowledge_points，切 `ready`；失败则 `failed` + `error_message`，接口 502
4. `ready` 后把讲义切成 chunk（knowledge / exercise / question），按 anchor upsert，并 `invalidate(user_id, course_id)`

**讲义 LLM 输入：** 当天大纲项、前后天标题（只标题，防止超前写内容）、本课 `source_mode`、BM25 检索当天 title+objectives（仅 material chunk，top_k=5，预算 ≤ 6_000 字符）。无资料则为空检索。

> **CHG-020 增补：** 另注入课程级背景 `course_topic` / `course_description` / `learner_identity`，
> 放在独立的 **【本课背景】** 块中，并显式声明「仅用于把握取舍与讲解深度，**严禁**据此讲解第 N 天之后的内容」。
> 课程级背景**只影响讲解方式，不放松门控**——`day <= current_day` 的代码侧判据与「只讲今天」的 prompt 约束均不得削弱（§5.1 / ADR D17）。

**讲义 LLM 输出：**

```json
{
  "lesson_markdown": "markdown，结构固定为：今日目标 / 2~3 个知识点 / 动手练习；禁止出现答案或「正确答案是」",
  "knowledge_points": ["...", "..."],
  "quiz": [
    {
      "question": "...",
      "options": [{"key": "A", "text": "..."}, {"key": "B", "text": "..."}, {"key": "C", "text": "..."}, {"key": "D", "text": "..."}],
      "answer": "B",
      "explanation": "..."
    }
  ]
}
```

校验：`quiz` 必须恰好 3 题；每题 4 选项 A–D；`answer` ∈ {A,B,C,D}；`lesson_markdown` 非空且不得包含 `answer` 字段值被明文写成「正确答案」。校验失败视为生成失败，允许 GET 重试。

第一期 **没有**「重新生成讲义」按钮：`ready` 之后 GET 只读库。仅 `failed` 或生成超时可重试。

### 5.4 小测

- `GET .../quiz/{day}`：仅当讲义 `ready` 且 `day <= current_day`。响应 **剥离** `answer` / `explanation`。
- `POST .../quiz/{day}/submit`：`{ answers: [{question_index, answer}] }`，`question_index` 为 1..3。
- 判分：大小写不敏感的选项字母精确匹配，每题 0 或 1 分，`passed = score >= 2`。
- 同一套 `quiz` JSON 可重复提交；每次覆盖 `custom_course_progress` 的分数与 `answers`。
- 通过后 `current_day` 变为 `day+1`（若还有下一天）。最后一天通过 → 课程 `completed`。
- 未通过：不解锁；再 GET 仍是原题。
- 对锁定天、草稿课、无讲义天提交 → 404 或 409。
- **不**写入 `wrong_questions`。

---

## 六、问答与检索

独立类 `CustomCourseRetriever`，缓存键 `(user_id, course_id)`。

可见语料：`custom_course_chunk` 中 `user_id` + `course_id` 且 `section_type ∈ {material, knowledge, exercise}`。
**包含**已生成的未来 Day 讲义（第一期按需生成，锁定期本不应有讲义；若因重试残留，仍可被检索到）。
**排除** `question`。

签名变化（该课 chunk 行数 / 最大 id / 最大 updated_at）时重建该桶。写入 chunk 后必须 `invalidate(user_id, course_id)`。

`POST .../ask` SSE：

1. API 层鉴权、确认课程属主且非 `draft`，查进度，BM25 `search(query, user_id, course_id)`
2. 把 `knowledge_block`、`current_day`、`outline`（含锁定天标题）、`source_mode` 作为纯 dict 交给 Agent
3. 关闭 Session 后再迭代生成器

Prompt 硬约束：

- 只根据检索块与大纲回答；检索为空时明确说「本课资料/讲义里没有」
- `current_day` 之后的天：可以提到大纲标题，但不得展开讲授、不得做题；引导回当天
- 不泄露小测答案
- `source_mode=llm` 时声明内容可能不准确

页面层不接触 SDK / Prompt。浏览器走 `/api/proxy/custom-courses/*`。

---

## 七、API 契约

前缀 `/api/custom-courses`。一律 `Depends(get_current_user)`。请求体 / 查询参数 **禁止** `user_id`。非属主 ID → **404**（不 403）。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/` | 创建并生成大纲 → `draft` |
| GET | `/` | 当前用户课程列表 |
| GET | `/{id}` | 详情：大纲、进度汇总、`max_unlocked_day`、`current_day` |
| POST | `/{id}/regenerate-outline` | 仅 `draft` |
| POST | `/{id}/confirm` | `draft` → `active` |
| DELETE | `/{id}` | 级联删除本课全部行并失效检索桶 |
| GET | `/{id}/lessons/{day}` | 读或同步生成讲义（无答案） |
| GET | `/{id}/quiz/{day}` | 题目与选项，无答案 |
| POST | `/{id}/quiz/{day}/submit` | 判分并落进度 |
| POST | `/{id}/ask` | SSE，事件形状对齐 `/api/ai-learning/ask` |

### 7.1 创建请求

```json
{
  "topic": "Java 基础",
  "level": "beginner",
  "target_days": 7,
  "daily_minutes": 45,
  "description": "能独立写 CRUD，不做算法题",
  "learner_identity": "在职考生，每天 1 小时，Java 零基础",
  "materials": [
    {"name": "笔记.md", "text": "..."}
  ]
}
```

`level` / `target_days` / `daily_minutes` / `description` / `learner_identity` / `materials` 均可省略。`materials` 缺省或 `[]` → `source_mode=llm`。
`description` / `learner_identity` 省略、为空串或纯空白 → 落库为 `''`，prompt 显示「（未提供）」（**CHG-020**）。

校验失败 422：空 topic、超长、超过 3 条资料、单条或合计超字符上限、`target_days` 非 3..14（若传入）、
`description` / `learner_identity` 超过 500 字（**CHG-020**）。

大纲 LLM 失败：不落课程行（或落了立即删），返回 502。重生成失败保留旧大纲，502。

### 7.2 讲义超时

该 GET 可能 10–40s。BFF `fetch` 与前端 Abort 时限 **≥ 90s**，只作用于这一条（及其 409「正在生成」的有限次轮询）。不要改全局代理超时。

前端：`generating` 展示「正在生成当天讲义」；收到 409 时每 2s 再 GET，最多 60s，仍 generating 则提示稍后刷新。

### 7.3 错误码

| 情况 | HTTP |
|---|---|
| 非属主 / 不存在 | 404 |
| 状态不允许（已确认再确认、锁定期取讲义等） | 409 |
| 正在生成 | 409，body 含 `code: generating` |
| 校验失败 | 422 |
| 资料超限 | 413 或 422，统一用 422 + 明确中文 |
| LLM / JSON 校验失败 | 502 |

---

## 八、前端

| 路由 | 职责 |
|---|---|
| `/courses` | 卡片列表：title、status、`passed_days/total_days`、入口 |
| `/courses/new` | 主题、可选程度/天数/每日分钟、**可选「课程描述」与「自我身份」（各 ≤500 字，CHG-020）**、资料粘贴或多条 `.md/.txt` 读成文本 |
| `/courses/[id]` | 草稿：大纲预览 + 确认 / 重新生成；开课后：看板 |

看板布局遵守 ADR D17 / CHG-009：根容器 `flex h-screen overflow-hidden`；左侧常驻（大纲导航 + 教练提问）；`main` 是唯一 `overflow-y-auto`。**不**改 `/ai-learning` 页面。

组件：

- 直接复用 `frontend/components/ai-learning/MarkdownView`（及 markdown 解析）
- `LessonPanel` / `QuizPanel` / `AskPanel` 第一期在 `frontend/components/custom-course/` **按新 API 仿写**，不抽公共包，避免误伤平台课的满分门控与类型

导航：在 `ChatWindow` 与错题本页与 `/ai-learning` 并列增加「自定义课程」链到 `/courses`。

鉴权与请求：只走现有 BFF Cookie + `/api/proxy/*`，不直连 FastAPI。

---

## 九、Prompt 与 Agent

新增，不改考公 / 大模型学习 prompt 语义：

| 文件 | 用途 |
|---|---|
| `backend/app/prompts/custom_course_outline_prompt.py` | 大纲结构化输出 |
| `backend/app/prompts/custom_course_lesson_prompt.py` | 当天讲义 + 3 题 |
| `backend/app/prompts/custom_course_ask_prompt.py` | 问答 + 禁止超前 + 禁止泄题 |

`CustomCourseAgent` 只负责问答。大纲与讲义走 service 内结构化 LLM 调用（对齐 `llm_plan_helper`：要求 JSON、解析失败可有限次重试），不经 chat orchestrator。

---

## 十、隔离、安全与既有约束对照

| 约束 | 本模块做法 |
|---|---|
| 身份只来自 `get_current_user` | 所有接口注入 User；service/repo 的 `user_id` 必填无默认 |
| 按主键取资源带属主 | `get_course(db, user_id, id)`，没有则 404 |
| Agent 不碰 Session | 问答：API 查库 → 纯 dict → 关 Session → 流式 |
| 检索可见性一处判据 | 本课 retriever 只滤 `user_id + course_id`，无 `__public__`、不并入平台课桶 |
| 平台课只读 | 不写 `docs/ai-learning/`，不用 `ai_learning_chunk` |
| 前端只验签不签发 | 沿用 BFF |
| 无迁移工具 | 只加新表，`create_all()` 足够；禁止改旧表约束 |
| 不引入重型框架 | OpenAI SDK + 自研 BM25 |

小测答案只存在 `custom_course_lesson.quiz`。GET 讲义 / GET 题目不得返回 `answer` / `explanation`；提交后再返回对错与解析。

---

## 十一、验证要求（落地时必须有实测输出）

实施计划须覆盖至少：

1. **schema：** `python -m scripts.sync_schema --dry-run` 仍为「与 ORM 一致」（旧表无新增列）。
2. **通过标准：** Day1 答对 2/3 → `passed=true` 且 `current_day=2`；答对 1/3 → 仍停在 Day1。用数据库副本，不碰真实数据。
3. **门控：** 对 Day2 在未通过 Day1 时 GET 讲义 → 404；不得写入 Day2 lesson 行。
4. **隔离：** 用户 A 的 `GET/POST/DELETE /api/custom-courses/{B的id}` → 404；A 的 ask 检索结果不含 B 的 chunk，也不含 `ai_learning_chunk`。
5. **草稿锁：** `active` 后 `regenerate-outline` / `confirm` → 409。
6. **前端类型：** `node ./node_modules/typescript/bin/tsc --noEmit`（避开 npm shim / wsl）。
7. **BFF：** 创建/确认/取讲义/交卷走 `/api/proxy/custom-courses/*`，需登录 Cookie。

CHANGELOG 登记本功能时必须附上述命令的实际输出，不接受「应该没问题」。

---

## 十二、风险与明确取舍

| 风险 | 取舍 |
|---|---|
| 无资料时讲义可能讲错 | `assumptions` 与问答 prompt 明示「模型生成」；第一期不做外网检索 |
| 有资料仍可能超纲 | 讲义生成只注入 material 检索，不注入其它课、不注入平台课 |
| 同步生成阻塞请求 | 接受 90s 时限 + 409 轮询；第一期不上任务队列 |
| 2/3 与平台课满分并存 | 两套模块、两套文案；UI 写「答对 2 题即可进入下一天」 |
| 复制 Lesson/Quiz 面板 | 有意重复，避免抽象层一次改坏 `/ai-learning` |
| SQLite 无真级联 | Repository 删除课程时显式先删 progress / lesson / chunk / material 再删 course |

---

## 十三、规格自审（写作时已处理）

| 检查 | 结论 |
|---|---|
| 占位符 | 无 TBD/TODO；天数、字符、超时、通过分数均为具体值 |
| 一致性 | 独立五张表 ↔ 不改 `ai_learning_*`；2/3 门控 ↔ 不复用平台课满分函数；问答可检索已生成讲义 ↔ 不生成锁定期讲义，prompt 仍禁超前 |
| 范围 | 单一模块，可对应一份实施计划 |
| 歧义 | 资料输入定为 JSON 文本；通过定为整数 ≥2/3；`completed` 仅系统在最后一天通过时写入 |

---

## 十四、评审门禁

请审阅本文件。若需修改，在开始写实施计划前直接指出条款（例如「§5.4 通过标准」）。

**实施计划：** `docs/plans/2026-09-12-custom-learning-plan.md`（24 个任务）。批准计划后再写业务代码。
