# 既定内容公开课：本地知识库多门课设计

> **目标：** 作者在本地用 Markdown 维护若干门质量既定的课，CLI 入库后全站只读共享；每人一份进度。不走 LLM 开课，不把两套引擎合成一套。
>
> **文档日期：** 2026-09-20　| **版本：** v2（设计评审修订：补齐按课播种幂等判据、进度表重建与解析器兼容的落地设计）
> **前置：** [`2026-09-20-public-course-feasibility.md`](2026-09-20-public-course-feasibility.md)、ADR D5 / D13 / D19 / D20 / D22 / D27
>
> **实施状态：** 设计仍待引擎落地（`course_slug` / 表重建 / 目录页）。内容试点已开始：计划 [`2026-09-21-java-basics-public-course.md`](../plans/2026-09-21-java-basics-public-course.md)，第一门新课 `docs/public-courses/java-basics/`（slug=`java-basics`，12 天）。未 ingest 前产品行为不变。

---

## 做 / 不做

**做（推荐路径）：**

- 把现有「大模型学习」当成公开课目录里的第一门（`slug=agent-learning`）
- 新课与它同构：笔记在 git 里、CLI ingest、公共 chunk、按人进度
- 给平台课补上 **课身份**（`course_slug`），否则第二门会和第一门撞 `(day, anchor)`

**不做：**

- 不把既定课写进 `custom_course` 再「发布」（那条路是 LLM 生成 + 2/3，内容不是 git 真相源）
- 不给新课默认开「满分后按需生成 Day N+1」（既定课写到第几天就学到第几天）
- 不经 API 写 `__public__` 卡（ADR D20 仍成立）
- 不把作者自己的学习进度记录播种给所有用户
- 不把多门课的 chunk 混进同一个 BM25 桶

---

## 一、为什么走平台课引擎，不走自建课

| 你要的 | 平台课（ingest） | 自建课发布 |
|---|---|---|
| 内容既定、可反复改 | Markdown + git diff（ADR D5） | LLM 每次生成会漂 |
| 本地维护知识库 | `docs/` 是运行时只读源 | 资料在数据库 JSON 里 |
| 全站同一份讲义 | `owner=__public__` | 要新加 visibility，且属主还能整单重生成 |
| 质量闸门 | 你写完再 ingest | 审查只建议、不门控 |
| 学员打开就学 | GET 只读 | 讲义可能还要 POST generate，会烧额度 |

上一份评估把「用 ingest 做很多门公开课」写成「产品不适合」，前提是当时的目标是「主题开课再公开」。对**作者手写既定课**，ingest 才是正路；缺的只是课身份，不是换引擎。

---

## 二、三条做法

**A. 继续往 `docs/ai-learning/` 堆 Day 文件（否决）**

公共卡唯一约束是 `(day, anchor)`（`owner=__public__`）。两门课都有「第 1 天 / 知识点 1」会互相覆盖。进度是 `(user_id, day)`，复习、生成物、`TOTAL_DAYS=25`、解析器标题都按单课写死。加文件解决不了。

**B. 每门课一个目录 + 全表加 `course_slug`（推荐）**

知识库按课分目录；入库、取课、取题、检索、进度都带 slug。现有课迁成 `agent-learning`。工作量大约一周出目录 + 第二门课能学；隔离与索引重建是大头。

**C. 不改表，把课名编进 `anchor`（否决）**

例如 `java:day01:knowledge:1`。进度/生成物仍是 `(user_id, day)`，两门课的 Day 1 进度仍会撞。假命名空间，真冲突还在。

---

## 三、推荐设计（方案 B）

### 3.1 知识库布局

```text
docs/public-courses/
  catalog.yaml                 # 目录：slug / title / total_days / pass_rule
  agent-learning/              # 现 docs/ai-learning 迁入（或 ingest 时别名）
    day-01.md
    day-02.md
    ...
  java-collections/            # 你新写的既定课
    day-01.md
    day-02.md
```

`catalog.yaml` 示例：

```yaml
courses:
  - slug: agent-learning
    title: 大模型 Agent 学习
    total_days: 4              # 已 ingest 的既定天数；生成后续天用单独开关
    allow_generated_days: true # 仅这一门沿用现有 Day N+1
  - slug: java-collections
    title: Java 集合精讲
    total_days: 8
    allow_generated_days: false
```

slug 即 URL 与幂等键，一经发布不改。改标题只改 yaml。

维护流程：

1. 本地按模板写/改 Markdown
2. `python -m scripts.ingest_public_course --slug java-collections --check`
3. git 提交笔记（程序仍不回写 `docs/`）
4. 部署机 pull 后再跑同一条 ingest（幂等 upsert）

### 3.2 笔记契约（比现在更通用）

现解析器把一级标题写死为「大模型 Agent 学习路线 — 第 N 天」，且 `--check` 要求每天 3 知识点 / 3 题 / 1 练习 / 1 策略。新课不要绑这套数字。

每份 Day 文件最低结构：

```markdown
# {课程名} — 第 N 天

## 今日知识点
### 知识点 1：标题
#### 概念解释
……

## 小测验
### 题目 1
A. …
B. …
（正文仍不含标准答案，判分对照知识点原文，ADR D7）

## 学习策略说明
……
```

- 天数来自标题或文件名，须与 `catalog.total_days` 连续 1..N。
- 标题匹配按课配置（v2 补）：现解析器把一级标题写死为「大模型 Agent 学习路线 — 第 N 天」（`DAY_HEADING` 正则），与 catalog 课程名「大模型 Agent 学习」字面不一致。落地时按课程名匹配标题，`agent-learning` 兼容「学习路线」后缀（`大模型\s*Agent\s*学习(路线)?`），**不改已发布的 4 份 Day 文件**。
- 「学习进度记录」代码块是作者私人日志：**公开课 ingest 不写入任何真实用户的 progress**。学员进度只来自小测落库。`--check` 对该块的强制校验改为按课开关 `require_progress_block`（`agent-learning=true`，新课 `false`）——现脚本缺块即报错，不含此块的新课会校验失败。
- 教练日志（如 `2026-08-31.md`）只属于 `agent-learning`，新课不需要；解析器的教练日志分支同样按课限定，不参与新课解析。
- 每课的知识点/题数写在 `catalog.yaml` 的 `expected_per_day`，`--check` 按课校验，不再用全局 `EXPECTED_PER_DAY`。

### 3.3 数据模型

新增目录表（ingest 写入，API 只读）：

| 列 | 含义 |
|---|---|
| `slug` | 主键 |
| `title` | 展示名 |
| `total_days` | 既定天数 |
| `allow_generated_days` | 是否允许私有 Day N+1 |
| `updated_at` | 最近一次 ingest |

新增按课播种标记表 `ai_learning_seed`（唯一写入点是 `ensure_seeded`）：

| 列 | 含义 |
|---|---|
| `user_id` + `course_slug` | 联合唯一键 |
| `seeded_at` | 该课播种时刻 |

> **为什么需要这张表（v2 补）**：现幂等判据 `users.seeded_at` 是**全局单值**——老用户已 seed 过 `agent-learning`，进第二门课看板会被判「已播种」而**永远播不上新课**。又不能改用「该课 progress Day 1 行是否存在」——用户主动清空进度会被反复重置（现有实现注释已明确此约定）。`users.seeded_at` 含义冻结为历史标记，不再参与平台课播种判断，避免双判据漂移。

在现有平台课表上加 **`course_slug`**（NOT NULL，现网回填 `agent-learning`）：

- `ai_learning_chunk`
- `ai_learning_progress`（唯一键改为 `(user_id, course_slug, day)`）
- `ai_learning_review`（仍按 `chunk_id`；chunk 已带 slug）
- `ai_learning_generated_day`（唯一键改为 `(user_id, course_slug, day)`）

`sync_schema` **只补列、不改约束**。部分唯一索引必须走重建脚本（与 CHG-010 相同理由）：

```sql
-- 公共卡：同一课同一天同一锚点只有一行
UNIQUE (course_slug, day, anchor) WHERE owner_user_id = '__public__'
-- 私有卡
UNIQUE (owner_user_id, course_slug, day, anchor) WHERE owner_user_id <> '__public__'
```

可见性判据仍集中一处：`owner in (__public__, 当前用户)` **且** `course_slug = :slug`。不要做成「全站公共桶 ∪ 私有桶」再按课过滤——多门课混桶 idf 仍不可比。

**表重建与数据迁移（v2 补；`sync_schema` 只补列，以下键变更全部要走重建脚本）：**

- `ai_learning_chunk`：两条部分唯一索引换键，沿用既有 `rebuild_chunk_table` 机制（含 `ai_learning_chunk_old` 残留拒绝执行）。
- `ai_learning_progress` / `ai_learning_generated_day`：唯一键 `(user_id, day)` → `(user_id, course_slug, day)`，SQLite 改不了约束，必须**整表重建**。与 chunk 不同，这两张是**用户数据、不能靠重灌**：顺序为补列（`TEXT DEFAULT ''`，写入端把 `None` 收敛为 `""`）→ 回填 `course_slug='agent-learning'` → 建新表 `INSERT SELECT` 搬数据 → 行数一致才换名删旧；`_old` 残留的拒绝执行与人工收口同 chunk。重建须停服执行（单进程假定，同 ADR D31 前提）。

### 3.4 产品与 API

- 顶栏「大模型学习」改为「公开课」→ 目录页列出 `catalog`。
- 看板路由：`/public-courses/[slug]`；现 `/ai-learning` 可 301 到 `/public-courses/agent-learning`。
- 取课 / 取题 / 问答 / 门控全部带 `slug`；他人进度仍 404。
- GET 继续只读。`allow_generated_days=false` 的课不挂 generate / revise。
- `GET /api/today`：**不要**给每门公开课默认塞 `learn_day`（ADR D27）。到期复习仍可按 chunk 所属课返回，`href` 带 slug。
- `ensure_seeded` 只在进入某课看板时按课播种，禁止挂到首页（规则 15）；幂等判据换为「存在 `(user_id, course_slug)` 播种行」（3.3 `ai_learning_seed`），`users.seeded_at` 退出判断。

过关：既定公开课继续**满分**（ADR D13）。不要改成自建课的 2/3。

检索：桶键 `(user_id, course_slug)`，语料 = 该课公共卡 ∪ 该课私有卡。课与课之间、与 `custom_course_chunk` 之间都不合并。

额度：读既定课不消耗生成额度。仅 `agent-learning` 的按需生成 / 本课问答仍记在当前用户。

### 3.5 现有课怎么迁

1. 回填 `course_slug='agent-learning'`；`users.seeded_at` 非空的用户同步插入 `(user, 'agent-learning')` 播种行。
2. 笔记目录可先做 ingest 别名（`--docs ../docs/ai-learning --slug agent-learning`），不必第一天物理搬家。
3. `allow_generated_days=true` 只留给这一门，行为与现在一致。
4. 新课默认 `false`：你要第 9 天，就写 `day-09.md` 再 ingest，而不是让学员点生成。
5. 错题 `wrong_questions.module`：`agent-learning` 存量值不动，新课按课 `title`（如「Java 集合精讲」）各自成项，错题本筛选项按课列出。

---

## 四、作者侧最小工作方式（落地后）

你日常只碰 git 里的 Markdown：

1. 复制一门课的目录，改 `catalog.yaml` 加一行 slug。
2. 按第 3.2 节写 Day 文件；题干可含选项，**不要写标准答案**。
3. `--check` 通过后再 upsert。
4. 改某一讲：改文件 → 再 ingest。公共卡按 `(slug, day, anchor)` 覆盖；已有学员的进度行不删，但该天题目内容会变——既定课应尽量少改已发布天的题干，必要时在 yaml 里升 `content_version` 并文档说明「改题不重置成绩」。

不要在产品里「生成大纲 / 生成讲义」来做公开课底稿。需要草稿可以用自建课试讲，定稿后**手工写成 Markdown 再 ingest**，不要把生成物直接标成公共。

---

## 五、风险

- 漏加 `course_slug` 的查询会串课或覆盖公共卡。
- 索引重建失败时的 `ai_learning_chunk_old` 残留规则与现在相同，必须人工收口；`progress` / `generated_day` 重建同样带 `_old` 拒绝执行机制（见 3.3）。
- 解析器若仍写死「大模型 Agent 学习路线」，第二门课会解析出 `day=0` 被跳过。
- 首页若给每门公开课都播种复习行，会把「看一眼首页」变成写库。
- 播种判据若不换 `ai_learning_seed`，老用户进第二门课永远不播种（见 3.3）。

验证（落地时）：第二门课 ingest 后，用户 A 的 Day 1 进度不影响用户 B、也不影响 `agent-learning`；检索只返回本课；`--rebuild` 只清该 slug 的公共卡；`GET /api/today` 仍不写 `seeded_at`；老用户（已 seed `agent-learning`）首次进入新课看板能播种该课、清空进度后不被重置。

### 落地前置清单（v2 评审补充）

拆 `docs/plans/` 时必须逐条覆盖：

1. **播种**：`ensure_seeded` 增加 `course_slug` 参数，判据换 `ai_learning_seed`（3.3）；禁止挂首页。
2. **表重建**：`progress` / `generated_day` 保数据迁移（补列 → 回填 → 搬数据 → 行数一致换名），停服窗口执行；`ai_learning_seed` 建表与存量回填。
3. **解析器**：标题匹配按 catalog 课程名（`agent-learning` 兼容「学习路线」后缀）；教练日志分支按课限定；`--check` 的 `expected_per_day` / `require_progress_block` 按课。
4. **错题本**：新课 `wrong_questions.module` 按课 `title` 各自成项，前端筛选项按课列出；存量不动。
5. **检索**：桶键 `(user_id, course_slug)`；ingest 后运行中实例对该课桶可见（确认 retriever 缓存失效方式：重启或失效入口）。
6. **today 聚合**：`review_due` 跨课按 `due_date` 排序、总量上限不变、`href` 带 slug，不新增写入。
7. **`content_version`**：定义为纯记录字段（仅展示/追溯、无行为），写进目录表说明。
8. **测试**：多用户隔离等既有回归（34 项）补「双课」断言；`GET /api/today` 只读断言保持。第 2 / 8 条是工期主要变数，「一周出目录 + 第二门课能学」按含表重建与双课回归的口径评估。

---

## 六、和上一份评估的关系

| 诉求 | 走哪条 |
|---|---|
| 用户给主题、LLM 出课、再给别人学 | 可行性评估方案 B（自建课发布） |
| 你本地写好若干门既定课给所有人 | **本设计（方案 B：slug + ingest）** |
| 两套引擎合成一张表 | 仍然否决 |
