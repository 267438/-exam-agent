# 自定义课程「资料地图 + 按天映射」设计规格

> 状态：已实施（2026-09-19，见 CHG-040）
> 前置：`docs/specs/2026-09-12-custom-learning-plan-design.md`（自定义课程模块本体）
> 关联变更：CHG-024（JSON Output）、CHG-026（AI 审查，本次**不动**）、CHG-035（异步生成与时钟）
>
> ⚠️ 落地订正：ref 标识沿用库里**真实 anchor** `material:{id}:{seq}`（如 `material:1:3`），
> 而非本规格初稿写的 `m{id}:{seq}`——索引、`valid_refs`、`get_chunks_by_anchors` 共用同一命名空间，
> 零翻译层、零数据迁移。下文示例已按真实格式改正。

## 一、问题与范围

### 1.1 要解决的问题

materials 模式下，用户上传的资料（上限 3 份 / 共 20 万字符）对生成链路的可见度严重不足：

| 环节 | 现状 | 问题 |
|---|---|---|
| 大纲生成 | `_material_blocks` 全量切块后 `_join_blocks` **顺序截断**前 8000 字符（`OUTLINE_MATERIAL_BUDGET`） | 不是检索。5 万字符资料只有前 16% 对大纲可见；大纲决定整门课的结构，此处失真全盘皆歪 |
| 讲义生成 | query = `day_title + objectives`，BM25 检索 top-5 资料块（6000 字符预算） | query 是大纲模型自己拟的标题，与资料原文词面重叠不可控；中文短 query + BM25 召回粗糙 |
| AI 审查 | 审查模型看不到资料原文（CHG-026 明确禁止审「忠于资料」） | materials 模式下「忠于资料」无人把关（本规格不解决，见 1.3） |

### 1.2 设计假设（用户未澄清，按保守取值）

- 资料规模按**中等偏大**（数万字符）设计，兼容接近 20 万字符上限的最坏情况。
- 优化目标是「忠实 + 实用」，不追求讲义覆盖资料全部内容——按学习节奏取舍本身就是课程设计。

### 1.3 做 / 不做

**做：**
1. 大纲阶段注入「资料块索引」（全貌目录），替代顺序截断；
2. 大纲输出新增 `days[].material_refs`（每天应覆盖的资料块锚点清单）；
3. 讲义生成优先按 `material_refs` 精确取块，BM25 降级为补充；
4. 老课程 / 无 refs / llm 模式的兼容兜底。

**不做（明确取舍）：**
- **不动审查链路**：给审查模型注入资料原文会改变审查输入长度，牵动 REVIEW 四时钟
  （`REVIEW_JSON_MAX_TOKENS` / `REVIEW_REQUEST_TIMEOUT` / 调用次数 / `REVIEW_TIMEOUT_MS`），
  且 CHG-026 已实测标定，二期单独评估。
- **不动 `JSON_MAX_TOKENS` 与三个时钟**：输出增量约 2-3K token，16384 余量充足（见 8.1）。
- **不做资料摘要 / 知识卡改写**：上传即烧数十次 LLM 调用，与「传完即可建课」冲突。
- **不动 quiz / 讲义结构**：属另一条优化线（结构模板、时长注入等）。

## 二、核心机制

```
上传资料 ──chunk_material──> custom_course_chunk（已有：title + anchor "material:{id}:{seq}"）
                                   │
大纲生成 ──注入「块索引+开头节选」──> LLM 输出 days[].material_refs
                                   │
讲义生成 ──按 refs 精确取块(主体)──> prompt 注入
          ──BM25 检索(补充)──────┘
```

关键洞察：chunk 表的资料块已有标题与精确锚点，**地图的构建零 LLM 成本**；
「每天用哪些块」由大纲这一次 LLM 调用顺带产出，讲义按图索骥。

## 三、组件设计

### 3.1 资料块索引（`custom_course_service`）

`_material_blocks` 改造为 `_material_index`（新私有方法），产出两段文本：

1. **块索引**：每块一行，格式 `[material:{material_id}:{seq}] {title} | {preview}`；
   `preview` 取块内容去空白后前 80 字符。索引预算 `MATERIAL_INDEX_BUDGET = 12_000` 字符。
   超预算时的压缩策略（按序应用）：
   - 无标题块（title 形如 `{name} · 第 N 段`）预览从 80 压到 40 字符；
   - 仍超则从**末尾**块开始丢弃整行，直到入预算；被丢弃的块号不进入合法集合。
2. **开头节选**：第一份资料的前 2000 字符原文（`MATERIAL_HEAD_EXCERPT = 2_000`），
   供大纲贴合资料的措辞与详略风格。

`OUTLINE_MATERIAL_BUDGET`（8000）退役，由上述两常量取代。

### 3.2 大纲 Prompt（`custom_course_outline_prompt`）

- `{{material_excerpts}}` 渲染值改为「块索引 + 开头节选」；llm 模式仍为 `（无资料）`。
- 输出字段新增：`days[]` 每项含 `"material_refs": ["material:1:3", "material:1:4", "material:2:1"]`。
- 硬性约束新增两条：
  - materials 模式下，每天尽量给出 `material_refs`，**只能引用索引中出现的块号**，
    禁止编造；资料未覆盖的天允许空数组（配合既有「assumptions 标注」约束）。
  - `material_refs` 只表达「本天讲解应依据的资料块」，不要求覆盖全部资料——
    与课程描述无关的资料允许不被任何天引用。

### 3.3 校验（`custom_course_validate.normalize_outline`）

签名扩展：`normalize_outline(raw, target_days, valid_refs=None)`。

- `valid_refs` 为合法块号集合（`{"material:1:3", ...}`）；`None` 时不过滤（兼容既有单测）。
- 每条 ref 做格式与合法性双重过滤，**非法值静默丢弃**（宽松策略，与现有
  normalize 对其它字段的收敛风格一致；几条坏 refs 不应让整份大纲生成失败）。
- 归一化结果中 `days[].material_refs` 恒为 `list[str]`（缺省 `[]`）。

### 3.4 讲义按图索骥（`custom_course_service._render_lesson_prompt`）

注入顺序与预算分配（总预算沿用 `LESSON_MATERIAL_BUDGET = 6_000`，**不扩**）：

1. **映射块（主体）**：当天 `material_refs` 按锚点精确取 chunk
   （repository 新增 `get_chunks_by_anchors(user_id, course_id, anchors)`，
   保持属主条件），占预算全部；每块注入前带 `[anchor] 标题` 再拼原文，
   让讲义模型知道出处。
2. **BM25 补充**：映射块未入预算 / 当天 refs 为空时，用现有检索补足
   （`top_k=5`，排除已取块），query 不变。

prompt 中两段分别标注来源：「【本天指定参考资料】」（refs 命中）与
「【补充检索资料】」（BM25 命中），让模型知道优先级。
`revise_lesson` 复用 `_render_lesson_prompt`，自动获得同一行为。

### 3.5 大纲修订链路（`revise_outline`）

`_generate_outline` 的 system prompt 构建改为统一走「块索引」；修订走
`render_revision_instruction` 的 user_prompt，输出同样过 `normalize_outline`
的 refs 过滤。链路无分支变化。

## 四、数据与兼容

| 场景 | 行为 |
|---|---|
| 老课程（outline 无 `material_refs`） | `item.get("material_refs") or []` → 空 → BM25 兜底，与现状完全一致；**无需数据迁移** |
| `llm` 模式（无资料） | 不注入索引；refs 恒空；现状不变 |
| materials 模式但 refs 为空 / 全被过滤 | BM25 兜底（现状逻辑） |
| chunk 表结构 | **零改动**（复用既有 title / anchor / content） |

## 五、验证要求（落地时必须有实测输出）

1. 纯函数单测（无 DB、无 LLM）：
   - 索引构建：常规 / 超预算压缩 / 无标题块 / 空资料；
   - `normalize_outline` refs 过滤：合法保留、非法丢弃、`valid_refs=None` 兼容旧签名。
2. 服务层测试（DB 副本，仿 `tests/test_user_isolation.py` 风格）：
   - 有 refs 时讲义 prompt 含映射块且排除重复；
   - 无 refs 老课程走 BM25，输出与现状一致。
3. 手工端到端：上传一份 ≥3 万字符资料建课，确认大纲 `material_refs` 非空且
   引用的块号真实存在；讲义内容可在映射块中找到出处。
4. 回归：`tests/test_user_isolation.py`、`tests/test_async_generation.py` 全绿
   （生成链路签名未变，预期零影响）。

## 六、风险与明确取舍

1. **大纲输出 token 增加**（refs 字段，14 天 × 平均 5 refs ≈ 2-3K token）：
   `JSON_MAX_TOKENS=16384` 余量充足，不调整；若未来实测逼近上限，
   按 AGENTS.md 第 16 条同步复核三时钟后再动。
2. **输入 token 增加**（索引 1.2 万 + 节选 0.2 万字符 ≈ 8K token）：
   prefill 耗时秒级增量，远低于 read 120s 超时，不改变时钟结论。
3. **索引质量依赖切块标题**：有 `##` 标题的资料效果好；完全无结构的裸文本
   只有「第 N 段 + 预览」，地图效果打折。已知限制，接受（此类资料现状下更糟）。
4. **refs 表达的是大纲模型的判断**，可能漏掉讲义阶段才需要的块——BM25 补充
   即为对冲，且补充块与映射块在 prompt 中都可见。
5. **宽松过滤的代价**：非法 refs 静默丢弃意味着模型编造块号时用户无感知。
   取舍：大纲失败重试的成本（时间 + token）高于静默降级，且 BM25 兜底保证
   讲义仍有资料依据。

## 七、涉及文件清单

| 文件 | 改动 |
|---|---|
| `backend/app/services/custom_course_material_map.py` | **新增**：纯函数 `build_material_index`（索引行 / 预览压缩 / 从末尾丢块 / 开头节选） |
| `backend/app/services/custom_course_service.py` | 删 `_material_blocks`；`_material_index` 新增；`_generate_outline` 收 `material_excerpts` + `valid_refs`；`_render_lesson_prompt` 改为 refs 精确取块 + BM25 补充并加两段标签 |
| `backend/app/prompts/custom_course_outline_prompt.py` | days schema 加 `material_refs`；资料模式规则补 refs 约束 |
| `backend/app/prompts/custom_course_lesson_prompt.py` | 硬性约束 5 补「指定资料为主要依据、补充资料仅作补充」 |
| `backend/app/services/custom_course_validate.py` | `normalize_outline` 扩展 `valid_refs` 参数 + `days[].material_refs` 归一 |
| `backend/app/repositories/custom_course_repository.py` | 新增 `get_chunks_by_anchors`（带属主条件） |
| `backend/app/services/custom_course_constants.py` | 新常量：`MATERIAL_INDEX_BUDGET` / `MATERIAL_HEAD_EXCERPT` / `MATERIAL_PREVIEW_CHARS` / `MATERIAL_PREVIEW_COMPACT_CHARS`；`OUTLINE_MATERIAL_BUDGET` 退役 |
| `backend/tests/test_custom_course_material_map.py` | **新增**：索引构建纯函数单测 |
| `backend/tests/test_custom_course_validate.py` | 扩展 `material_refs` 归一用例 |
| `backend/tests/test_custom_course_personalization.py` | 扩展段 8：materials 注入、两段标签、无 refs 走 BM25 兜底 |

## 八、规格自审（写作时已处理）

1. **占位符**：无 TBD / TODO；常量均已定值。
2. **一致性**：3.4 讲义预算 6000 未扩，与 1.3「不动时钟」自洽；3.3 的宽松过滤
   与第六节风险 5 的取舍对应。
3. **范围**：单一实施计划可承载（约 5 个文件 + 测试），无需分解。
4. **歧义**：已消除两处——「refs 只表达依据，不要求全覆盖」（3.2）；
   「超预算从末尾丢块」（3.1，保证开头资料优先可见，与现状截断方向一致）。
