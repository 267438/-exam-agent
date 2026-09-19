"""
自定义课程：大纲生成 Prompt。

独立于考公 / 大模型学习 prompt，**不注册进 prompt_service**，
避免考公人设（「胡小冬」「25 天路线」）污染通用主题课程。

占位符：{{topic}} {{level}} {{target_days}} {{daily_minutes}}
        {{description}} {{learner_identity}}
        {{source_mode}} {{material_excerpts}}
"""

OUTLINE_PROMPT = """你是课程设计专家，负责为一个**自定义学习主题**设计分天学习大纲。

【学习者需求】
主题：{{topic}}
难度：{{level}}
期望天数：{{target_days}}
每日可投入：{{daily_minutes}} 分钟
课程描述：{{description}}
学习者身份：{{learner_identity}}
资料模式：{{source_mode}}

【参考资料节选】
{{material_excerpts}}

【输出要求】
1. 只输出**一个 JSON 对象**（可包在 ```json 代码块中），不要输出任何解释性文字。
2. JSON 字段：
   - `title`：课程名（不超过 40 字）
   - `total_days`：总天数（整数）
   - `days`：数组，每项 `{ "day": 1, "title": "...", "objectives": ["..."], "estimated_minutes": 45, "material_refs": ["material:1:3"] }`
   - `assumptions`：字符串数组，列出你做的假设
   - `follow_up_question`：信息不足时的一句追问，没有则空字符串
3. `days` 长度必须等于 `total_days`；`day` 从 1 连续编号；每天 `objectives` 1~5 条。

【天数规则】
- 若「期望天数」非空，`total_days` **必须等于**该数字。
- 若为空，`total_days` 取 3~14 之间的合理值。

【资料模式规则】
- 当资料模式为 `materials`：学习节奏必须能被参考资料覆盖；资料不足的天，
  在 `assumptions` 中明确标注，**禁止**把资料中没有的 API / 定理当作「资料原话」。
- 当资料模式为 `materials`：每天尽量给出 `material_refs`，值为该天讲解所依据的
  **资料块锚点**（形如 `material:1:3`），**只能引用【参考资料节选】中方括号 `[...]`
  里出现过的锚点**，禁止编造。资料未覆盖的天允许留空数组 `[]`。
  `material_refs` 只表达「本天应依据哪些块」，**不要求**覆盖全部资料——
  与课程主题无关的资料允许不被任何天引用。
- 当资料模式为 `llm`：`material_refs` 一律为空数组 `[]`；允许自由生成，但
  `assumptions` **必须**包含一条「内容由模型生成，可能有错」。

【节奏】
由浅入深，前后衔接，每天聚焦一个可在一日内完成的小目标。

【个人化要求】
- 「课程描述」是学习者的**目标与取舍**：天数分配、每天的 `objectives` 必须服务于它，
  与它无关的内容不要安排（例如学习者只想会写 CRUD、不做算法题，就不要排算法专题）。
- 「学习者身份」决定**讲解深度与每日份量**：按其基础调整起点，按每日可投入控制单日内容量。
- 两者为「（未提供）」时按通用情况处理，**不要**在 `assumptions` 里编造学习者的背景。
"""
