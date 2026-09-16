# 生成内容 AI 审查服务设计规格

> **目标：** 为「LLM 生成的课程内容」增加一道**由第二家模型执行的语义质量审查**。
> 用户在生成完成后按需点击「AI 审查」，评估大纲是否合理、小测答案是否自洽、讲解是否偏离当日目标。
> 结论以**建议清单**展示，供人决定是否采纳；**不门控、不自动重生成**。
>
> **架构决策：** 独立审查服务 + 生成物表加审查列 + 按需 POST。
> 不改生成状态机，不改 ADR D23 的三个生成时钟，不新建审查表，不引入新依赖。
> 实现落在 `services/`（不是 `agents/`）：本仓库 Agent 不碰数据库；
> 也避免和 `ReviewAgent`（错题复盘）、`pending_review`（人工审核）、
> `GeneratedDay.review`（复习衔接块）撞名。
>
> **文档日期：** 2026-09-15　| **版本：** v2（2026-09-16 按设计审查改写）
> **前置阅读：** `AGENTS.md`、`CHANGELOG.md` 第 1.5 / 2 / 四节、CHG-010、CHG-023、CHG-024、ADR D23
>
> **实施状态：** 规格待用户确认。确认后由 writing-plans 拆到
> `docs/plans/2026-09-16-generation-review-service.md`。

---

## 相对 v1 的变更（审查结论）

| # | v1 问题 | v2 决策 |
|---|---|---|
| 1 | 讲义审查挂在 `GET lessons` / `LessonPanel`，会剧透答案 | `GET lessons` **永不**返回审查结论；质检面板是 `CourseBoard` 的独立区块；`correctness` 默认折叠 |
| 2 | 审查进行中点「重新生成」会把旧结论写到新内容上 | 落库前校验内容指纹；不一致则 409、不写库 |
| 3 | 「复用 `complete_json`」会打到主模型单例 | **禁止**调用 `custom_course_llm.complete_json`；审查只走 `review_llm_service` |
| 4 | 构造函数用 `or` 回落主密钥 | 覆盖参数用 `is None` 判断；空串也不得回落 |
| 5 | 讲义 `fail` 文案「建议重生成」，但没有重生成入口 | 文案按目标类型区分；本期**不做**覆盖已就绪讲义 |
| 6 | `review` 与复习衔接 / 人工 `reviewed_at` 撞名 | 三张表、三套 GET、前端类型统一 `ai_review*` |
| 7 | 只写了 BFF 150s，审查自己的时钟未定义 | 审查四件套独立对齐：read 超时 / max_tokens / BFF / 前端 `timeoutMs` |
| 8 | 点击前要明示模型名，但前端拿不到配置 | GET 详情带 `ai_review_available` + `ai_review_model_name`；未配置不渲染按钮 |
| 9 | BFF 用 `startsWith("review")` | 三条路径精确白名单（对齐现有 `isLessonGet`） |
| 10 | 清空规则漏了 `set_generated_failed` 与「进入 generating」 | 见 §6.2 完整表 |

---

## 一、问题与范围

### 1.1 要解决的问题

现有 LLM 生成物**只有结构性校验，没有语义质量把关**：

| 生成物 | 生成入口 | 现有校验 | 语义盲区 |
|---|---|---|---|
| 自定义课程大纲 | `POST /api/custom-courses` | `normalize_outline`：title / days 数量 / 连续性 / objectives 1~5 | 天数与目标是否匹配、难度是否递进、每日工作量、目标是否可验证 |
| 自定义课程每日讲义 | `GET .../lessons/{day}`（同步生成） | `normalize_lesson`：3 题、A/B/C/D、正文不得含「正确答案」 | **小测答案是否写错**、讲解是否偏离当日 objectives |
| 大模型学习 Day N+1 | `POST /ai-learning/day-content/{day}/generate` | `normalize_generated_day`：3 个知识点、正文 ≥200 字、防串天 | 同上，另加复习衔接是否连得上 |

结构校验只验 `answer ∈ {A,B,C,D}`。答案写错时，「2/3 过关」与「满分推进」都会误判。

⚠️ **交叉验证的能力边界（必须写进 UI）：** 审查模型同样是 LLM，**不执行代码**。
「第 2 题答案应为 C」只是另一家模型的判断，不是标准答案。异源只能降低、不能消灭误报/漏报。
因此结论**仅建议**，绝不门控。

### 1.2 已确认的产品决策

| 项 | 决策 | 理由 |
|---|---|---|
| 审查模型 | **独立厂商 + 独立密钥**（`REVIEW_LLM_BASE_URL` / `REVIEW_LLM_API_KEY` / `REVIEW_LLM_MODEL_NAME`） | 异源才有交叉验证意义 |
| 配置缺失 | 审查接口 **503**；前端不渲染按钮。**禁止**回落主模型 | 避免「以为独立审查、实际主模型自评」 |
| 触发 | 按需手动点击 | 不拖慢生成、不默认烧钱；不进入生成状态机 |
| 效力 | 仅建议 | 误报时硬门控会卡死或逼着重生成烧钱 |
| 覆盖 | 大纲 + 讲义 + Day N+1，共用一套审查服务 | 三类生成物的**后续动作不同**，见 §1.4 |
| 落库 | 就近写生成物表（不新建审查表） | 随记录受属主约束；只需「最新一次结论」 |
| 讲义挂载 | **不**改 `LessonPanel`，**不**污染 `GET lessons` | 该 GET 的契约是学习视图、quiz 无答案（已有单测锁定） |

### 1.3 做 / 不做（本期）

**做：**

- 三个手动审查 POST（大纲 / 讲义 / Day 内容），登录 + 属主校验（他人 404）
- 讲义另开只读 `GET .../lessons/{day}/ai-review`，供质检面板刷新；**不**经过 `GET lessons`
- 独立审查 LLM 客户端；JSON 模式仅在「不支持 `response_format`」时降级为文本
- `normalize_review` 纯函数；落库；对应详情 GET 带出结论（讲义除外，见上）
- 前端共用 `GenerationReviewPanel`；BFF + 前端 fetch **精确**放宽三条审查 POST
- 内容重写时清空审查列；审查落库前校验内容指纹
- GET 详情带 `ai_review_available` / `ai_review_model_name`（读 settings，不读行）
- 单测 + mock 端到端脚本（不调真实审查模型）

**不做：**

- 自动 / 后台 / 定时批量审查
- 审查结果门控「确认生效」或「确认开课」；审查不通过不自动重生成
- **覆盖已就绪的自定义讲义**（本期没有 `regenerate-lesson`；二期再说）
- 审查历史、人工对审查结论的采纳/驳回标记
- 写入 chunk / 检索 / 门控 / 复习调度 / `docs/ai-learning/`
- 审查聊天模块（行测 / 申论 / PlanningAgent）
- 新建数据表；改生成状态机
- 改 `GENERATING_TIMEOUT_SECONDS`、`custom_course_llm.JSON_MAX_TOKENS`、`llm_service.REQUEST_TIMEOUT`（生成那套时钟）
- 注入用户上传的资料原文
- 新 PyPI / npm 依赖

### 1.4 三类目标的产品闭环（能力不对齐，文案也不对齐）

| 目标 | 人从哪里看 | 发现问题之后能做什么 | fail 文案 |
|---|---|---|---|
| 大纲 | `DraftOutline`（确认开课前） | 已有「重新生成」 | 「建议重新生成大纲后再确认开课」 |
| Day N+1 | `DayGenerationPanel` + `GeneratedDayReview`（人工审阅页，答案默认折叠） | 已有「重新生成 / 确认生效 / 弃用」 | 「建议重新生成后再确认生效」 |
| 自定义讲义 | `CourseBoard` 里**独立于** `LessonPanel` 的「内容质检」区块 | 本期**不能**覆盖 `ready` 讲义 | 「仅供参考。本期不能改写已就绪讲义；若答案可疑，请人工核对后再作答」 |

v1 主路径是前两行（有看稿 → 重来 / 确认的闭环）。讲义审查仍然做，但不假装用户能「按建议重生成」。

---

## 二、架构设计

### 2.1 组件与数据流

```text
前端「AI 审查」按钮（仅当 ai_review_available=true）
  → POST /api/proxy/...（BFF，httpOnly Cookie 换 Bearer，审查 POST 超时见 §8.3）
  → 后端 API
       ├─ 自定义课程：get_current_user + 属主校验
       └─ Day 内容：ensure_seeded（与其它 /day-content/* 一致）
  → GenerationReviewService.review_*(db, user_id, target)
       ├─ 取生成物 ── 不存在或非本人 → 404；状态不符 → 409
       ├─ 记下 content_fingerprint（待审内容的 canonical JSON 的 sha256）
       ├─ 组装审查输入（生成上下文 + 待审内容；讲义/Day 含小测答案）
       ├─ 禁止走 llm_service / complete_json
       ├─ review_llm_service.chat_completion(...)（策略见 §3.3）
       ├─ normalize_review(raw) ── 不合法 → 502，不落库
       ├─ 再读库，重算 fingerprint / 状态
       │    └─ 不一致 → 409「内容已更新，未写入本次结论」，不落库
       └─ 写回 ai_review / ai_reviewed_at / ai_review_model
  → 返回 {review, reviewed_at, model}
```

分层不变：API 负责鉴权与 HTTP 语义；service 编排（持 `db`，经 repository 读写）；
prompt 与 SDK 只在 service 之下；前端不接触 SDK / Prompt。

### 2.2 分层与新增文件

| 文件 | 职责 |
|---|---|
| `backend/app/services/generation_review_service.py`（新） | 编排：取数、指纹、组装、调用审查模型、归一化、条件落库。模块顶部放审查时钟常量 |
| `backend/app/services/generation_review_validation.py`（新） | `normalize_review`、`content_fingerprint` 纯函数 |
| `backend/app/prompts/generation_review_prompt.py`（新） | 三份 prompt，共用输出格式；**正文必须出现 `"json"` 字样**（上游 JSON Output 要求） |
| `backend/app/schemas/generation_review_schema.py`（新） | POST 响应 + 讲义 `GET .../ai-review` 响应 |
| `backend/app/services/llm_service.py`（改） | `__init__` 可覆盖 `api_key` / `base_url` / `model_name` / `timeout`；**缺省行为零变化** |
| `backend/app/core/config.py`（改） | `REVIEW_LLM_*` 三项；不加入 `validate_config` 必填 |
| `backend/app/models/custom_course.py`、`models/ai_learning_generated_day.py`（改） | 各加 3 列，列名见 §6.1 |
| `backend/app/api/custom_courses.py`、`api/ai_learning.py`（改） | 审查路由；详情 GET 带结论（讲义学习 GET 除外） |
| `backend/app/schemas/ai_learning_schema.py`（改） | **必须**扩展 `GeneratedDayResponse`，否则 Pydantic 默默丢掉 `ai_review*` |
| `backend/app/services/custom_course_service.py`、`services/ai_learning_service.py`（改） | 清空规则；`_generated_view` / `get_detail` 带出字段 |
| `backend/app/repositories/ai_learning_repository.py`（改） | `restart_generated` / `save_generated_content` / `set_generated_failed` 清 `ai_*`，**不动**人工 `reviewed_at` |
| `frontend/components/generation-review/GenerationReviewPanel.tsx`（新） | 共用面板（目录名区别于错题 `review`） |
| `frontend/types/generationReview.ts`（新） | 共用类型 |
| `frontend/types/customCourse.ts`、`types/aiLearning.ts`（改） | 详情类型加 `ai_review*`；`GeneratedDay.review` **保持**复习衔接数组 |
| `frontend/app/api/proxy/[...path]/route.ts`（改） | 三条审查 POST 精确白名单超时 |
| `frontend/services/customCourseService.ts`、`aiLearningService.ts`（改） | 审查方法带 `timeoutMs` |
| `backend/.env.example`、`AGENTS.md`（改） | `REVIEW_LLM_*` 说明 |

---

## 三、审查模型接入

### 3.1 配置（`backend/app/core/config.py`）

```python
# 审查模型（独立厂商）：三项均需配置，任一缺失则审查接口 503、前端不渲染按钮
review_llm_base_url: str = os.getenv("REVIEW_LLM_BASE_URL", "")
review_llm_api_key: str = os.getenv("REVIEW_LLM_API_KEY", "")
review_llm_model_name: str = os.getenv("REVIEW_LLM_MODEL_NAME", "")
```

- **不加入** `validate_config` 必填项（缺失不得阻断后端启动）。
- 同步 `backend/.env.example` 与 `AGENTS.md`「配置注意」。

### 3.2 LLM 客户端

`LLMService.__init__` 改为可选覆盖，**判断必须用 `is None`，禁止 `or`**
（空字符串是 falsy，`or` 会静默回落主密钥，正好破坏「不回落主模型」）：

```python
def __init__(
    self,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model_name: str | None = None,
    timeout: Timeout | None = None,
) -> None:
    self._client = OpenAI(
        api_key=settings.llm_api_key if api_key is None else api_key,
        base_url=settings.llm_base_url if base_url is None else base_url,
        timeout=REQUEST_TIMEOUT if timeout is None else timeout,
    )
    self._model = settings.llm_model_name if model_name is None else model_name
```

- 现有 `llm_service = LLMService()` **行为零变化**。
- `review_llm_service` **惰性**构造：先 `ensure_review_configured()`（三项任一为空 → `ReviewNotConfiguredError` → API 503），再显式传入三项配置 + `timeout=REVIEW_REQUEST_TIMEOUT`。
- ★ **禁止**调用 `custom_course_llm.complete_json`：它写死模块级 `llm_service` 单例，审查会打到生成模型。
- 单测必须断言审查请求的 `base_url` / `model` 不是主配置。

### 3.3 调用策略（审查专用，不复用 complete_json）

独立厂商不一定支持 `response_format=json_object`。

1. 第一次：`json_mode=True`，`max_tokens=REVIEW_JSON_MAX_TOKENS`，`temperature=0.2`。
2. 仅当同时满足才降级第二次（`json_mode=False` + `parse_llm_json`）：
   - HTTP **400**，且错误信息表明不支持 `response_format` / `json_object`；**或**
   - 第一次返回空内容 / JSON 解析失败（含 DeepSeek JSON 模式偶发空 body）。
3. **立即 502、不再试**：401 / 403 / 402 / 429、5xx、网络错误、read 超时。对这些错误降级只会加倍等待或重复撞限流。
4. 两次都得不到合法 dict → 502，**不写库**（保留上一次成功结论）。

Prompt 必须含 `"json"` 字样并给出输出示例（CHG-024 / OpenAI JSON Output 前提）。

---

## 四、审查输出契约

### 4.1 输出 JSON

```json
{
  "verdict": "pass | warn | fail",
  "score": 82,
  "summary": "一句话总评",
  "issues": [
    {
      "severity": "high | medium | low",
      "category": "correctness | coverage | progression | difficulty | consistency | clarity",
      "target": "Day 3 / 第 2 题",
      "problem": "问题描述",
      "suggestion": "修改建议"
    }
  ]
}
```

| 字段 | 约束 | 说明 |
|---|---|---|
| `verdict` | 枚举；非法 → `warn` | `pass` 可用；`warn` 有小问题仍可用；`fail` 有明显问题（后续动作见 §1.4，**不是**统一的「请重生成」） |
| `score` | 0~100 整数，越界钳制 | 仅展示，不参与判定 |
| `summary` | 缺失或空白 → `"（无总评）"` | 有 issue 时仍要给总评位 |
| `issues[]` | 最多 10 条，超出截断 | 空数组 = 未发现（或条目被丢光） |
| `issues[].severity` | 非法 → `medium` | 前端排序：high → low |
| `issues[].category` | 非法 → `consistency` | 前端标签；`correctness` 在讲义质检区默认折叠 |
| `issues[].target` / `problem` | 非空；缺则**丢弃该条** | 无法定位的条目没有展示价值 |
| `issues[].suggestion` | 可空 | 允许只指出问题 |

### 4.2 归一化（`normalize_review`，纯函数）

- 入参非 dict 或含 `error` 键 → `ValueError`（调用方转 502）。
- 非法/缺失字段按上表归一或丢弃，不因个别字段整份失败。
- **一致性（丢弃条目之后再执行）：**
  - 无有效 issue 且 `verdict == fail` → 改为 `warn`
  - 存在 `severity=high` 且 `verdict == pass` → 改为 `warn`
- 不在归一化层改写 `problem` 文案（脱敏是前端展示职责）。

### 4.3 内容指纹（`content_fingerprint`，纯函数）

对「实际送进审查模型的待审内容」做 UTF-8 JSON（`sort_keys=True`、无多余空白）的 SHA-256 hex。

| 目标 | 指纹覆盖 |
|---|---|
| 大纲 | `outline`（title + days 摘要） |
| 讲义 | `lesson_markdown` + `knowledge_points` + `quiz`（含答案） |
| Day 内容 | `content_json` + `quiz` |

审查开始时计算一次；落库前再读库重算。不一致或状态已不允许审查 → **409**，不写库。
这与「前端按钮 loading」互补：loading 只能防同一按钮连点，防不住「审查进行中点了重新生成」。

---

## 五、审查输入组装

| 目标 | 生成上下文 | 待审内容 | 专项清单 |
|---|---|---|---|
| 大纲 | topic、level、target_days、daily_minutes、description、learner_identity、assumptions | `outline` 摘要（day / title / objectives / estimated_minutes） | 天数与目标、难度递进、工作量 vs `daily_minutes`、objectives 可验证性、注水天/压缩天、assumptions 是否掩盖缺失 |
| 讲义 | 课程 topic/level/description/learner_identity、当日 title/objectives、前后日标题、source_mode | `lesson_markdown` + `knowledge_points` + **quiz（含 answer / explanation）** | 答案与解析是否自洽、是否达成当日 objectives、是否提前讲后续日。**不声称**能验证代码可运行 |
| Day N+1 | topic、stage、difficulty、day、前后日主题 | `content_json` + **quiz（含答案）** | 同上，另加复习衔接是否连上 Day N-1、知识点是否符合 `stage` |

- **不注入用户资料原文**（可能数万字）。对 `source_mode=materials` 的课，审查**看不到**资料是否被讲义忠实覆盖——这是已知局限，专项清单不要写得像能查「是否忠于资料」。
- 小测答案**必须注入**，否则审不了正确性。
- 审查**输入**可以是一整天课程（与生成物同量级）；只有**输出**短。耗时按输入估算，不要用「输出 token 是生成的 1/3」去推时钟。

---

## 六、数据模型变更

### 6.1 新增列（9 列，3 张表）——列名全部带 `ai_`

| 表 | 列 | 类型 |
|---|---|---|
| `custom_course` | `outline_ai_review` | JSON, ORM `nullable=False, default=dict` |
| | `outline_ai_reviewed_at` | DateTime, nullable=True |
| | `outline_ai_review_model` | String(100), ORM `nullable=False, default=""` |
| `custom_course_lesson` | `ai_review` | JSON, 同上 |
| | `ai_reviewed_at` | DateTime, nullable=True |
| | `ai_review_model` | String(100), 同上 |
| `ai_learning_generated_day` | `ai_review` | JSON, 同上 |
| | `ai_reviewed_at` | DateTime, nullable=True |
| | `ai_review_model` | String(100), 同上 |

命名约束：

- `ai_learning_generated_day` **已有** `reviewed_at`（人工 approve/reject 时刻）。`restart_generated` **只清 `ai_*` 三列，禁止动 `reviewed_at`**。
- `GeneratedDayResponse.review` / 前端 `GeneratedDay.review` **永远是复习衔接块数组**。审查结论只走 `ai_review`。组件里写 `review={data.review}` 就是 bug。
- 讲义表不用光秃秃的 `review`：与错题 `/api/review`、间隔复习 `/ai-learning/review/*` 撞名。

⚠️ **必须跑 `python -m scripts.sync_schema`。** `create_all()` 不给旧表补列。
`default=dict` 在 `sync_schema` 里是 callable，补出来的 JSON 列实际可空、老行为 NULL。
所有读取点写 `row.ai_review or {}`、`row.ai_review_model or ""`。

### 6.2 审查结论失效规则

**默认：内容一被重写，旧结论必须失效。** 否则「上一版的审查意见配新内容」比没有审查更误导。

| 触发 | 位置 | 动作 |
|---|---|---|
| 草稿重新生成大纲 | `CustomCourseService.regenerate_outline` | 清 `outline_ai_review` / `outline_ai_reviewed_at` / `outline_ai_review_model` |
| 讲义进入 `generating`（首次占位、failed 重试、超时接管） | `get_or_create_lesson` 把状态打成 `generating` 时，**不要等成功写回** | 清讲义三列 |
| 讲义成功写成 `ready` | 同上，写回处再清一次（防御） | 清讲义三列 |
| Day 重置为 generating | `AiLearningRepository.restart_generated` | 清 `ai_*` 三列；**不动** `reviewed_at` |
| Day 写入新稿 | `save_generated_content` | 清 `ai_*`（新稿尚未被审查） |
| Day 标记失败 | `set_generated_failed` | 清 `ai_*`（失败态不得展示上一版结论） |

`approve` / `confirm` **不清**：内容没变，结论仍针对当前稿。

---

## 七、API 契约

### 7.1 三个审查 POST

统一响应 `GenerationReviewResponse`：

```json
{ "review": { ... }, "reviewed_at": "2026-09-16T10:00:00", "model": "vendor-model-name" }
```

| 接口 | 依赖 | 前置 | 失败 |
|---|---|---|---|
| `POST /api/custom-courses/{course_id}/review-outline` | `get_current_user` | 本人且 `status == draft` | 404 他人/不存在；409 非 draft；409 指纹变化；503；502 |
| `POST /api/custom-courses/{course_id}/lessons/{day}/review` | `get_current_user` | 本人、天合法、讲义行存在且 `ready` | 404 他人/不存在/越界/无讲义行；409 `generating`/`failed`；409 指纹变化；503；502 |
| `POST /api/ai-learning/day-content/{day}/review` | **`ensure_seeded`** | 本人且 `status ∈ {pending_review, active}` | 404 无记录；409 生成中/失败/弃用；409 指纹变化；503；502 |

- 重复点击 = 重新审查并覆盖（仍受指纹保护）。
- ★ **只读生成物，绝不触发生成。** 讲义不存在 → 404，不调用 `get_or_create_lesson`；Day `missing` → 404。理由同 CHG-023。
- 身份只来自依赖注入（AGENTS 规则 7）；他人资源 404（规则 9）。
- 审查结果含小测答案，只返回属主，不进公共/检索路径。

### 7.2 只读接口：刷新后结论还在，且不破坏学习 GET

所有相关 GET 都带配置投影（读 settings，与行无关）：

```json
{ "ai_review_available": true, "ai_review_model_name": "vendor-model-name" }
```

未配置时 `ai_review_available=false`，`ai_review_model_name=""`。前端据此决定是否渲染按钮——**不要等用户点击再 503**。

| 接口 | 新增字段 | 注意 |
|---|---|---|
| `GET /api/custom-courses/{course_id}` | `outline_ai_review` / `outline_ai_reviewed_at` / `outline_ai_review_model` + 配置投影 | 大纲无小测答案，可跟详情走 |
| `GET /api/custom-courses/{id}/lessons/{day}` | **只加配置投影，不加 `ai_review`** | `_lesson_view` 继续剥 quiz 答案；既有单测「讲义 quiz 无 answer」必须继续绿 |
| `GET /api/custom-courses/{id}/lessons/{day}/ai-review` | `{ review, reviewed_at, model }` + 配置投影；无结论时 `review` 为 `{}` | 质检面板刷新专用；404 规则与讲义审查 POST 相同（无行 / 非本人） |
| `GET /api/ai-learning/day-content/{day}` | `ai_review` / `ai_reviewed_at` / `ai_review_model` + 配置投影 | **必须**改 `GeneratedDayResponse` 与 `_generated_view`；字段名不得叫 `review` |

---

## 八、前端设计

### 8.1 共用组件

`frontend/components/generation-review/GenerationReviewPanel.tsx`：

输入：`review`、`reviewedAt`、`model`、`configured`、`configuredModelName`、`onReview()`、`loading`、`error`、`failHint`（按 §1.4）、`collapseCorrectness`（布尔）。

- `configured === false`：**不渲染按钮**，也不展示 `.env` 路径。可选一行淡色说明「未配置审查模型」。
- 未审查：按钮 + 一行知情说明（模型名 + 将把当前生成内容含小测答案发给该厂商）。
- 已审查：verdict 徽标（pass 绿 / warn 琥珀 / fail 红）+ score + summary + 问题清单（high → low）+ 「重新审查」。
- `collapseCorrectness === true` 时，`category=correctness` 默认折叠，标题写「N 条正确性疑问（可能剧透答案，展开前请先自己作答）」——对齐 `GeneratedDayReview` 默认折叠答案。
- 502 / 超时 / 409 指纹冲突：展示可重试。409 文案：「内容已更新，请重新审查」。

接入：

| 位置 | 怎么挂 | `collapseCorrectness` | 数据来源 |
|---|---|---|---|
| `DraftOutline.tsx` | 大纲预览区块内，确认/重生成按钮附近 | false | `GET course` 的 `outline_ai_review*` |
| `CourseBoard.tsx`（**不是** `LessonPanel`） | `LessonPanel` 与 `QuizPanel` **之间**的独立「内容质检」区块 | **true** | `GET .../lessons/{day}/ai-review`；切 Day 时重拉 |
| `DayGenerationPanel.tsx`（`GeneratedDayReview` 上方） | 人工审阅流程里，确认生效之前 | true（审阅页已有答案，但仍默认折叠正确性条目，避免和折叠答案的意图打架） | `GET day-content` 的 `ai_review*` |

⚠️ `/ai-learning` 与 `/courses/[id]` 根容器都是 `flex h-screen overflow-hidden`，
**不得引入页面级滚动容器**（AGENTS 规则 6 / CHG-009）。审查面板按普通区块嵌入 `main`。

### 8.2 类型与服务

- `frontend/types/generationReview.ts`：`GenerationReview` / `ReviewIssue` / `ReviewResponse`。
- `customCourseService.ts`：`reviewOutline`、`reviewLesson`、`getLessonAiReview`；三个长调用都传 `timeoutMs: REVIEW_TIMEOUT_MS`。
- `aiLearningService.ts`：`reviewDayContent`，同样 `timeoutMs`。
- `GeneratedDay` **新增** `ai_review?` 等；**不改** `review: GeneratedBlock[]` 的含义。

### 8.3 BFF 与前端超时（精确白名单）

对齐现有 `isLessonGet` 的写法，**禁止** `startsWith("review")`
（会误伤或漏掉；错题 `POST /review/analyze`、间隔复习 `ai-learning/review/.../complete` 都不是本功能）：

```ts
function isGenerationReviewPost(method: string, segments: string[]): boolean {
  if (method !== "POST") return false;
  // /custom-courses/{id}/review-outline
  if (segments[0] === "custom-courses" && segments[2] === "review-outline") return true;
  // /custom-courses/{id}/lessons/{day}/review
  if (
    segments[0] === "custom-courses" &&
    segments[2] === "lessons" &&
    segments[4] === "review"
  ) {
    return true;
  }
  // /ai-learning/day-content/{day}/review
  if (
    segments[0] === "ai-learning" &&
    segments[1] === "day-content" &&
    segments[3] === "review"
  ) {
    return true;
  }
  return false;
}
```

`AbortSignal.timeout(REVIEW_TIMEOUT_MS)` 仅用于上述 POST。路径前缀白名单不用改。

前端 `requestJson` **不传 `timeoutMs` 就永不超时**。三条审查方法必须显式传入同一常量，
否则 §9「超时后提示重试」不会发生（转圈到浏览器自己停）。

---

## 九、错误处理与审查时钟

| 场景 | 后端 | 前端 |
|---|---|---|
| 未配置 | 503（接口层兜底） | GET 已 `available=false`，不渲染按钮，用户一般碰不到 503 |
| 调用/解析失败 | 502，不落库 | 「审查失败，可重试」 |
| 状态不符（讲义未就绪、Day 生成中） | 409 | 提示刷新后重试 |
| 指纹变化（审查期间内容被重写） | 409，不落库 | 「内容已更新，请重新审查」 |
| 不存在 / 非本人 | 404 | 与不存在同文案 |
| 超时 | — | `REVIEW_TIMEOUT_MS` 后可重试 |

### 9.1 生成时钟（不准动）

审查**不参与**生成状态机，不把行打成 `generating`，不读不写接管逻辑。
`GENERATING_TIMEOUT_SECONDS`、`JSON_MAX_TOKENS`、`REQUEST_TIMEOUT.read` 的既有关系（ADR D23）保持不动。
将来若改成自动/异步审查，必须重新评估那一套，以及前端轮询。

### 9.2 审查时钟（独立四件套，内部必须对齐）

定义在 `generation_review_service.py` 顶部；`LLMService(timeout=REVIEW_REQUEST_TIMEOUT)` 使用。
**不要**复用 `llm_service.REQUEST_TIMEOUT`：审查的调用次数与重试策略和生成不同，两套值不能互相套用。

> ⚠️ **本节的取值已被实测推翻，现行值以代码与 `CHANGELOG.md` CHG-026
> 「实测标定后的时钟修正」为准（16384 / read 120s / `max_retries=0` / 300_000）。**
> 下表保留为**原始估算**，便于回溯「当初为什么这么定」；接入真实厂商
> （GLM-5.3-Flash）后网线层实测发现：① 单次 p100 = 60.5s 已越过 60s；
> ② openai SDK 默认 `max_retries=2` 会把一次审查变成两次真实调用（双倍计费 + 108s）。
> **改动前请先读那节，不要按本表改回去。**

| 常量 | 原始估算值 | 理由 |
|---|---|---|
| `REVIEW_JSON_MAX_TOKENS` | 8192 | 输出虽短，思考/reasoning 计入 `max_tokens`。v1 的 4096 按「生成 11223 token 的 1/3」估算是错的：那次实测含推理，且审查输入是整天稿件 |
| `REVIEW_REQUEST_TIMEOUT.read` | 60s | 单次审查调用上限（⚠️ 实测踩线，现行 120s） |
| 最多 LLM 次数 | 2（JSON 一次 + 符合条件时文本一次） | 估算最坏 ≈ 120s（⚠️ 未计入 SDK 隐藏重试，现行已 `max_retries=0`） |
| BFF Abort 与前端 `REVIEW_TIMEOUT_MS` | 150_000（150s） | 覆盖 120s + 网络/解析余量；两边必须同值（⚠️ 现行 300_000） |

改其中任一值，必须同时改另外三个（含 `frontend/services/*` 与 BFF 的同值常量，有跨端断言锁定）。
这与 ADR D23 同构，但是**另一套**时钟。

---

## 十、安全与合规

1. **知情后才外发：** 按钮旁明示 `ai_review_model_name`。未配置不渲染按钮。点击才会把生成内容（含答案）发给第二家厂商。
2. **不注入资料原文。** materials 课审不了「是否忠于资料」，UI 不暗示能审这个。
3. **结论只给属主**，他人 404。
4. **学习 GET 继续剥答案。** 不得把 issue 清单塞进 `GET lessons` 来「图省事」。
5. **密钥不落日志。** 失败只记异常摘要与模型名。
6. **不改回写约束。** 只写生成物表的 `ai_*` 列。
7. **UI 必须写清：** 「另一家模型的判断，不是标准答案；不执行代码。」

---

## 十一、验证方案

| 层次 | 手段 | 必须覆盖 |
|---|---|---|
| 纯函数 | `backend/tests/test_generation_review.py` | `normalize_review`：合法、缺 summary、非法枚举、score 越界、issues>10 截断、缺 target 丢弃、非 dict / 含 error 抛错；无 issue 的 fail→warn；high+pass→warn。`content_fingerprint`：键序无关、内容变则哈希变 |
| 客户端契约 | 扩展 `test_llm_json_mode.py` 或新测 | 审查请求的 base_url/model **不是**主配置；`complete_json` **不被**审查路径调用；`or` 回落不存在（空串 key 不得打到主模型） |
| 数据库副本 | 同文件，复制 `.db` | 未配置 → 503；他人 → 404；非 draft 大纲 → 409；指纹变化 → 409 且库中仍是旧结论或空；`restart_generated` 后 `ai_review` 空且 **`reviewed_at` 仍在**；`set_generated_failed` 清空 `ai_*`；讲义进入 generating 即清空 |
| HTTP | `backend/tests/verify_generation_review_api.py`（monkeypatch，不烧钱） | 三个 POST 的 200/404/409；`GET day-content` 经 `GeneratedDayResponse` **仍带得出** `ai_review`；`GET lessons` 的 quiz 仍无 answer、body **无** `ai_review` / `outline_ai_review`；`GET lessons/.../ai-review` 能读出刚写入的结论 |
| 前端 | `node ./node_modules/typescript/bin/tsc --noEmit`；`node ./node_modules/next/dist/bin/next build` | 类型；`GeneratedDay.review` 仍是块数组 |
| 手工 | | ① draft 大纲审查 → 清单 → 重生成后清单消失；② 开课后天 1 讲义：质检区在讲义与小测之间，correctness 默认折叠，学习正文仍无答案；③ `/ai-learning` 生成 Day 5 → 审阅区审查 → 确认生效仍可用；④ 审查进行中点重新生成 → 409 或旧结论未写到新稿；⑤ 不配 `REVIEW_LLM_*` 时三处都无按钮 |

**验收判据：** 生成耗时与状态机不变；刷新后该在的结论还在；重生成后旧结论消失；讲义学习 GET 仍无答案。

---

## 十二、风险、局限与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| 厂商不支持 `response_format` | 第一次失败 | 仅 400+明确信息不支持时降级文本 |
| 思考模型吃掉 `max_tokens` | JSON 截断 | 8192；仍截断则 502 可重试。若审查模型强制思考且经常截断，再抬此值并同步 §9.2 |
| 审查期间重新生成 | 旧结论配新稿 | 指纹 409 + §6.2 清空 |
| LLM 误报/漏报（尤其答案） | 误导 | 仅建议；文案写明不是标准答案；讲义 correctness 默认折叠 |
| materials 课不注入资料 | 审不了忠实度 | 已知局限，不写进专项清单当能力 |
| 讲义不能重生成 | fail 无处落地 | §1.4 文案；二期再做 `regenerate-lesson`（须处理已考小测） |
| `sync_schema` 老行 NULL | 读取报错 | `or {}` / `or ""` |
| 回滚 | — | 去掉 `REVIEW_LLM_*` → `available=false`，按钮消失。接口仍 503。无需回退代码即可关功能 |

---

## 十三、交付要求

1. 登记 `CHANGELOG.md` **CHG-026**（验证命令与实际输出），更新第二节模块表与数据表；部署提示必须包含 `sync_schema`。
2. `AGENTS.md`「配置注意」补充 `REVIEW_LLM_*`：缺失时审查不可用、不阻断启动；前端靠 `ai_review_available` 藏按钮。
3. 实施计划：`docs/plans/2026-09-16-generation-review-service.md`（writing-plans）。
)
