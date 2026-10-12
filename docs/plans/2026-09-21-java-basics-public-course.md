# Java 基础公开课 Implementation Plan

> **实施状态：** 已落地（CHG-046）。下文保留当时的实施计划。

> Goal: 在既定公开课引擎上新增一门可本地维护的「Java 基础学习」，学员打开就能学；不走 LLM 开课，不与大模型课撞 `(day, anchor)`。
>
> Architecture: 内容真相源是 `docs/public-courses/java-basics/*.md`（git 可 diff）。入库走 ingest + `course_slug=java-basics` 公共卡。现网平台课仍是隐式单课，第二门课能学之前必须先落地 [`2026-09-20-curated-public-courses-design.md`](../specs/2026-09-20-curated-public-courses-design.md) 方案 B（全表加 slug、按课播种、按课检索桶）。
>
> Verification: 讲义 `--check` 覆盖 12 天结构；ingest 后用户 A 的 Java Day 1 不影响用户 B、也不影响 `agent-learning`；`GET /api/today` 仍只读且不给每门公开课塞 `learn_day`。

---

## 范围与取舍

**做：**

- 把源资料《Java 核心知识》的 **2.1 Java 基础** 改写成 12 天教学笔记（知识点 / 练习 / 无答案小测 / 策略）。
- 对照 Java SE 21 文档订正过时说法（包装缓存、`String` 紧凑字符串、`BigDecimal.equals` 看 scale、`Integer` 构造器已弃用等）。
- 为本课单独约定天数与知识卡字数；解析器 `--check` 按课配置，不再绑死「大模型 Agent 学习路线」。

**不做：**

- 不把 3.5 万行源文件塞进 `docs/ai-learning/`（会覆盖公共卡 `(day, anchor)`）。
- 不把这门课做成自建课再「发布」（ADR：既定课走 ingest，不走 LLM 大纲）。
- 不覆盖集合 / 并发 / JVM / IO / 新特性（那是后续课，例如 `java-collections`）。
- 不纳入 `Unsafe`、不写标准答案、不回写 `docs/`。
- 不把 `users.seeded_at` 当成第二门课的播种判据。
- 不抬自建课资料上限（`MAX_MATERIAL_CHARS=80000`）：那条上限管的是用户上传，不是作者知识库。

源文件体量：整册约 3.5 万行；仅 2.1 也有约 7 千行面试百科。直接当讲义会撑爆检索截断（现行 `AI_LEARNING_MAX_CHUNK_CHARS=2500`）和阅读门禁。改写后每天约 60 分钟、3 个知识点。

---

## 课程契约（已定）

| 项 | 值 |
|---|---|
| `slug` | `java-basics`（发布后不改） |
| 标题 | Java 基础学习 |
| `total_days` | **12** |
| `allow_generated_days` | `false`（要第 13 天就写 `day-13.md` 再 ingest） |
| `require_progress_block` | `false` |
| `expected_per_day` | knowledge 3 / question 3 / exercise 1 / strategy 1 |
| 过关 | 满分（ADR D13，与平台课一致） |
| 一级标题 | `# Java 基础学习 — 第 N 天` |
| 知识卡目标字数 | 每个知识点正文 **1200–2200 字**（含短代码）；单卡硬上限建议提到 **4000** |
| 检索上下文 | 本课 `AI_LEARNING_MAX_CONTEXT_CHARS` 建议 **12000**（3 卡 × 4000，避免问本课却被截成半句） |

### 12 天大纲

| Day | 主题 | 资料锚点（改写，非原文粘贴） |
|---|---|---|
| 1 | 运行时模型：JDK / JRE / JVM、字节码、编译+解释 | 2.1.3 基础概念 |
| 2 | 类型系统：基本类型、包装缓存、装箱拆箱 | 2.1.3 数据类型 |
| 3 | 值传递 | 2.1.14 |
| 4 | OOP：封装继承多态、抽象类与接口、重载重写 | 2.1.4 |
| 5 | 相等性：`==` / `equals` / `hashCode` | 2.1.4 |
| 6 | String 不可变、常量池、StringBuilder | 2.1.4 |
| 7 | 异常体系与 try-with-resources | 2.1.5 |
| 8 | static / final / this / super | 2.1.6 |
| 9 | 泛型与通配符 | 2.1.2 |
| 10 | 浮点、BigDecimal、金额 | 2.1.1 + 2.1.7 |
| 11 | 反射 | 2.1.9 |
| 12 | 代理与序列化（基础课收口） | 2.1.8 + 2.1.10 |

2.1.11 SPI、2.1.12 语法糖、2.1.13 Unsafe 不单独成课：SPI 在 Day 11 点到为止；语法糖拆进相关天；Unsafe 留给进阶课。

许可：源资料来自 [Snailclimb/JavaGuide](https://github.com/Snailclimb/JavaGuide)（Apache-2.0）。笔记是教学改写，保留来源声明，不转载 oss 配图。

---

## Task 1: 落地课程 Markdown（可先于引擎）

Files:

- Create: `docs/public-courses/catalog.yaml`
- Create: `docs/public-courses/java-basics/README.md`
- Create: `docs/public-courses/java-basics/day-01.md` … `day-12.md`

Steps:

- [ ] 按上面契约写 12 份 Day 文件；H3 必须是 `知识点 N：` / `练习目标：` / `题目 N`，否则现解析器会静默丢块。
- [ ] 小测题干可含选项，**正文不含标准答案**（ADR D7）。
- [ ] 不含「学习进度记录」代码块、不含教练日志。
- [ ] 每个知识点含 `#### 概念解释`、`#### Java 工程中的应用场景`、`#### 常见面试题`，以便 `sub_types` 仍能打上 concept / scenario / interview。
- [ ] 本任务不改后端、不 ingest、不写 CHG（产品行为未变）。

Verify:

```powershell
# 仅检查文件是否齐、标题天数连续
Get-ChildItem docs/public-courses/java-basics/day-*.md | Measure-Object
```

Expected: 12 个文件；标题为「Java 基础学习 — 第 1..12 天」。

---

## Task 2: 解析器与 ingest 按课配置

Files:

- Modify: `backend/app/services/ai_learning_parser.py`
- Modify: `backend/scripts/ingest_ai_learning.py`（或新增 `ingest_public_course.py` 薄封装）
- Modify: `backend/tests/test_ai_learning_parser.py`

Steps:

- [ ] `DAY_HEADING` 改为按 catalog 课程名匹配；`agent-learning` 兼容「学习路线」后缀，**不改**已发布的 4 份 Day 文件。
- [ ] `--slug java-basics --docs ../docs/public-courses/java-basics --check` 用该课的 `expected_per_day`；`require_progress_block=false`。
- [ ] 教练日志分支只对 `agent-learning` 生效。
- [ ] 标签词表为本课追加 Java 基础术语（装箱、擦除、serialVersionUID 等），避免检索只靠 CJK bigram。

Verify:

```text
cd backend
python -m scripts.ingest_ai_learning --slug java-basics --docs ../docs/public-courses/java-basics --check --dry-run
python tests/test_ai_learning_parser.py
```

Expected: 12 天均解析出 3 knowledge / 3 question / 1 exercise / 1 strategy；`agent-learning` 旧测仍过。

---

## Task 3: `course_slug` 数据模型与停服重建

Files:

- Modify: `backend/app/models/ai_learning.py`（chunk / progress / generated_day 加 `course_slug`）
- Create: `ai_learning_course` 目录表、`ai_learning_seed` 播种表
- Modify: `backend/scripts/rebuild_chunk_table.py` 及 progress / generated_day 重建脚本
- Modify: `backend/scripts/sync_schema.py`（只补列；约束变更走重建）

Steps:

- [ ] 补列 `TEXT DEFAULT ''`，写入端把 `None` 收敛为 `""`。
- [ ] 回填存量 `course_slug='agent-learning'`；`users.seeded_at` 非空的用户插入 `(user, 'agent-learning')` 播种行。
- [ ] 部分唯一索引改为 `(course_slug, day, anchor)`（公共 / 私有两条）；progress / generated_day 唯一键改为 `(user_id, course_slug, day)`。
- [ ] `_old` 残留拒绝执行，行数一致才换名。停服窗口，单进程假定（ADR D31）。

Verify:

```text
cd backend
python -m scripts.sync_schema --dry-run
# 停服后执行重建脚本（先备份 exam_agent.db）
python tests/test_user_isolation.py
```

Expected: 旧课数据行数不变；唯一约束按课隔离。

---

## Task 4: API / 检索 / 看板带 slug

Files:

- Modify: `backend/app/api/ai_learning.py`、`ai_learning_service.py`、`ai_learning_repository.py`、`retriever.py`
- Modify: `backend/app/services/today_service.py`（`review_due` 的 `href` 带 slug；不新增 `learn_day`）
- Modify: 前端顶栏、新增 `/public-courses/[slug]`；`/ai-learning` 301 到 `/public-courses/agent-learning`
- Modify: 错题 `module`：新课用课标题「Java 基础学习」；存量「大模型学习」不动

Steps:

- [ ] `ensure_seeded(course_slug)` 只挂该课看板，禁止挂首页。
- [ ] `allow_generated_days=false` 的课不挂 generate / revise。
- [ ] 检索桶键 `(user_id, course_slug)`；ingest 后使该课桶缓存失效。
- [ ] GET 继续只读。读既定课不消耗生成额度。

Verify:

```text
cd backend
python tests/test_user_isolation.py
python tests/test_today_service.py
python tests/verify_today_api.py
```

Expected: 双课互不影响；today 只读断言保持；Java 课无生成按钮。

---

## Task 5: 字数上限与 CHANGELOG

Files:

- Modify: `backend/app/core/config.py`（或按课覆盖）
- Modify: `CHANGELOG.md` 第二节 + 第四节 ADR + 一条 CHG（仅在 Task 3/4 行为落地后）

Steps:

- [ ] `AI_LEARNING_MAX_CHUNK_CHARS` 默认 2500 → **4000**；`AI_LEARNING_MAX_CONTEXT_CHARS` 8000 → **12000**。这是平台课检索截断，两门课共用；不改自建课 8 万/20 万资料上限。
- [ ] 新 ADR 一行：既定公开课按 `docs/public-courses/` + slug ingest，自建课引擎不承担公共课发布。
- [ ] CHG 正文 20–40 行，细节链本计划与设计 spec。

Verify:

```text
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

Expected: 质量门退出码 0；Java 课知识点不再被 2500 字截成半段。

---

## 建议执行顺序

1. **本轮（内容）**：Task 1。作者可审阅 12 天笔记，产品行为不变。
2. **下一轮（能学）**：Task 2 → 3 → 4 → 5。工期主要变数是表重建与双课回归，与设计文档口径一致。

不要用「先 ingest 进现网单课表、天数从 26 起编」这种假命名空间——进度表仍是 `(user_id, day)`，两门课的 Day 1 仍会撞。
