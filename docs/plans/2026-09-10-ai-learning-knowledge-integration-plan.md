# 大模型学习数据集成实施方案（ai-learning → Exam Agent）

> **目标：** 把 `docs/ai-learning/` 下的本地大模型学习笔记（Day 1-4 + 教练日志）变成项目的可检索知识资产，在现有 FastAPI + 自研 Agent 架构上新增「大模型学习」垂直域，提供 **检索增强问答 / 教练式出题判分 / 间隔复习调度 / 学习看板** 四项能力。
>
> **架构决策：** 沿用现有 Model → Repository → Service → API 四层，不引入向量库与重型 Agent 框架。检索先用 **BM25 关键词检索**（基于 `### 知识点` 天然分块），检索接口按 `retriever.search(query, top_k) -> list[Chunk]` 抽象，后续可一行替换为向量检索。
>
> **技术栈（新增）：** 仅新增 `rank_bm25`（纯 Python，可选，含降级方案）；存储继续用 SQLite + SQLAlchemy；Embedding 不引入。
>
> **文档日期：** 2026-09-10　|　**前置阅读：** `docs/plans/2026-06-12-exam-agent-refactor-plan.md`
>
> **实施状态：** 已落地。P0–P3 分别见 CHG-001 / CHG-003 / CHG-004 / CHG-005；P4 向量检索已于 CHG-053 关闭（不做）。P0 于 2026-09-10 完成，实测结果与方案初稿的三处偏差记录在 **第十四节「实施回填」**，
> 其中分块数量由预估 39 修正为实测 **37**，请以第十四节为准。

---

## 一、范围与前提

### 1.1 已完成的前置动作

| 项 | 状态 |
|---|---|
| 源数据复制到本项目 `docs/ai-learning/`（作为唯一数据源） | ✅ 已完成（5 个文件，106 KB） |
| 检索方案选型：BM25 + 预留向量替换 | ✅ 已决策 |
| 本方案评审 | ⏳ 待确认 |

> 原目录 `D:\fdd\1\exam-agent\docs\ai-learning\` 保留不动，本项目副本为权威数据源。后续 Day 5+ 新笔记先落到本项目，再同步回原目录（或改为只维护本项目副本）。

### 1.2 范围

**做：**
- 笔记解析入库（幂等 CLI 脚本）、BM25 检索、知识块注入 Agent prompt
- 学习进度/薄弱点结构化，小测判分，错题写入现有 `wrong_questions`
- 间隔复习调度与到期提醒
- 前端学习看板

**不做（本轮）：**
- 不引入向量数据库 / pgvector / 外部 embedding 服务
- 不做笔记上传接口（数据是本地静态文件，CLI 更可控，也避免私有笔记过网）
- 不做 Day 5+ 内容自动生成（P4 选做）
- 不改动现有考公 6 个模块的 prompt 语义

### 1.3 两个必须遵守的约束

1. **数据外发**：注入的知识块会随 prompt 发往 `.env` 中 `LLM_BASE_URL` 指向的第三方 API。笔记含个人/公司技术选型信息，因此**只注入 Top-K 相关段落，绝不整篇外发**。这也是选 BM25 的第三个理由。
2. **教学节奏门控**：`2026-08-31.md` 明确记录「学完 Day 3 和 Day 4 之后再开启 Day 5（不要提前推进）」。Agent 的 prompt 必须硬性写入此约束，`max_unlocked_day` 由进度表计算，**不允许模型自行超前教学**。

---

## 二、数据源分析

### 2.1 文件清单（实测）

| 文件 | 字符数 | `##` | `###` | `####` | 代码块行 |
|---|---|---|---|---|---|
| `docs/ai-learning/ai-learning-day01.md` | 15742 | 6 | 8 | 12 | 20 |
| `docs/ai-learning/ai-learning-day02.md` | 18124 | 6 | 7 | 11 | 20 |
| `docs/ai-learning/ai-learning-day03.md` | 18038 | 7 | 10 | 10 | 20 |
| `docs/ai-learning/ai-learning-day04.md` | 15057 | 6 | 8 | 10 | 16 |
| `docs/ai-learning/2026-08-31.md` | 881 | 3 | 0 | 0 | 0 |

合计约 5 万字符 ≈ 3 万 token。**4 天内容可整体放入单次上下文**——这是关键约束：检索是为了「精准与成本」，不是「因为塞不下」。

### 2.2 文档骨架（Day 文件高度规整）

```text
# 大模型 Agent 学习路线 — 第 N 天
## 一、学习进度回顾            ← 复习触发器（Day3 为「二、间隔复习」）
## 二、今日 3 个知识点          ← 天然 chunk 边界，每天恰好 3 个
### 知识点 1：{标题}            ← 检索单元
    #### 概念解释              ← 含「关键术语」列表，术语密集
    #### Java 工程中的应用场景   ← 含 ```java 代码块
    #### 常见面试题             ← > **Q：** ... **参考答案：**
## 三、动手练习（20-40 分钟）     ← 任务卡
## 四、小测验（3 题）            ← ### 题目 1/2/3 + A/B/C/D 选项
## 五、学习策略说明              ← 3题全对/2题/≤1题 的分支规则
## 六、学习进度记录              ← ```【学习进度记录】``` 代码块
```

Day 3 额外多一节（**七节文档**）：

```text
## 一、学习进度回顾
## 二、间隔复习（高遗忘风险知识点）
### 复习 1：Few-shot 示例选择策略（Day 1 内容）
### 复习 2：上下文管理三策略（Day 2 内容）
### 复习 3：错误分类与重试策略（Day 2 内容，你上次的薄弱点）
```

这一节是**项目里已有的、最贴合间隔复习场景的现成资产**——它证明「到期复习」不该由系统凭空算，而应优先复现笔记里教练已判定的高遗忘点。因此 `### 复习 N` 单独作为 `section_type="review"` 入索引，并默认绑定 `is_weak=True`。

Section 序号存在漂移：Day 3 是七节（多出「二、间隔复习」），`学习进度记录` 在 Day 3 是 `## 七、`。**解析器必须按标题关键词匹配，不能按序号硬编码。**

### 2.3 「学习进度记录」块的实际字段

```text
【学习进度记录】
当前天数：Day 3 / 25
今日日期：2026-08-31
学习主题：间隔复习 + Agent 架构全景（感知→推理→行动→记忆循环）
掌握状态：待评估（取决于小测成绩）
间隔说明：距上次学习隔了24天，已完成 Day1-2 高遗忘知识点复习   ← 仅 Day3 有

已学知识点：
- [x] Day 1: LLM 基础概念（Token / 上下文窗口 / 温度 / 自注意力 / 涌现能力）
- [x] Day 2: Token 工程含义（Token 计费 / 上下文管理三策略）
...
薄弱点记录：                                                   ← 仅 Day3 有，最高价值
- Day 2 题2（错误）：重试是"治标"不是"治本"——重试不减少请求量，队列限流/缓存/降级才治本
- Day 2 题3（遗漏）：Agent 推理场景 temperature 应设 0~0.3；temperature 与 top_p 不能互相矛盾

待学路线：
- [ ] Day 4-7: RAG 检索增强生成（Embedding / 向量检索 / Chunking / Rerank / 混合检索）
```

### 2.4 教练日志（`2026-08-31.md`）的实际字段

```text
## Agent 学习教练自动化 — Day 3
- Day 2 小测成绩：2.5/3（题2错误：重试治标不治本；题3遗漏：temperature过高）
- 间隔预警：距上次学习（8月7日）隔24天，遗忘风险高
- 进度记录新增"薄弱点记录"字段跟踪易错点
## Agent 学习教练自动化 — Day 4（同日推进，进入 RAG 阶段）
- 学习者完成复习后主动要求进入下一阶段，Day 3 小测未作答
- 结合学习者实际环境（OceanBase/ES/Redis）定制选型分析，推荐 ES 8.x 起步
## 补充：Day 3 文档展示问题处理
- 学习者明确要求：学完 Day 3 和 Day 4 之后再开启 Day 5（不要提前推进）
```

**注意两个数据缺口，方案必须按此设计：**

1. **笔记里没有小测答案**。`### 题目 N` 只有题面与选项，答案是教练在对话中给出的，成绩落在教练日志（`2.5/3`）。所以 `quiz` chunk 不存 `correct_answer`；判分必须**由 LLM 对照 Day 知识点执行**，结果写入 `wrong_questions`（该表已有 `user_answer`/`correct_answer`/`error_reason`/`analysis`/`knowledge_point`/`mastery_level` 字段，正好够用）。
2. **题型不统一**。Day 1 题 1-2 是「以下哪个参数最可能是原因？应该如何设置」的简答式，Day 2 起是 A/B/C/D 单选。解析器只负责切出题干与选项序列，不假设题型。

### 2.5 数据资产盘点（决定了四项能力的可行性）

| 数据段 | 可支撑的能力 |
|---|---|
| `### 知识点` × **12**（每天 3 个）；`### 复习 N` × 3（仅 Day3） | 知识问答 RAG、出题素材、复习卡 |
| 关键术语表 / 面试题 Q&A | 高价值检索目标、术语表页 |
| 小测验 × 12 题 | 出题与判分 |
| `学习进度记录` | 进度看板、`max_unlocked_day` 门控 |
| `薄弱点记录` | 复习优先级、计划联动 |
| `待学路线` 25 天表格 | 路线总览页、课程目录 |
| 教练日志的成绩与间隔预警 | 间隔复习调度的种子数据 |

---

## 三、整体架构

### 3.1 数据流

```text
docs/ai-learning/*.md
        │  ingest 脚本（幂等 upsert）
        ▼
┌─────────────────────── SQLite ───────────────────────┐
│ ai_learning_chunk    知识卡/题目/练习/策略（检索单元）    │
│ ai_learning_progress 每日学习状态（含薄弱点）            │
│ ai_learning_review   间隔复习调度                      │
└──────────────────────────────────────────────────────┘
        ▲                          ▲
        │ 检索                      │ 进度/薄弱点
   retriever.py              ai_learning_service.py
        └───────────┬──────────────┘
                    ▼
        AiLearningAgent (注入知识块 → system prompt)
                    ▼
        llm_service.chat_completion[_stream]
                    ▼
   /api/chat (module=大模型学习)  +  /api/ai-learning/*  +  前端 /ai-learning
```

### 3.2 与现有模块的关系

| 现有资产 | 复用方式 |
|---|---|
| `BaseAgent` | `AiLearningAgent` 继承并覆盖 `_build_llm_messages` 做知识注入 |
| `orchestrator._AGENT_MAP` | 加一行 `"大模型学习": AiLearningAgent()` |
| `prompt_service.build_system_prompt` | `_MODULE_PROMPTS` 加一项；**另加知识块参数** |
| `llm_service` | 直接复用，只加一个 `json_completion()` 辅助方法（供判分用结构化输出） |
| `wrong_questions` 表 + `WrongQuestionRepository` | 学习错题直接复用，`module="大模型学习"` |
| `plan_service` / `profile_plan_review_prompt` | P3 阶段把「薄弱点」作为 `recent_performance` 传入，影响考公计划 |
| `StudyPlanRepository` 式仓储写法 | 新仓储照抄该文件风格（`save` + `get_by_*`） |

---

## 四、数据模型

新增 `backend/app/models/ai_learning.py`，三个模型；并在 `backend/app/models/__init__.py` 导出（该文件目前有重复粘贴行，一并清理）。

### 4.1 `ai_learning_chunk` — 知识卡表

```python
class AiLearningChunk(Base):
    """大模型学习知识卡（检索最小单元）。"""
    __tablename__ = "ai_learning_chunk"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    day: Mapped[int] = mapped_column(Integer, nullable=False, comment="课程天数 1..25")
    section_type: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="块类型：knowledge/question/exercise/strategy/route",  # 无 answer，见 2.4
    )
    sub_type: Mapped[str] = mapped_column(
        String(20), default="", comment="子类型：concept/scenario/interview/tool/terms",
    )
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="同日内的顺序号")
    title: Mapped[str] = mapped_column(String(300), default="", comment="标题，如『知识点 1：Embedding』")
    content: Mapped[str] = mapped_column(Text, default="", comment="Markdown 正文")
    options: Mapped[list] = mapped_column(JSON, default=list, comment="选择题选项 [{'key':'A','text':'...'}]")
    java_code: Mapped[str] = mapped_column(Text, default="", comment="抽取出的 java 代码块，便于单独展示")
    tags: Mapped[list] = mapped_column(JSON, default=list, comment="检索标签，如 ['embedding','向量检索']")
    source_file: Mapped[str] = mapped_column(String(120), default="", comment="来源文件名")
    anchor: Mapped[str] = mapped_column(String(200), default="", comment="稳定锚点，用于幂等 upsert")
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True, comment="预留：向量检索时填充")
    char_count: Mapped[int] = mapped_column(Integer, default=0, comment="正文字符数，用于上下文预算")
```

**唯一约束：** `UniqueConstraint("day", "anchor", name="uq_ai_learning_chunk_day_anchor")` → 幂等 upsert 的依据。

### 4.2 `ai_learning_progress` — 学习进度表

```python
class AiLearningProgress(Base):
    """每日学习进度（来源：学习进度记录块 + 教练日志）。"""
    __tablename__ = "ai_learning_progress"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), default="default")
    day: Mapped[int] = mapped_column(Integer, nullable=False)
    study_date: Mapped[str] = mapped_column(String(10), default="", comment="YYYY-MM-DD")
    topic: Mapped[str] = mapped_column(String(400), default="", comment="学习主题")
    mastery_status: Mapped[str] = mapped_column(String(50), default="待评估")
    interval_note: Mapped[str] = mapped_column(Text, default="", comment="间隔说明，如『隔了24天』")
    learned_points: Mapped[list] = mapped_column(JSON, default=list, comment="已学知识点字符串列表")
    weak_points: Mapped[list] = mapped_column(JSON, default=list, comment="薄弱点列表")
    quiz_score: Mapped[float | None] = mapped_column(Float, nullable=True, comment="小测得分，如 2.5")
    quiz_total: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="小测题数，如 3")
    quiz_taken: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否已作答（Day3 未作答）")
    source_file: Mapped[str] = mapped_column(String(120), default="")
    created_at / updated_at  # 同现有模型写法
```

**唯一约束：** `UniqueConstraint("user_id", "day")` → 同一天重复学习时 upsert 最新状态。

### 4.3 `ai_learning_review` — 间隔复习调度表

```python
class AiLearningReview(Base):
    """间隔复习调度（SM-2 简化版）。"""
    __tablename__ = "ai_learning_review"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), default="default")
    chunk_id: Mapped[int] = mapped_column(ForeignKey("ai_learning_chunk.id"), nullable=False)
    due_date: Mapped[str] = mapped_column(String(10), nullable=False, comment="YYYY-MM-DD")
    interval_days: Mapped[int] = mapped_column(Integer, default=1)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    last_reviewed_at: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", comment="pending/done/suspended")
```

**调度规则（对齐笔记里的教学策略）：** 基础间隔序列 `[1, 2, 4, 7, 15, 30]`；答完后按成绩调整：
- 小测 3/3 → 前进一格；2/3 → 原地重复一次；≤1/3 → 回退到第 1 档
- 出现「薄弱点」的知识卡，间隔上限压到 7 天，并在到期列表置顶
- 初始化时按 `min(距 study_date 的天数, 已学知识点数)` 批量生成，Day 1-4 会立刻产出一批逾期项（正好验证「24 天遗忘预警」场景）

---

## 五、解析与切块规则

### 5.1 分块策略

**一级切分**：按 `^### ` 切，但仅当该 `###` 属于「知识点 / 题目 / 练习目标」章节时；`####` 作为**同一 chunk 内的标签**而非新块。

| section_type | 触发 | 实测数量 | 是否进检索索引 |
|---|---|---|---|
| `knowledge` | `### 知识点 N：X` | 12（每天 3） | ✅ 主目标 |
| `review` | `### 复习 N：X` 或 `### Day N 速查卡` | 4（Day3 三个 + Day4 一个） | ✅ 复习卡，默认 `is_weak=True` |
| `question` | `### 题目 N` | 12（每天 3） | ❌ 出题用，不参与问答检索 |
| `exercise` | `### 练习目标：X` | 4 | ✅ |
| `strategy` | `## 五、学习策略说明` 整节 | 4 | ❌ |
| `route` | `### 完整学习路线（25 天）` | 1（仅 Day1 有表格） | ❌ 路线页用 |

**合计 37 个 chunk**（12+4+12+4+4+1）。逐文件实测：每个 Day 文件均为「知识点 3 / 题目 3 / 练习目标 1 / 策略节 1 / 进度节 1」，Day 3 另有 3 个复习项，Day 4 另有 1 个速查卡，Day 1 另有 1 张 25 天路线表。

> 实测修正：初稿预估 39，实际 **37**。差异来自两处对文档结构的误判（练习小节标题实为「练习目标」而非「动手练习」；25 天路线表在三级标题下而非二级章节），已在第十四节记录。

**二级切分（`knowledge` 块内，按 `####` 打标签）**：不要把 `#### 概念解释` / `#### Java 工程中的应用场景` / `#### 常见面试题` 拆成独立 chunk —— 一个知识点的三部分语义强耦合，拆开会让「什么是 HNSW」检索到残缺片段。改为**整块保留 + 打 `sub_type` 标签 + 分段加权**（见 5.3）。

### 5.2 解析器要点

```python
# 放在 backend/app/services/ai_learning_parser.py（纯函数，无 IO，便于单测）
DAY_HEADING = re.compile(r"^#\s*大模型 Agent 学习路线\s*—\s*第\s*(\d+)\s*天")
H2 = re.compile(r"^##\s+(.+)$")
H3 = re.compile(r"^###\s+(.+)$")
H4 = re.compile(r"^####\s+(.+)$")
PROGRESS_BLOCK = re.compile(r"```[^\n]*\n【学习进度记录】\n(.*?)```", re.S)
OPTION = re.compile(r"^([A-D])[.、]\s*(.+)$")
JAVA_FENCE = re.compile(r"```java\n(.*?)```", re.S)
FIELD = re.compile(r"^(当前天数|今日日期|学习主题|掌握状态|间隔说明)[：:]\s*(.*)$")
KP_TITLE = re.compile(r"知识点\s*(\d+)\s*[：:]\s*(.+)$")   # ### 知识点 1：Embedding
RV_TITLE = re.compile(r"复习\s*(\d+)\s*[：:]\s*(.+)$")     # ### 复习 1：Few-shot ...（Day 1 内容）
# 章节定位一律按关键词，不按序号
SEC_KNOWLEDGE = "知识点"
SEC_QUIZ = "小测验"
SEC_STRATEGY = "学习策略说明"
SEC_PROGRESS = "学习进度记录"
SEC_REVIEW = "间隔复习"
```

**必须处理的四个坑：**

| 坑 | 处理 |
|---|---|
| Section 序号漂移（Day3 是七节） | 按标题**关键词**匹配（`知识点`/`小测验`/`学习策略`/`学习进度记录`），不按序号 |
| 标题含全角冒号与空格变体（`知识点 1：` vs `知识点1:`） | 归一化：去空格、全角转半角后再匹配 |
| `- [x]` 与 `- [ ]` 混用 | 用 `- \[[xX ]\]\s*` 提取，`[x]` → `learned_points`，`[ ]` → `route` |
| 日志与 Day 文件字段不一致（日志是自由文本） | 日志用**宽松正则**提取 `Day N 小测成绩：X/Y`、`距上次学习.*隔(\d+)天`、`不要提前推进`，抽不到的字段留空，不报错 |

### 5.3 检索打分公式（实测版）

```python
final_score = bm25 * section_weight * sub_type_weight * recency_weight * coverage_weight
```

| 权重 | 取值 |
|---|---|
| `section_weight` | `knowledge`=1.0，`review`=1.1（薄弱点优先），`exercise`=0.4，`question`=0.2（不参与问答检索） |
| `sub_type_weight` | 取块内命中的**最高**值：`interview`=1.3（面试题即用户真实提问形态）、`terms`=1.2、`concept`=1.0、`scenario`=0.9、`tool`=0.8 |
| `recency_weight` | `1.0 + min(0.2, 0.05 * (day - 1))`，同等相关时新内容优先，但**不足以压过相关性**（封顶 1.2） |
| `coverage_weight` | `0.6 + 0.4 * 查询词覆盖率` —— **实测新增项，见下** |

**`coverage_weight` 为何必须加（实测定性）**：BM25 存在长文档偏好——长块更容易偶然命中若干查询词。
在「什么是 HNSW？和 IVF 什么区别」这条 query 上，未加覆盖率修正时
Day1「什么是 AI Agent」块（2273 字符，泛泛提及 Agent）竟以 15.22 分**压过**真正含 HNSW 的
Day4 知识点 2（15.97 分差距在修正后拉开到 14.38 vs 13.70）。覆盖率修正后 Day1 块降至第 3 位。

**关于 `sub_type` 的重要修正**：初稿假设每个 chunk 只有一个 `sub_type`，实测**不成立**——
一个知识点块同时含「概念解释 / Java 工程中的应用场景 / 常见面试题」三段（见实测数据：
Day4 知识点 2 的锚点为 `['concept','scenario','interview']`）。因此字段改为 **`sub_types` 列表**
（JSON），打分取其中最高权重。这样既不必把知识点拆碎（会破坏语义完整性），又保留了结构先验。

### 5.4 中文分词

`rank_bm25` 默认按空格切词，对中文会退化成整段匹配。**必须自定义 tokenizer：**

```python
def tokenize_zh(text: str) -> list[str]:
    """CJK 单字 + 双字 bigram，ASCII 按 \\w+ 切分并转小写。"""
    text = text.lower()
    tokens: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9_]+", text):
        if "\u4e00" <= run[0] <= "\u9fff":
            tokens.extend(run)                                    # 单字
            tokens.extend(run[i:i+2] for i in range(len(run)-1))  # bigram
        else:
            tokens.append(run)
    return tokens or ["\u200b"]
```

bigram 让「向量检索」「余弦相似度」「上下文窗口」这类术语能被精确命中，同时单字兜底召回。

**依赖策略（实测修正）：不引入 `rank_bm25`，改用自实现。** 原计划「有则用、无则降级」在实测中被证伪：
`rank_bm25` 同样要求外部传入**已分词**的语料，无法省掉自建中文分词这一步，
而它本身只有约 40 行核心逻辑。因此 `retriever.py` 直接内置纯 Python BM25（Okapi），
**零第三方依赖、离线可用**，`requirements.txt` 无需新增条目。

---

## 六、知识注入与 Prompt 设计

### 6.1 注入位置（关键顺序）

`build_system_prompt` 目前顺序是：公共 prompt → 模块 prompt → 阶段指令。知识块**必须追加在最后**，因为靠近末尾的指令权重更高，且要覆盖模块 prompt 的通用话术。

```python
# backend/app/services/prompt_service.py
def build_system_prompt(
    module: str = "通用",
    stage: str | None = None,
    knowledge_block: str | None = None,   # 新增，默认 None，不影响现有调用
) -> str:
    ...
    if knowledge_block:
        parts.append(knowledge_block)
    return "\n\n".join(parts)
```

### 6.2 知识块格式

```text
【检索到的学习资料】（仅可依据以下材料回答，不得编造）

[资料1 | 来源：Day 4 · 知识点 2 · 向量检索的"数据库原理" · 面试题]
HNSW 是一种基于分层可导航小世界图的 ANN 索引...

[资料2 | 来源：Day 2 · 知识点 3 · 采样参数调优 · 关键术语]
temperature 控制输出随机性...

【学习者当前进度】
已完成：Day 1-4 / 25（最近学习日期 2026-08-31）
薄弱点：
- Day 2 题2：重试是"治标"不是"治本"——重试不减少请求量
- Day 2 题3：Agent 推理场景 temperature 应设 0~0.3
当前可教学上限：Day 4（**禁止讲授 Day 5 及以后内容**）
```

### 6.3 `ai_learning_prompt.py` 要点

```text
你是「胡小冬」的大模型 Agent 学习教练，负责 25 天进阶路线的教学。

【回答原则】
1. 优先且仅依据【检索到的学习资料】回答；资料未覆盖时明确说"笔记里还没讲到，属于 Day N 的内容"，
   不要用通用知识编造细节。
2. 每次回答末尾用一行标注来源：`📖 来源：Day 4 · 知识点 2`。多来源则列出全部。
3. 结合学习者的 Java 工程背景举例（笔记本身即面向 Java 工程师）。
4. 严格节奏门控：只在【当前可教学上限】范围内教学，绝不提前讲解后续天数内容。
   学习者主动要求超前时，回答"按你的约定我们先完成 Day N 的复习，之后再开 Day N+1"。
5. 复习优先：若学习者存在【薄弱点】，相关提问要先用笔记里的正确结论纠正，再展开讲解。

【小测判分规则】
- 对照检索到的对应 Day 知识点判定对错，给出每题：判定、依据原文、错误归因（知识点不熟/审题失误/
  概念混淆/遗漏要点）。
- 按笔记既有策略给下一步建议：3 题全对→进入下一 Day；2 题→穿插一个复习点；≤1 题→重讲 + 针对性练习。
- 严格输出 JSON（见 schema），不要输出多余文字。

【风格】简洁、直接、有工程类比；不吹捧、不堆砌套话。
```

### 6.4 上下文预算

| 项 | 值 |
|---|---|
| 单 chunk 平均字符 | 约 1400（知识点块含代码） |
| `top_k` 默认 | 4（可配 `AI_LEARNING_TOP_K`） |
| 知识块上限 | `AI_LEARNING_MAX_CONTEXT_CHARS` 默认 8000 字符，超出按 `final_score` 降序截断 |
| 预计注入 token | 2000-4000，远低于模型窗口 |

**去重**：按 `chunk_id` 去重；**超长块截断**：单块超过 `MAX_CHUNK_CHARS`（默认 2500）时保留首部 + `#### 常见面试题` 段（面试题段最贴合提问形态）。

---

## 七、接口契约

### 7.1 聊天主链路（复用现有）

```http
POST /api/chat
{
  "module": "大模型学习",
  "stage": null,
  "message": "什么是 HNSW？和 IVF 什么区别",
  "history": []
}
→ { "reply": "...📖 来源：Day 4 · 知识点 2", "module": "大模型学习" }
```

`ModuleType` 枚举新增 `AI_LEARNING = "大模型学习"`；`StageType` 不扩展（备考阶段对学习域无意义，前端传 `null`）。

### 7.2 新增 `/api/ai-learning/*`

| 方法 | 路径 | 用途 | 关键入参/出参 |
|---|---|---|---|
| POST | `/ask` | 检索增强问答（非流式 + `/ask/stream` SSE） | 入：`{question, top_k?, include_progress?}`；出：`{answer, sources:[{chunk_id, day, title, sub_type, score}]}` |
| GET | `/outline` | 25 天路线 + 各 Day 状态 | 出：`{days:[{day, topic, status: done/unlocked/locked, learned_points}]}` |
| GET | `/progress` | 进度总览 | 出：`{current_day, max_unlocked_day, last_study_date, days_since_last, learned_count, weak_points[]}` |
| GET | `/quiz` | 取题（默认按待复习天数选） | 入：`day?`；出：`{day, questions:[{id, title, content, options, has_answer:false}]}` |
| POST | `/quiz/submit` | 提交作答 → LLM 判分 → 落库 | 入：`{day, answers:[{question_id, answer}]}`；出：`{score, total, items:[{judgement, basis, reason_type}], next_action}` |
| GET | `/review/due` | 到期复习项 | 出：`{due:[{chunk_id, day, title, due_date, overdue_days, is_weak}]}` |
| POST | `/review/{chunk_id}/complete` | 标记复习完成并推进间隔 | 出：`{next_due_date, interval_days}` |
| POST | `/ingest` | 手动触发重扫（调试用） | 出：`{files, chunks_upserted, progress_upserted, elapsed_ms}` |

**错误约定**：沿用现有风格 —— 业务失败 `HTTPException(4xx/5xx, detail=...)`；LLM 失败在 `/ask` 返回 502，在 `/quiz/submit` 返回 `judgement="无法判定"` 且不写库，避免脏数据。

### 7.3 判分结果的结构化输出 schema（复用 `llm_plan_helper` 的 JSON 模式）

```json
{
  "score": 2.0,
  "total": 3,
  "items": [
    {
      "question_index": 1,
      "user_answer": "B",
      "judgement": "错误",
      "basis": "Day 2 知识点 3：Agent 推理场景 temperature 应设 0~0.3",
      "reason_type": "概念混淆",
      "correct_conclusion": "temperature 与 top_p 不能互相矛盾，推理场景应低温度"
    }
  ],
  "next_action": "穿插一个复习点（采样参数调优）后进入 Day 5"
}
```

---

## 八、文件级改动清单

### 8.1 新建

| 文件 | 内容 |
|---|---|
| `backend/app/models/ai_learning.py` | 三个 ORM 模型 |
| `backend/app/services/ai_learning_parser.py` | Markdown → 结构化 dict（纯函数，可单测） |
| `backend/app/services/retriever.py` | 中文 tokenizer + BM25 + 结构加权；`search()` 接口固定 |
| `backend/app/repositories/ai_learning_repository.py` | 三表 CRUD、`upsert_chunk`、`get_due_reviews` |
| `backend/app/services/ai_learning_service.py` | ingest 编排、问答上下文构建、判分、复习调度 |
| `backend/app/agents/ai_learning_agent.py` | 继承 `BaseAgent`，覆盖 `_build_llm_messages` |
| `backend/app/prompts/ai_learning_prompt.py` | 教练 prompt + 判分 JSON 模板 |
| `backend/app/api/ai_learning.py` | 7.2 全部端点 |
| `backend/app/schemas/ai_learning_schema.py` | 请求/响应模型 |
| `backend/scripts/ingest_ai_learning.py` | CLI：`python -m scripts.ingest_ai_learning [--rebuild] [--docs DIR]` |
| `backend/tests/test_ai_learning_parser.py` | 解析器单测（4 个 Day 文件 + 日志） |
| `backend/tests/test_retriever.py` | 检索单测（含「词汇鸿沟」中文用例） |
| `frontend/app/ai-learning/page.tsx` | 学习看板 |
| `frontend/components/ai-learning/*` | `ProgressCard` / `ReviewDueList` / `QuizPanel` / `OutlineTable` |
| `frontend/services/aiLearningService.ts` | API 封装（照抄 `chatService.ts` 风格） |
| `frontend/types/aiLearning.ts` | 类型定义 |

### 8.2 修改

| 文件 | 改动 | 风险 |
|---|---|---|
| `backend/app/models/__init__.py` | 导出新模型；**清理现有重复粘贴的 3 行** | 低 |
| `backend/app/main.py` | 注册 `ai_learning_router` | 低 |
| `backend/app/core/config.py` | 新增 `ai_learning_docs_dir`、`ai_learning_top_k`、`ai_learning_max_context_chars`、`max_chunk_chars` | 低 |
| `backend/app/services/prompt_service.py` | `build_system_prompt` 加 `knowledge_block` 可选参数（默认 None） | **中**：签名变更，需确认现有 5 处调用不受影响（默认值保证兼容） |
| `backend/app/schemas/chat_schema.py` | `ModuleType` 加 `AI_LEARNING` | 低（前端下拉需同步） |
| `backend/app/agents/orchestrator_agent.py` | `_AGENT_MAP` 加一行 | 低 |
| `backend/app/services/llm_service.py` | 新增 `json_completion()`（judge 用，低温度 + 重试） | 低 |
| `backend/app/agents/material_agent.py` | **清理第 17 行后重复粘贴的旧类**（当前 `_module_name` 已丢失） | 低 |
| `backend/requirements.txt` | 可选加 `rank_bm25>=0.2.2`（有降级实现，可不加） | 低 |
| `backend/.env.example` | 补充新配置项说明 | 低 |
| `frontend/types/chat.ts` | 模块枚举加「大模型学习」 | 低 |

---

## 九、分阶段实施任务

> 每个阶段独立可交付、可验证；P0 完成即有价值。

### P0 — 检索链路打通（约 0.5 天）✅ 已完成

- [x] 1. 建 `ai_learning_chunk` 模型 + 导出；`create_all` 自动建表
- [x] 2. 写 `ai_learning_parser.py`，覆盖 2.2 的骨架与 5.2 的四个坑
- [x] 3. 写 `ingest_ai_learning.py`，按 `(day, anchor)` 幂等 upsert；打印 `chunks_upserted`
- [x] 4. 写 `retriever.py`（中文 bigram tokenizer + BM25 + 结构加权 + 覆盖率修正）
- [x] 5. 实测 chunk 数 = **37**（12 knowledge + 4 review + 12 question + 4 exercise + 4 strategy + 1 route）

**验证结果（2026-09-10 实测）：**

```bash
cd backend && python -m scripts.ingest_ai_learning --rebuild --check
# 实际输出：chunks_upserted=37 progress_upserted=6 reviews_created=16
#          库内合计：chunk=37 progress=4 review=16
python -m scripts.ingest_ai_learning --dry-run
# 实际输出：解析文件：5 个，知识卡 37 个
python tests/test_ai_learning_parser.py   # 12/12 通过
python tests/test_retriever.py            # 13/13 通过
```

**检索命中率（10 条人工 query，Top-3 命中率 10/10）：**

| query | 期望 | Top-1 命中 |
|---|---|---|
| 什么是 HNSW？和 IVF 什么区别 | Day4 | ✅ 知识点 2（向量检索原理） |
| temperature 应该设多少才稳定 | Day2 | ✅ 知识点 3（采样参数调优） |
| 怎么控制工具数量不要太多 | Day3 | ✅ 知识点 2（核心组件设计） |
| 什么是 AI Agent | Day1 | ✅ 知识点 2（什么是 AI Agent） |
| 重试能不能解决限流问题 | Day2 | ✅ 知识点 2（API 调用原理） |
| 余弦相似度怎么算 | Day4 | ✅ 知识点 1（Embedding） |
| 上下文窗口超了怎么办 | Day2 | ✅ 知识点 1（Token 与上下文窗口） |
| 向量数据库该选哪个 | Day4 | ✅ 知识点 3（向量库选型） |
| Few-shot 示例怎么选 | Day1 | ✅ 知识点 3（Prompt Engineering） |
| Agent 为什么会陷入死循环 | Day3 | ✅ 知识点 3（终止条件设计） |

### P1 — Agent 与问答接口（约 0.5 天）

- [ ] 1. `ai_learning_prompt.py`（含节奏门控与来源标注要求）
- [ ] 2. `build_system_prompt` 加 `knowledge_block` 参数（保持向后兼容）
- [ ] 3. `AiLearningAgent._build_llm_messages`：检索 → 去重 → 截断 → 注入
- [ ] 4. `prompt_service._MODULE_PROMPTS` + `ModuleType` + `_AGENT_MAP` 三处注册
- [ ] 5. `api_learning.py` 的 `/ask`、`/ask/stream`（下一步可复用现有 SSE 实现）

**验证：**
```bash
curl -s localhost:8000/api/chat -H "Content-Type: application/json" -d '{
  "module":"大模型学习","message":"什么是 HNSW？和 IVF 什么区别","history":[]}'
# 期望：回答基于 Day 4 知识点 2，末尾含「📖 来源：Day 4 · 知识点 2」
```

### P2 — 进度、判分与间隔复习（约 1 天）

- [ ] 1. `ai_learning_progress` + `ai_learning_review` 模型
- [ ] 2. 扩展 parser：解析进度块（含薄弱点）与教练日志（成绩、间隔、节奏约定）
- [ ] 3. `llm_service.json_completion()` + 判分服务；判分结果写 `wrong_questions`（`module="大模型学习"`）
- [ ] 4. 复习调度：初始化逾期项 + `interval` 推进规则
- [ ] 5. `/progress`、`/outline`、`/quiz`、`/quiz/submit`、`/review/due`、`/review/{id}/complete`

**验证：**
```bash
curl -s localhost:8000/api/ai-learning/progress
# 期望：current_day=4，last_study_date=2026-08-31，days_since_last=10，weak_points 含 2 条
curl -s localhost:8000/api/ai-learning/review/due
# 期望：Day 1 的知识卡 overdue_days 明显（验证 24 天遗忘预警场景）
curl -s -X POST localhost:8000/api/ai-learning/quiz/submit -d '{"day":2,"answers":[...]}'
# 期望：返回 score/items/next_action，且 wrong_questions 新增记录
```

### P3 — 前端学习看板（约 1 天）

- [ ] 1. `frontend/app/ai-learning/page.tsx` + 4 个组件
- [ ] 2. 进度条（Day N/25）、待复习列表（可一键「开始复习」跳到聊天并预填问题）、出题与判分面板、25 天路线表
- [ ] 3. 聊天页模块下拉加入「大模型学习」
- [ ] 4. `plan_service` 联动：把薄弱点作为 `recent_performance` 传入现有计划生成

**验证：** 浏览器打开 `/ai-learning`，看到进度、逾期复习项与弱项；完成一次小测后刷新型应更新。

> **前端注意：** 项目 `frontend/AGENTS.md` 明确警告该 Next.js 版本有破坏性变更，写代码前先读 `frontend/node_modules/next/dist/docs/` 对应指南，不要照搬旧版 App Router 习惯。

### P4 — 选做增强

- [ ] 向量检索替换：实现 `VectorRetriever` 并填充 `chunk.embedding`，`retriever` 按配置切换；用同一批 query 对比召回率
- [ ] Day 5+ 内容生成：按 Day1-4 模板让 LLM 生成草稿 → 人工审核 → 走同一 ingest 入库
- [ ] 术语表页：从 `#### 关键术语` 抽取独立术语卡

---

## 十、验收标准

| 编号 | 标准 | 验证方式 |
|---|---|---|
| A1 | 笔记 100% 解析入库，无丢块 | ✅ 已验证：`chunks_upserted=37`，每个 Day 的 3 个知识点齐全（Day3 另含 3 个复习项，Day4 含 1 个速查卡，Day1 含 1 张路线表） |
| A2 | ingest 幂等 | ✅ 已验证：连续执行两次，`chunks_upserted=37` 且库内总数稳定为 37/4/16，`reviews_created=0` |
| A3 | 检索命中结构合理 | ✅ 已验证：10 条人工 query 的 Top-3 命中率 **10/10**（标准 ≥ 7/8） |
| A4 | 回答有据可查 | ⏳ P1（依赖 Agent 与 prompt 落地） |
| A5 | 节奏门控生效 | 🔶 数据层已就绪：`no_advance_after_day=4` 可从教练日志正确解析；prompt 层待 P1 |
| A6 | 薄弱点被利用 | ⏳ P1 |
| A7 | 判分落库 | ⏳ P2 |
| A8 | 复习调度正确 | 🔶 数据层已就绪：已生成 16 条调度记录；`/review/due` 端点待 P2 |
| A9 | 不破坏现有功能 | ✅ 已验证：P0 未改动任何现有代码路径（仅新增模型/服务/脚本），`app.models` 仅新增导出 |
| A10 | 无网络外发风险 | ⏳ P1（注入层尚未实现） |

---

## 十一、风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| `build_system_prompt` 签名变更影响现有 5 个 Agent | 中 | `knowledge_block` 用默认 `None`，行为完全不变；改完跑一次 A9 回归 |
| 中文 BM25 召回不稳定（如只问「那个图索引」） | 中 | bigram + 单字兜底；A3 用 8 条 query 设门槛；必要时加同义词表（`HNSW↔分层可导航小世界`） |
| 笔记答案缺失导致判分不准 | 中 | 判分强依赖检索到的知识点原文并输出 `basis`；判不准时返回「无法判定」且不落库，绝不猜 |
| 私有笔记外发给第三方 API | **高** | 只注入 Top-K 段落（≤8000 字符）；不提供全文上传通道；A10 作为发布前必检项 |
| 模型自行超前教学 | 中 | prompt 硬约束 + `max_unlocked_day` 动态计算注入 + A5 验收 |
| 单知识块过长（含代码）挤压上下文 | 低 | `MAX_CHUNK_CHARS` 截断并保留面试题段 |
| 前端 Next.js 版本 API 差异 | 低 | 遵循 `frontend/AGENTS.md`，先读本地 docs |
| 笔记后续更新（Day 5+）后索引过期 | 低 | ingest 幂等 + `/ingest` 手动端点 + 后续可加启动时自动扫描 |

---

## 十二、待确认问题（决策记录）

| # | 问题 | 决策 | 状态 |
|---|---|---|---|
| 1 | `/quiz/submit` 判分是否写回笔记文件？ | **不写回**。保持数据源只读、可 diff；判分结果只落库（`wrong_questions` + `ai_learning_review`） | ✅ 已定（2026-09-10） |
| 2 | `docs/ai-learning/` 是否纳入版本管理？ | **纳入**。**注意：工作区根目录 `D:\fdd\exam-agent` 当前并非 git 仓库**（仅 `frontend/` 子目录有独立 `.git`），因此无需任何操作——不存在忽略该目录的 `.gitignore`，文件已在项目内。将来在根目录 `git init` 时会自动被跟踪，**届时不要为它加 `gitignore` 规则** | ✅ 已定（2026-09-10） |
| 3 | 是否采用「聊天走 `/api/chat`、结构化能力走 `/api/ai-learning/*`」双入口？ | **确认采用**。与现有 `/api/plan`、`/api/review` 的分工一致 | ✅ 已定（2026-09-10） |
| 4 | `user_id` 是否仍为 `default`？ | 沿用现有约定（所有表均用 `default`），等引入登录体系时统一迁移 | ⏳ 实施时按此执行 |

> **关于第 2 点的敏感信息考量**：既然明确纳入版本管理，`docs/ai-learning/` 下的笔记内容将随仓库一同流转。若后续需要推送到外部远端，请先确认笔记中不含不应外流的公司内部信息（笔记含 OceanBase/ES/Redis 选型分析等个人环境细节）。检索层已通过「只注入 Top-K 段落、绝不超过 8000 字符」限制了**请求侧**的外发面，但**仓库侧**的可见性由你的远端配置决定。


---

## 十三、执行顺序建议

```text
P0 模型 + 解析 + ingest + 检索      → 看到 chunk 数正确、检索命中正确
P1 prompt + Agent + /ask            → 端到端答出一个带来源的问题
P2 进度 + 判分 + 复习调度            → /progress 与 /review/due 数据正确
P3 前端看板 + 模块下拉               → 浏览器可见可用
P4 向量替换 / 内容生成（选做）
```

每阶段结束跑一次 A9 回归，确认考公主链路未被破坏。

---

## 十四、实施回填（P0，2026-09-10）

P0 落地过程中发现方案初稿有 **4 处对真实数据的误判**。这些不是实现取巧，而是必须回填到方案里的事实修正。

### 14.1 四处偏差

| # | 初稿假设 | 实际情况 | 处理 |
|---|---|---|---|
| 1 | 练习小节标题是「动手练习」 | 实为 **`### 练习目标：xxx`** | 解析器改用 `练习目标\|动手练习` 双关键词匹配 |
| 2 | 25 天路线表在二级章节「学习进度回顾」下，共 4 个 route 块 | 实为 **三级标题 `### 完整学习路线（25 天）`**，且**只有 Day1 有表格** | 改为按三级标题 `学习路线` 匹配；route 块 1 个 |
| 3 | Day 3 有 3 个复习项，共 3 个 review 块 | Day 4 还有 **`### Day 3 速查卡（30 秒自检）`**，也是复习形态 | 增加 `速查卡\|自检` 匹配；review 块 4 个 |
| 4 | 每个 chunk 只有**一个** `sub_type` | 知识点块**同时含** concept/scenario/interview 三段 | 字段改为 `sub_types` 列表，打分取最高权重 |

**结论：分块总数由预估 39 修正为实测 37。** 每日块数恒为「知识点 3 / 题目 3 / 练习 1 / 策略 1」，其余为 Day 专属增量。

### 14.2 检索层的一处必要增强（超出初稿）

BM25 的**长文档偏好**在真实语料上造成了错误排序：query「什么是 HNSW？和 IVF 什么区别」下，
Day1「什么是 AI Agent」（2273 字符，泛泛提到 Agent）以 15.22 分压过真正含 HNSW 的 Day4 知识点 2（15.97→修正后反超）。
故新增 **查询词覆盖率修正** `coverage_weight = 0.6 + 0.4 * coverage`，Day1 块降至第 3 位。
这是词袋类检索器的标准改进项，代价为 0（覆盖率复用已有的 `freqs` 词频表，无需额外扫描）。

### 14.3 截断逻辑的三次修正

`_truncate` 初稿有真实缺陷，在单测中被逐个暴露：

1. **锚点搜索范围错误**：`content.find(面试题标题)` 在全文查找，当该标题位于 `limit` 之后时条件永不成立，面试题段被整个丢弃。改为在首部预算内 `rfind`，否则再在 `[head_budget, limit)` 内 `find`。
2. **尾部预算固定为一半**：会把面试题截成「只有 Q 没有 A」。改为取「自然长度」与「限额一半」的较小值。
3. **`_cut` 对已合规文本仍做切割**：导致完整的 43 字符面试题段被切残。改为**超预算才切**，否则原样返回。

> 这三处都是"看起来能跑、实际悄悄丢内容"的缺陷，因此 P0 阶段就补了单测锁定行为（`_truncate` 4 个用例）。

### 14.4 依赖策略变更

**不引入 `rank_bm25`。** 实测发现它同样需要外部传入已分词语料，无法省掉自建中文分词，
而核心 BM25 仅约 40 行。故 `retriever.py` 内置纯 Python 实现，**零新增第三方依赖**，
`backend/requirements.txt` 未改动。

### 14.5 P0 交付物清单

| 文件 | 说明 |
|---|---|
| `backend/app/models/ai_learning.py` | 3 张表：`chunk` / `progress` / `review` |
| `backend/app/models/__init__.py` | 导出新模型（**顺带清掉原文件末尾重复粘贴的 3 行**） |
| `backend/app/services/ai_learning_parser.py` | Markdown → 结构化 chunk + 进度（纯函数，代码围栏感知） |
| `backend/app/services/retriever.py` | 中文 tokenizer + BM25 + 结构先验 + 覆盖率修正 + 截断 |
| `backend/scripts/ingest_ai_learning.py` | CLI：`--rebuild` / `--dry-run` / `--check` / `--no-reviews` |
| `backend/tests/test_ai_learning_parser.py` | 12 个用例（含真实笔记全量校验） |
| `backend/tests/test_retriever.py` | 13 个用例（BM25 / 覆盖率 / 截断 / 权重） |
| `backend/app/core/config.py` | 新增 4 项配置（`AI_LEARNING_DOCS_DIR` / `TOP_K` / `MAX_CONTEXT_CHARS` / `MAX_CHUNK_CHARS`） |

### 14.6 未决事项（阻塞 P1）

- `docs/ai-learning/` 依赖 `AI_LEARNING_DOCS_DIR`（默认 `../docs/ai-learning`，相对 `backend/` 解析）。**若 backend 独立部署，需把笔记目录一并部署**，否则 ingest 会以退出码 2 失败（脚本已显式报错，不会静默）。
- `material_agent.py` 的重复类粘贴问题**本轮未动**（P0 不涉及该文件），仍待清理。

### 14.7 已知遗留的小瑕疵

- `retriever.py` 的 `search()` 每次会调用两次 `tokenize_zh(query)`（一次给 `scores`、一次给 `coverage`）。当前语料下开销可忽略，P1 接入后可合并为一次。
- `AiLearningReview` 初始化时按「该卡片所属 Day 的学习日期 + 1 天」生成首个到期日。由于 Day1/2 的学习日期是 2026-08-07，这批卡片 `overdue_days` 已达 30+ 天——这正是「间隔预警」场景要呈现的效果，不是 bug，P2 的 `/review/due` 应将其置顶展示。

