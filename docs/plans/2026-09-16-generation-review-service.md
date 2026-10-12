# 生成内容 AI 审查服务 实施计划

> **目标：** 为三类 LLM 生成物（自定义课程大纲 / 自定义课程每日讲义 / 大模型学习 Day N+1）
> 增加一道由**第二家模型**执行的语义质量审查。用户在生成完成后按需点击「AI 审查」，
> 结论以**建议清单**展示，供人决定是否采纳；**不门控、不自动重生成**。
>
> **架构：** 独立审查服务（`services/`，不是 `agents/`）+ 生成物表加审查列 + 按需 POST。
> **不改**生成状态机，**不改** ADR D23 的三个生成时钟，**不新建**审查表，**不引入**新依赖。
>
> **规格：** `docs/specs/2026-09-15-generation-review-agent-design.md`（v2）
> **前置阅读：** `AGENTS.md`、`CHANGELOG.md` 第 1.5 / 2 / 四节、CHG-010、CHG-023、CHG-024、ADR D23
> **文档日期：** 2026-09-16　|　**实施状态：** 已完成（见 CHG-026）

---

## 一、关键决策与取舍

| # | 决策 | 理由 |
|---|---|---|
| 1 | 审查模型**独立厂商 + 独立密钥**（`REVIEW_LLM_*`），缺失时接口 503、前端不渲染按钮 | 异源才有交叉验证意义；配置缺失时**绝不回落**主模型，否则会变成「以为独立审查、实际主模型自评」 |
| 2 | 实现落在 `services/` 而非 `agents/` | 本仓库 Agent 不接触数据库（AGENTS 规则 10）；同时避开 `ReviewAgent`（错题复盘）、`pending_review`（人工审核）、`GeneratedDay.review`（复习衔接块）三个已占用的名字 |
| 3 | 结论就近写生成物表，不新建审查表 | 随记录受属主约束，只需「最新一次结论」 |
| 4 | 审查落库前校验**内容指纹**，不一致 → 409 且不写库 | 审查是「先调 LLM、后落库」的长事务；「上一版内容的结论配新内容」比没有审查更误导。前端按钮 loading 只能防连点，防不住「审查进行中点了重新生成」 |
| 5 | 内容一被重写即清空审查列（大纲重生成 / 讲义进入 generating / Day restart·写新稿·标记失败） | 同上；`approve` 不清（内容没变） |
| 6 | 讲义**不**并入 `GET lessons`，另开 `GET .../lessons/{day}/ai-review` | `GET lessons` 的契约是学习视图、quiz 无答案（已有单测锁定），而审查意见可能直接点出答案 |
| 7 | `ai_review` 与 `GeneratedDay.review` 严格分名 | 后者永远是「复习衔接块数组」；两者混用会让复习衔接块被审查结论覆盖 |
| 8 | 审查时钟**独立四件套**（16384 token / read 120s / 最多 2 次 / 300s） | 不复用生成那套——审查的调用次数与重试策略不同。**该四件套已按 GLM-5.3-Flash 网线实测重定**（原 8192/60s/150s 的估算值被推翻：单次 p100 = 60.5s 踩线 + SDK `max_retries=2` 静默重发导致双倍计费），详见 CHG-026「实测标定后的时钟修正」 |
| 9 | 只有 `json_mode=True` 首次失败且**明确不支持** `response_format`（或空内容）才降级文本重试一次 | 401/403/429/5xx/超时降级只会加倍等待或重复撞限流 |
| 10 | 审查**不参与**生成状态机：不把行打成 `generating`，不读不写接管逻辑 | 审查是可选增强，不能影响既有的生成/审核时序 |

## 二、文件清单

### 新建

| 路径 | 职责 |
|---|---|
| `backend/app/services/generation_review_validation.py` | `normalize_review` / `content_fingerprint` 纯函数 |
| `backend/app/services/generation_review_service.py` | 审查编排 + 审查时钟常量 + `review_config_projection` |
| `backend/app/prompts/generation_review_prompt.py` | 三份 prompt，共用输出格式（正文含 `json` 字样与示例） |
| `backend/app/schemas/generation_review_schema.py` | POST 响应 + 讲义 ai-review GET 响应 |
| `frontend/types/generationReview.ts` | 共用类型与展示常量 |
| `frontend/components/generation-review/GenerationReviewPanel.tsx` | 共用面板（目录名区别于错题 `components/review`） |
| `backend/tests/test_generation_review.py` | 纯函数 + 客户端契约 + 数据库副本回归 |
| `backend/tests/verify_generation_review_api.py` | HTTP 端到端（不调真实审查模型） |

### 修改

| 路径 | 改动 |
|---|---|
| `backend/app/core/config.py` | `REVIEW_LLM_*` 三项（**不**加入 `validate_config` 必填） |
| `backend/app/services/llm_service.py` | `__init__` 支持可选覆盖 `api_key` / `base_url` / `model_name` / `timeout`，判断用 `is None`（缺省行为零变化） |
| `backend/app/models/custom_course.py` | `custom_course` 加 `outline_ai_review*`；`custom_course_lesson` 加 `ai_review*` |
| `backend/app/models/ai_learning_generated_day.py` | 加 `ai_review` / `ai_reviewed_at` / `ai_review_model` |
| `backend/app/repositories/ai_learning_repository.py` | 新增 `set_generated_review`；`restart_generated` / `save_generated_content` / `set_generated_failed` 清 `ai_*`（**不动** `reviewed_at`） |
| `backend/app/services/custom_course_service.py` | `regenerate_outline` 清大纲结论；`get_or_create_lesson` 进入 generating / 写成 ready 时清讲义结论；`get_detail` / `_lesson_view` 带字段与配置投影 |
| `backend/app/services/ai_learning_service.py` | `_generated_view` 带出 `ai_review*` 与配置投影 |
| `backend/app/api/custom_courses.py` | `review-outline` / `lessons/{day}/review` / `lessons/{day}/ai-review` 三个路由 |
| `backend/app/api/ai_learning.py` | `day-content/{day}/review` 路由（`ensure_seeded`） |
| `backend/app/schemas/ai_learning_schema.py` | **必须**扩展 `GeneratedDayResponse`，否则 Pydantic 静默丢掉 `ai_review*` |
| `backend/.env.example` | `REVIEW_LLM_*` 说明 |
| `frontend/types/customCourse.ts`、`types/aiLearning.ts` | 详情类型加 `ai_review*`（`GeneratedDay.review` 含义不变） |
| `frontend/services/customCourseService.ts`、`aiLearningService.ts` | 审查方法与 `REVIEW_TIMEOUT_MS` |
| `frontend/app/api/proxy/[...path]/route.ts` | 三条审查 POST 的**精确**白名单 + `AbortSignal.timeout(150_000)` |
| `frontend/components/custom-course/DraftOutline.tsx` | 大纲预览内接入面板 |
| `frontend/components/custom-course/CourseBoard.tsx` | `LessonPanel` 与 `QuizPanel` 之间的独立「内容质检」区块 + 切 Day 重拉 |
| `frontend/components/ai-learning/DayGenerationPanel.tsx` | `GeneratedDayReview` 上方接入面板 |
| `AGENTS.md`、`CHANGELOG.md` | 配置注意 + CHG-026 |

## 三、实施步骤（每步含验证）

1. **配置与客户端**：加 `REVIEW_LLM_*`；`LLMService.__init__` 改可选覆盖。
   → 验证：`test_generation_review.py` 第 3、4 节（独立厂商 base_url/model、空串不回落、审查 read=60s）。
2. **数据模型加 9 列**（3 张表，列名全部带 `ai_`）。
   → 验证：`python -m scripts.sync_schema --dry-run` 只报这 9 列，执行后 `[OK]`。
3. **纯函数**：`normalize_review`（枚举归一、score 钳制、issues 截断与丢弃、一致性修正）、`content_fingerprint`。
   → 验证：单测第 1、2 节。
4. **prompt + schema**：三份 prompt 共用输出格式；响应模型字段一律 `ai_review*`。
   → 验证：`normalize_review` 能吃下 prompt 里承诺的字段形态（单测覆盖）。
5. **审查服务**：取数 → 指纹 → 组装（含小测答案）→ 独立客户端调用 → 归一化 → 重读校验 → 条件落库。
   → 验证：单测第 5～8 节（503 / 404 / 409 / 正常写入 / 指纹冲突不落库）。
6. **清空规则与视图字段**：见第一节决策 5、6。
   → 验证：单测第 6～8 节 + HTTP 脚本第 3 节（`GET lessons` 响应体无 `ai_review`）。
7. **API 路由**：三个 POST + 一个只读 GET。
   → 验证：`verify_generation_review_api.py` 全绿。
8. **前端**：类型 → 服务（带 `timeoutMs`）→ BFF 精确白名单 → 共用面板 → 三处接入。
   → 验证：`node ./node_modules/typescript/bin/tsc --noEmit`、`next build`。
9. **交付**：`sync_schema` 补列、登记 CHG-026、`AGENTS.md` 配置注意。

## 四、验收判据

- 生成耗时与生成状态机**零变化**（未触碰 `GENERATING_TIMEOUT_SECONDS` / `JSON_MAX_TOKENS` / `REQUEST_TIMEOUT`）。
- 刷新后该在的结论还在；重生成后旧结论消失。
- 讲义学习 GET 仍无答案，且响应体不含 `ai_review`。
- 未配置 `REVIEW_LLM_*` 时三处都不渲染按钮，接口 503。

## 五、风险与回滚

| 风险 | 缓解 |
|---|---|
| 厂商不支持 `response_format` | 仅「400 + 明确信息」或「返回空内容」时降级文本重试一次 |
| 思考模型吃掉 `max_tokens` 导致 JSON 截断 | 8192；仍截断则 502 可重试。若长期截断，抬该值**必须**同步复核审查四件套 |
| 审查期间重新生成 | 指纹 409 + 清空规则（双保险） |
| LLM 误报/漏报（尤其答案） | 仅建议；UI 写明「不是标准答案、不执行代码」；讲义 `correctness` 默认折叠 |
| materials 课看不到资料原文 | 已知局限，prompt 明确**不**审「是否忠于资料」 |
| `sync_schema` 老行 NULL | 所有读取点 `or {}` / `or ""` |
| **回滚** | 清空 `REVIEW_LLM_*` → `available=false`、按钮消失、接口 503。**无需回退代码** |
