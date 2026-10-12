# 公开课模块可行性评估

> **目标：** 判断能否把「大模型学习」收进公开课模块，并在该模块内自建若干门课供全站使用。
>
> **文档日期：** 2026-09-20　| **版本：** v1
> **前置：** `AGENTS.md` 第 7–16 条；`CHANGELOG.md` 第二节 / ADR D3、D5、D13、D19、D20、D22、D27；
> [`2026-09-12-custom-learning-plan-design.md`](2026-09-12-custom-learning-plan-design.md)
>
> **实施状态：** 评估已结束，结论由 [`2026-09-20-curated-public-courses-design.md`](2026-09-20-curated-public-courses-design.md) 承接并于 CHG-046 落地。本文件只作决策背景。

---

## 做 / 不做（本期）

**做：**

- 把「公开课目录」和「两套学习引擎合并」拆成两件独立诉求
- 对照现有表结构、访问层与 ADR，给出可行 / 不可行判断
- 比较三条路径（目录壳 / 自建课可发布 / 统一引擎）并给出推荐

**不做：**

- 不改前端导航、不改 `/ai-learning` 与 `/courses`
- 不给 `custom_course` 加 `visibility`，不加报名表
- 不迁 `ai_learning_*`，不给平台课加 `course_id`
- 不写 CHANGELOG / ADR（产品行为未变）
- 不实现管理员发布、不实现公开课列表接口

---

## 一、结论

产品目标成立，但请求里的两件事必须拆开：

1. 把「大模型学习」收进公开课**目录**——成本低、风险可控。
2. 把两套学习引擎合成一套，再在同一模块里自建多门公开课——会撞上隔离、生成与门控红线，**现在不该做**。

推荐：保留两套内核；用目录壳收纳平台课；若以后要「自建公开课」，走管理员发布自建课的增量，而不是合并表与生成状态机。

---

## 二、问题与现状

当前产品是两条互不相交的「课」，两边都没有「多门公开课目录」这个抽象。

```mermaid
flowchart LR
  subgraph platform [平台课现况]
    NavAi["顶栏 大模型学习"] --> AiBoard["/ai-learning"]
    AiBoard --> PublicChunks["ai_learning_chunk owner=__public__"]
    AiBoard --> PrivateProgress["每人一份进度/复习/生成 Day"]
  end
  subgraph custom [自建课现况]
    NavCourse["顶栏 课程"] --> CourseList["/courses 仅本人"]
    CourseList --> OwnerRows["五张表都带 user_id=属主"]
    OwnerRows --> NoShare["他人 404 读不到"]
  end
```

### 2.1 大模型学习（平台课，单课）

- 全站共享一份讲义：`ai_learning_chunk.owner_user_id = '__public__'`（哨兵值，见 `PUBLIC_OWNER`）。
- 进度 / 间隔复习 / 按需生成 Day 按人隔离。
- 来源是只读笔记 [`docs/ai-learning/`](../ai-learning/)，由 CLI ingest，不是产品内「开课」。
- 表上**没有** `course_id`：进度、复习、生成物都默认「全站只有这一门课」。
- 可见性只有一处：[`AiLearningRepository._visible_owners`](../../backend/app/repositories/ai_learning_repository.py) 返回 `[PUBLIC_OWNER, user_id]`。
- ADR D20：API 侧生成物永远写当前用户私有卡；晋升公共只能走 CLI（二期脚本未开工）。

### 2.2 自定义课程（多课，私有）

- 属主即学习者。[`custom_course`](../../backend/app/models/custom_course.py) 五张表都带 `user_id`。
- 列表 / 详情 / 讲义 / 检索一律 `user_id == 当前用户`；他人资源 404。
- 没有 `visibility`，没有报名表。
- 检索按 `(user_id, course_id)` 分桶，禁止并入 `ai_learning_chunk`（CHG-010：idf 不可比）。

「移入公开课、再自建若干门给所有人用」= 需要一个**多门公开课目录**。平台课是隐式单课，自建课是多课但私有。

CHG-023 二期「公共课晋升 CLI」**不是**这件事：它只打算把同一门平台课的私有 Day N+1 升成公共卡。

---

## 三、为什么不能直接合并两套引擎

| 维度 | 大模型学习 | 自定义课程 | 硬合并会怎样 |
|---|---|---|---|
| 内容来源 | Markdown ingest，程序不回写（ADR D5） | LLM 出大纲/讲义，先确认再生 | 笔记可 diff 与「生成即课」冲突 |
| 共享模型 | 公共卡 + 私有进度 | 属主 = 学习者 | 必须拆「内容属主」和「学习者」 |
| 过关 | 满分才进下一天（ADR D13） | 2/3 | 规格刻意区分，CHG-038 明确不改平台课门控 |
| 复习 | `ai_learning_review` 间隔调度 | 无 | 迁表或丢能力 |
| 生成 | 待审表物化私有 chunk；API 永不写公共卡（ADR D20） | 讲义行 `Unique(course_id, day)`，属主生成 | 公开化路径与「生成即私有」对撞 |
| 检索 | 每用户一桶：公共 ∪ 本人私有 | `(user_id, course_id)` 分桶，禁止并入平台课 | 混桶 idf 不可比（CHG-010） |
| 路由/产品 | `/ai-learning` 旁路（ADR D27） | `/courses` 主路径 | 删 `/ai-learning` 已被否决 |

自定义课规格原文（§1.3）已写：第一期**不把大模型学习收成「平台课」、不给 `ai_learning_*` 加 `course_id`**。ADR D3 / D20 / D27 仍然有效。

### 3.1 表结构接近「一门课多人学」，挡住的是访问层

容易误判的一点：

- `custom_course_lesson` 已是 `(course_id, day)` 唯一 → 讲义是课级共享行。
- `custom_course_progress` 已是 `(user_id, course_id, day)` 唯一 → 进度可以按学习者分。

**表结构接近「一门课多人学」。** 挡住公开化的是访问层：repository 全部按属主过滤，检索桶也按属主分。这是方案 B 的增量改造点，不是把 `ai_learning_*` 搬进自建课表的理由。

---

## 四、三条路径

### 方案 A — 只做目录壳（入口合并）

- 顶栏「大模型学习」改成「公开课」；列表第一项仍链到现有 `/ai-learning`。
- 后端、ingest、满分、间隔复习、按需生成全部不动。
- **能做：** 心智上「这是公开课区」。
- **不能做：** 仍无法在产品里自建第二门公开课。
- 工作量：约 1 天。风险低。与 ADR D27「不删 `/ai-learning`」兼容。

### 方案 B — 目录壳 + 自建课可发布（推荐，若以后落地）

- 公开课目录：`kind=platform` 一项走现有大模型学习；`kind=custom_public` 走自建课只读学习。
- 管理员把已确认（`active`）的自建课标为公开；学习者能读讲义 / 小测 / 问答，**不能**触发该课的付费生成。
- 进度仍写学习者自己的 `custom_course_progress`（现有唯一键已支持）。
- 必须新增的约束：
  - 读：`属主 或 (visibility=public 且 status in active/completed)`；他人草稿仍 404。
  - 写生成 / 改大纲 / 删除 / 审查修订：仅属主或管理员。
  - GET 讲义继续只读（规则 15）；学习者打开公开课不得 `POST .../generate`。
  - 检索按 `course_id` 读已存在 chunk，不要把学习者 `user_id` 当成 chunk 属主。
  - 发布前冻结资料；`learner_identity` 不得进入公开讲义（否则把属主背景泄漏给全站）。
  - 额度：生成记在发布者；学习者问答仍记在自己账上。
- **能做：** 自建课 → 审一下 → 全站可学；大模型学习仍是目录里的特殊课。
- **不做：** 不迁 `ai_learning_*`、不改满分门控、不做任意用户一键公开发布（质量问题会影响所有人，与 D20 一致）。
- 工作量：约 1.5–2.5 周（隔离回归是大头：现有 `test_custom_course_isolation.py` 的前提是「他人课 404」）。
- 主要风险：漏改一处 `user_id==属主` 就会水平越权或 404；公开课后属主再点「整单重生成」会改全站讲义并打乱他人小测。

### 方案 C — 统一成一套 Course 引擎（现在否决）

- 给 `ai_learning_*` 加 `course_id`，或把 Day1–4 导入 `custom_course` 再删平台课。
- 要重做：ingest、间隔复习、满分门控、待审生成物、检索分桶、今日待办 `platform` 段、播种 `ensure_seeded`。
- 代价大、收益只是少一个顶栏入口。CHG-038 已否决「这周删 `/ai-learning`」。

---

## 五、可行性判断

| 诉求 | 可行？ | 说明 |
|---|---|---|
| 顶栏用「公开课」收纳大模型学习 | 可行 | 方案 A |
| 目录里以后放多门公开课 | 可行 | LLM 开课再公开走评估方案 B；手写既定课走 ingest + slug |
| 管理员自建并供全站使用 | 可行，需新契约 | 管理员发布 + 内容/进度分离；不要任意用户发布 |
| 用大模型学习那套管线再 ingest 很多门公开课 | 缺课身份时不适合；**既定内容多门课则应走这条** | 无 `course_id`/`slug` 时进度会撞车。作者手写、本地维护的多门公开课见 [既定内容设计](2026-09-20-curated-public-courses-design.md) |
| 两套引擎合成一套再自建公开课 | 现在不可行 | 门控、复习、只读笔记、生成归属四条 ADR 同时被撕开 |

**推荐（若以后开工）：A 立刻可做；B 作为真正的「自建公开课」；C 不做。** 公开课目录不要冒充已经统一了学习内核。

---

## 六、以后若做 B，必须守住的红线

- 身份仍只来自 `get_current_user`；可见性判据集中一处，类似平台课的 `_visible_owners`。
- 平台课笔记与公共 chunk 仍只读；API 仍不得写 `__public__` 卡。
- GET `/lesson`、GET `/quiz`、GET `/api/today` 继续只读；公开课浏览不得烧生成额度。
- 两套 BM25 继续分桶，禁止把 `ai_learning_chunk` 与 `custom_course_chunk` 混排。
- 过关规则继续分家：平台课满分，公开自建课仍 2/3。
- 发布权限一期只给 `is_platform_admin`（已有 `get_current_admin`）。

落地时的验证：隔离单测（他人草稿 404、公开课可读、学习者不能 generate）、进度互不覆盖、检索不串课、`get_lesson_status` 仍不写 `studied_at`。

---

## 七、本期交付

本文件即评估正文。不改应用代码、不改路由、不写 CHG。批准后再按方案 A 或 B 拆实施计划。

**后续（既定内容、本地知识库）：** 若目标是作者手写若干门课给全站用，应扩展平台课 ingest 并加上课身份，而不是自建课发布。见 [`2026-09-20-curated-public-courses-design.md`](2026-09-20-curated-public-courses-design.md)。
