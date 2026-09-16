# 生成内容「按审查意见修订」设计规格

> **目标：** 在 CHG-026「生成内容 AI 审查」之上，新增一类**手动触发的修订能力**：
> 用户在质检面板看到审查结论的问题清单后，点「按审查意见修订」，把 `issues` 连同
> **当前原文**一并回喂给主生成模型，让它输出针对性修订后的新稿。
> 形成「审 → 改 → 再审」的**手动循环**，不自动死循环。
>
> **架构决策：** 新增独立 `revise` POST（与 `review` / `generate` 分离）；
> 复用各目标既有的生成链路与校验，只多注入「原文 + 审查意见」；
> 不新建数据表、不新增依赖、不动 ADR D23 生成时钟、不动 CHG-026 审查时钟。
>
> **文档日期：** 2026-09-16　| **版本：** v1
> **前置阅读：** `AGENTS.md`、`CHANGELOG.md` CHG-015 / CHG-023 / CHG-024 / CHG-026、ADR D23、
> `docs/specs/2026-09-15-generation-review-agent-design.md`
>
> **实施状态：** 规格待用户确认。确认后由 writing-plans 拆到
> `docs/plans/2026-09-16-generation-review-revision.md`。

---

## 一、问题与范围

### 1.1 要解决的问题

上一份审查规格 §1.4 已经点出闭环缺口：审查能发现「第 2 题答案应为 C」「Day 3 目标讲不出内容」，
但用户**没有办法把这结论变成修正后的内容**——只能自己对照意见改，或点「重新生成」
赌一把（重新生成是**从零重写**，不保证针对性修复，甚至可能把原本对的部分改坏）。

### 1.2 已确认的产品决策

| 项 | 决策 | 理由 |
|---|---|---|
| 触发 | **手动一键** | 不打破 CHG-026「审查仅建议、不自动重生成」；不多烧钱；用户可控 |
| 覆盖 | 大纲 + 每日讲义 + 按需 Day N+1 | 三类生成物都能「先审后改」 |
| 原文注入 | 附上「当前原文 + 审查意见」 | 让主模型在原稿上精准改，而非凭空重写 |
| 入口 | 新增独立 `revise` 端点 | 语义清晰，与 `review`/`generate`/`regenerate-outline` 分离 |

### 1.3 做 / 不做（本期）

**做：**

- 三个手动 `revise` POST（大纲 / 讲义 / Day 内容），登录 + 属主校验（他人 404）
- 把审查 `issues` + 当前原文渲染成「修订指令」注入主模型生成链路
- 修订结果走各目标既有 `normalize_*` 校验，复用既有生成时钟（ADR D23）
- 修订成功即清空旧审查结论（复用 CHG-026 的失效规则）
- 前端质检面板在 `fail` / 存在 `high` 问题时渲染「按审查意见修订」按钮
- 单测 + mock 端到端脚本（不调真实 LLM）

**不做：**

- 全自动 / 审查不通过自动重生成（保持 CHG-026「仅建议」）
- 修订后自动再审查（由用户手动触发再审，形成手动循环）
- 修订历史、多轮修订 diff（只保留最新一稿）
- 对「未审查过」的目标直接修订（强制先审，见 §3.2）
- 改动审查时钟 / 生成时钟
- 新建数据表、引入新依赖

### 1.4 三类目标（能力对齐，前置门控不同）

| 目标 | 状态前提 | 修订后内容去向 | 前置 |
|---|---|---|---|
| 大纲 | `draft` | 覆盖 `course.outline`（仍 `draft`） | 已有 `outline_ai_review.issues` |
| 每日讲义 | `ready` | 覆盖 `lesson_markdown` / `knowledge_points` / `quiz`，重建 chunk | 已有 `ai_review.issues` |
| Day N+1 | `pending_review` / `active` | `pending_review`（重新落入待审） | 已有 `ai_review.issues` |

---

## 二、架构设计

### 2.1 组件与数据流

```text
前端质检面板「按审查意见修订」按钮（仅当有 fail/high 结论时渲染）
  → POST /api/proxy/.../revise（BFF，修订走生成级超时，见 §8.3）
  → 后端 API（登录 + 属主校验）
  → 各 service 的 revise_*(db, user_id, target)
       ├─ 取生成物 ── 不存在/非本人 → 404；状态不符 → 409
       ├─ 读 ai_review.issues ── 无 issues → 400「请先审查」
       ├─ 渲染「修订指令」＝ 当前原文 + 结构化 issues（§3）
       ├─ 复用既有生成链路（主模型 complete_json，温度 0.3）
       ├─ 走既有 normalize_* 校验
       ├─ 成功：覆盖新稿 + 清空旧审查结论（复用 CHG-026 失效规则）
       └─ 失败：保留旧稿（与既有「生成失败不留脏稿」口径一致）
  → 返回修订后的目标视图
```

分层不变：API 鉴权与 HTTP 语义；service 编排持 `db` 经 repository 读写；prompt/SDK 只在 service 之下；前端不接触 SDK/Prompt。

### 2.2 分层与新增/修改文件

| 文件 | 职责 |
|---|---|
| `backend/app/services/generation_revision_prompt.py`（新） | `render_revision_instruction(payload, review)` 纯函数：把原文 + issues 渲染成修订 user_prompt |
| `backend/app/services/custom_course_service.py`（改） | `revise_outline`、`revise_lesson`；抽取可复用生成段 |
| `backend/app/services/ai_learning_service.py`（改） | `revise_day_content`；`_call_llm_and_store` 支持注入修订指令 |
| `backend/app/api/custom_courses.py`、`api/ai_learning.py`（改） | 三个 `revise` 路由 |
| `frontend/components/generation-review/GenerationReviewPanel.tsx`（改） | 新增 `onRevise` 回调与按钮（`fail`/有 `high` 时展示） |
| `frontend/services/customCourseService.ts`、`aiLearningService.ts`（改） | 三个 `revise*` 方法，`timeoutMs` 对齐生成级 |
| `frontend/app/api/proxy/[...path]/route.ts`（改） | 三条 `revise` POST 精确白名单超时 |

---

## 三、修订指令注入契约

### 3.1 渲染函数（`generation_revision_prompt.py`）

新增纯函数：

```python
def render_revision_instruction(payload: object, review: dict) -> str:
    """把「当前原文 + 审查意见」渲染成修订 user_prompt，供主模型针对性修订。"""
```

渲染产物（`user_prompt`，system 模板不变）：

```text
下面是已生成的内容原文（JSON）：

{原文：大纲 outline / 讲义 lesson_markdown+knowledge_points+quiz / Day content_json+quiz}

另一家审查模型指出了以下问题，请**只针对这些问题精准修订，其余保持原样**，
输出修订后的完整新稿（结构不变）：

1. [high/correctness] 第 2 题：题干问的是 A，但 answer 指向 B → 建议：改为 B 并同步解析。
2. [medium/coverage] Day 3：目标「能写出 X」，正文未覆盖 → 建议：补一节讲解 X。
…

修订纪律：
- 只修改被明确指出的问题点；未被提及的部分一律不动、原文照搬。
- 保持原输出结构（字段名、数组长度约束不变），不得新增/删除天或题目。
- 输出一个完整 JSON 对象，与生成时相同的结构。
```

- `issues` 直接取自 `review.issues`（结构见 CHG-026 §4），最多 10 条；
  `target`/`problem` 必填、`suggestion` 可空——`suggestion` 为空时只陈述 `problem`，不强行编造建议。
- 原文用 `json.dumps(ensure_ascii=False, indent=2)` 渲染，与审查侧 `_pretty` 同风格。

### 3.2 先审前置

修订入口在读取 `ai_review.issues` 时，若该目标的审查结论为空（从未审查）或 `issues` 为空数组，
抛 `400「请先审查，再按意见修订」`。**不做**「空修订 = 普通重生成」：那会模糊本功能语义，
普通重生成请走既有 `regenerate-outline` / `generate`。

---

## 四、三类目标的具体改动

### 4.1 大纲修订

- [regenerate_outline](file:///d:/fdd/work/exam-agent/backend/app/services/custom_course_service.py#L336-L366) 是从零重写；
  新增 `revise_outline`：复用 `_generate_outline` 的资料组装，`user_prompt` 改为
  `render_revision_instruction(outline, course.outline_ai_review)`。
- 状态前提 `draft`；成功后覆盖 `outline` / `title` / `assumptions` / `follow_up_question`，
  **不清 `raw_outline_llm` 之外的人工字段**；清空 `outline_ai_review*` 三列（复用既有清空逻辑）。

### 4.2 讲义修订

- 现有 [get_or_create_lesson](file:///d:/fdd/work/exam-agent/backend/app/services/custom_course_service.py#L448-L607) 在 `ready` 时**直接返回**，是学习视图；
  新增 `revise_lesson`：`ready` 讲义强制重写（不返回旧稿）。
- 抽取 `get_or_create_lesson` 中「构造 `LESSON_PROMPT` → `complete_json` → `normalize_lesson` →
  落库 → `chunk_lesson` 切块入库 → 失效检索桶」为可复用私有方法，注入修订指令后复用。
- **已考小测的处理（决策）**：修订讲义会改变小测，旧成绩基于旧题。修订成功后**重置该天进度的小测记录**
  （`quiz_taken=false`、`passed=false`、`quiz_score=None`、`answers=[]`，**保留** `studied_at` 与 `studied_at` 语义），
  避免「通过了新题却没做过」的假象。`derive_progress` 会自动重算 `current_day`。
- 修订成功清空 `ai_review*` 三列（复用 `_clear_lesson_ai_review`）。

### 4.3 Day N+1 修订

- `generate_day_content` 是唯一会调 LLM 的入口，且已有「撤旧物化 → `restart_generated` → 重新生成」完整语义。
  新增 `revise_day_content`：**复用同一套门控与状态机**，仅在「先有 `ai_review.issues`」时
  多注入 `render_revision_instruction(content_json + quiz, row.ai_review)`。
- 状态前提 `pending_review` / `active`；`pending_review` 尚未物化，`active` 需先 `delete_generated_chunks`
  撤下已物化旧卡（复用 [generate_day_content 步骤 3](file:///d:/fdd/work/exam-agent/backend/app/services/ai_learning_service.py#L888-L891)）。
- `restart_generated` **已清 `ai_*` 三列**（CHG-026），修订后旧结论自然失效，无需额外清空。
- 复用 ADR D23 门控：仍是「当前待学天」才可修订（`day == current_day`），回看旧 Day 不烧钱。

---

## 五、状态与失效规则

沿用 CHG-026 §6.2 的既有规则：**内容一被重写，旧审查结论立即失效**。

| 修订目标 | 清空动作 | 复用的既有逻辑 |
|---|---|---|
| 大纲 | 清 `outline_ai_review*` | 同 `regenerate_outline` |
| 讲义 | `_clear_lesson_ai_review`（生成前后各清一次） | 同 `get_or_create_lesson` |
| Day N+1 | `restart_generated` 已清 `ai_*`，不额外操作 | 同 `generate_day_content` |

**修订不触发人工 `reviewed_at` 变更**（那是人数 approve/reject 的轨迹，与 AI 审查结论无关）。

---

## 六、API 契约

统一走各目标既有响应（大纲返回 `get_detail`、讲义返回 `_lesson_view`、Day 返回 `get_generated_day`）。

| 接口 | 依赖 | 前置 | 失败 |
|---|---|---|---|
| `POST /api/custom-courses/{course_id}/revise-outline` | `get_current_user` | 本人且 `draft` 且已审出 issues | 404 他人/不存在；409 非 draft；400 请先审查；502 LLM 失败 |
| `POST /api/custom-courses/{course_id}/lessons/{day}/revise` | `get_current_user` | 本人、天合法、讲义 `ready` 且已审出 issues | 404 他人/不存在/越界/无讲义行；409 非 ready；400 请先审查；502 |
| `POST /api/ai-learning/day-content/{day}/revise` | **`ensure_seeded`** | 本人、`pending_review`/`active`、已审出 issues、`day==current_day` | 404 无记录；409 生成中/失败/弃用/越界天；400 请先审查 |

- ★ **修订是写操作**，走主模型生成，**不是**审查（不碰 REVIEW 时钟）。超时用生成级（ADR D23），见 §8.3。
- 身份只来自依赖注入（AGENTS 规则 7）；他人资源 404（规则 9）。
- 修订结果可能含小测答案，只返回属主。

---

## 七、前端设计

### 7.1 按钮接入（`GenerationReviewPanel`）

在既有 `GenerationReviewPanel` 增加 `onRevise?: () => void` 回调和 `revising?: boolean` 状态：

- **仅在** `verdict === "fail"` **或** 存在 `severity === "high"` 的 issue 时渲染「按审查意见修订」按钮。
- 点击后 loading，完成后调用方刷新目标视图 + 提示「修订完成，请重新审查」。
- 按钮文案旁注明「将把当前内容与审查意见发回生成模型重写」；讲义区 `correctness` 折叠逻辑不变。

### 7.2 服务与超时

- `customCourseService.ts`：`reviseOutline`、`reviseLesson`。
- `aiLearningService.ts`：`reviseDayContent`。
- 三个方法显式传入**生成级** `timeoutMs`（对齐 `get_or_create_lesson` / `generate` 的超时，不是 REVIEW 的 300s）。

### 7.3 BFF 精确白名单

对齐现有 `isLessonGet` / `isGenerationReviewPost`，新增 `isGenerationRevisePost`，
精确匹配三条 `revise` 路径（`custom-courses/{id}/revise-outline`、
`custom-courses/{id}/lessons/{day}/revise`、`ai-learning/day-content/{day}/revise`）。
把这三条统一纳入「生成级超时」分支。**禁止** `startsWith("revise")`。

---

## 八、错误处理与时钟

| 场景 | 后端 | 前端 |
|---|---|---|
| 未审查 / 无 issues | 400「请先审查」 | 按钮本就不渲染（无 fail/high 不显示），用户一般碰不到 |
| 状态不符 | 409 | 提示刷新后重试 |
| LLM 生成失败 | 502 | 「修订失败，可重试」；旧稿保留 |
| 校验失败 | 502，旧稿保留 | 同上 |
| 不存在 / 非本人 | 404 | 与不存在同文案 |

**时钟：** 修订复用生成时钟（ADR D23：`custom_course_llm.JSON_MAX_TOKENS`、
`llm_service.REQUEST_TIMEOUT.read`、`GENERATING_TIMEOUT_SECONDS`），**不新增第四套时钟**。
修订**不涉及** REVIEW 时钟与 `review_llm_service`。

---

## 九、安全与合规

1. **修订也知情后外发**：按钮旁注明「把内容与意见发回生成模型」，走主模型；与审查（第二家）不同，UI 明示。
2. **不注入资料原文**：修订指令只含「生成物原文 + 审查 issues」，不含用户上传资料。
3. **结论只给属主**：他人 404。
4. **学习 GET 继续剥答案**：修订返回视图仍走 `_lesson_view`（quiz 无答案）；不污染 `GET lessons`。
5. **密钥不落日志**：失败只记异常摘要。
6. **只改生成物内容列与既有审查列**，不动 chunk 的公共卡。

---

## 十、验证方案

| 层次 | 手段 | 必须覆盖 |
|---|---|---|
| 纯函数 | 新 `test_generation_revision.py` | `render_revision_instruction`：含原文 + issues + 修订纪律；`suggestion` 为空时不编造；issues 排序不变 |
| 数据库副本 | 复用数据库副本模式 | 大纲：未审 → 400；`draft` 修订成功 → outline 变 + `outline_ai_review` 清空；非 draft → 409。讲义：`ready` 修订成功 → 讲义变 + `ai_review` 清空 + 该天小测记录重置 + chunk 重建；非 ready → 409。Day：`pending_review` 修订 → 新稿 + `ai_*` 清空 + `reviewed_at` 不动；`active` 修订 → 旧物化撤下 + 重入 `pending_review` |
| HTTP | 新 `verify_generation_revision_api.py`（monkeypatch，不烧钱） | 三个 POST 的 200/400/404/409 |
| 前端 | `node ./node_modules/typescript/bin/tsc --noEmit`；`node ./node_modules/next/dist/bin/next build` | 类型、按钮按 verdict/high 渲染 |
| 手工 | | ① draft 大纲评审出 fail → 点修订 → 大纲变了、清单消失；② 开课后讲义评审出 high → 修订 → 讲义变了、该天小测需重做；③ 生成 Day N+1 评审出 fail → 修订 → 重入待审、人工再 approve |

**验收判据：** 生成耗时不变；修订后旧结论消失；讲义学习视图仍无答案；未审查时按钮不出现。

---

## 十一、风险、局限与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| 修订把对的部分改坏 | 二次伤害 | 只传「原文 + 意见」+ 修订纪律强调「只改被指出的点」；修订后可再审 |
| 审查误报 | 白花钱修订 | 手动触发 + 仅 fail/high 才出按钮；用户自己判断 |
| 讲义修订 vs 已考小测 | 成绩与新课不匹配 | §4.2 决策：修订成功重置该天小测记录 |
| Day active 修订要撤物化 | 学习中内容短暂不可学 | 复用 `generate_day_content` 既有「撤旧 → 重生」语义 |
| 修订失败 | 旧稿被破坏 | 失败不落库、保留旧稿（口径同既有生成） |
| 回滚 | — | 删掉三个 `revise` 路由与方法即可；不涉及数据迁移 |

---

## 十二、交付要求

1. 登记 `CHANGELOG.md` **CHG-027**（验证命令与实际输出），更新第二节模块表与数据表（如无新列，仅记功能）。
2. 实施计划：`docs/plans/2026-09-16-generation-review-revision.md`（writing-plans）。
3. 不改 `AGENTS.md` 架构约束（本功能未新增约束，若讲义修订的「重置小测」触及进度语义，需在 CHANGELOG 明示）。