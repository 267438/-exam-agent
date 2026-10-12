# 自定义学习计划 实施计划

> **目标：** 落地独立的「自定义课程」模块：用户给主题（可选资料）→ LLM 出大纲 → 确认后按天生成讲义与小测 → 2/3 过关解锁 → 本课检索问答。

**架构：** 新五张表 + `/api/custom-courses` + `/courses` 页面。复用分层、BM25 分词、`MarkdownView`、BFF 代理。不改 `ai_learning_*`、`study_plans`、`docs/ai-learning/`，不把自定义课注册进考公 chat orchestrator（避免 `common_prompt` 的考公人设污染）。

**技术栈：** FastAPI + SQLAlchemy 2 + 现有 OpenAI SDK + 自研 BM25（`tokenize_zh` / `_BM25Index`）+ Next.js App Router + Tailwind。**零新增依赖。**

**规格：** `docs/specs/2026-09-12-custom-learning-plan-design.md`  
**前置阅读：** `AGENTS.md`、CHG-010、ADR D17（CHG-009 看板滚动）  
**文档日期：** 2026-09-12

**实施状态：** 已落地（CHG-015）。下文保留当时的实施计划。

---

## 文件清单

### 新建

| 路径 | 职责 |
|---|---|
| `backend/app/services/custom_course_constants.py` | 天数钳制、资料上限、2/3、生成超时等常量 |
| `backend/app/models/custom_course.py` | 五张 ORM 表 |
| `backend/app/repositories/custom_course_repository.py` | 带 `user_id` 的数据访问；删除显式级联 |
| `backend/app/services/custom_course_chunker.py` | 资料/讲义切 chunk |
| `backend/app/services/custom_course_validate.py` | 大纲 JSON、讲义 JSON、进度推导 |
| `backend/app/services/custom_course_errors.py` | `CustomCourseError(status_code, code, message)` |
| `backend/app/services/custom_course_llm.py` | 结构化 LLM 调用 + 有限次重试 |
| `backend/app/services/custom_course_retriever.py` | 按 `(user_id, course_id)` 分桶的 BM25 |
| `backend/app/services/custom_course_service.py` | 课程/讲义/小测/问答编排 |
| `backend/app/prompts/custom_course_outline_prompt.py` | 大纲 prompt |
| `backend/app/prompts/custom_course_lesson_prompt.py` | 讲义+小测 prompt |
| `backend/app/prompts/custom_course_ask_prompt.py` | 问答 prompt（独立，不走 `prompt_service`） |
| `backend/app/agents/custom_course_agent.py` | 仅问答；不碰 Session |
| `backend/app/schemas/custom_course_schema.py` | Pydantic 契约 |
| `backend/app/api/custom_courses.py` | 路由 |
| `backend/tests/test_custom_course_chunker.py` | 切块单测 |
| `backend/tests/test_custom_course_validate.py` | 校验与进度推导单测 |
| `backend/tests/test_custom_course_progression.py` | 2/3 门控回归（临时库，不碰真实 db） |
| `backend/tests/test_custom_course_isolation.py` | 隔离 / 草稿锁 / 检索不串课 |
| `frontend/types/customCourse.ts` | 与后端 snake_case 对齐 |
| `frontend/services/customCourseService.ts` | 走 `/api/proxy/custom-courses/*` |
| `frontend/components/custom-course/CourseBoard.tsx` | 草稿预览或学习看板 |
| `frontend/components/custom-course/DraftOutline.tsx` | 大纲预览 + 确认/重生成 |
| `frontend/components/custom-course/OutlineNav.tsx` | 左侧大纲导航 |
| `frontend/components/custom-course/LessonPanel.tsx` | 讲义；409 轮询 |
| `frontend/components/custom-course/QuizPanel.tsx` | 小测；文案写「答对 2 题即可进入下一天」 |
| `frontend/components/custom-course/AskPanel.tsx` | SSE 问答 |
| `frontend/app/courses/page.tsx` | 列表（Server + Client 拆分同 ai-learning） |
| `frontend/app/courses/CourseList.tsx` | 列表交互 |
| `frontend/app/courses/new/page.tsx` | 创建 |
| `frontend/app/courses/new/NewCourseForm.tsx` | 创建表单 |
| `frontend/app/courses/[id]/page.tsx` | 看板入口 |

### 修改

| 路径 | 改动 |
|---|---|
| `backend/app/models/__init__.py` | 导出五张模型，保证 `create_all` 建表 |
| `backend/app/main.py` | `include_router(custom_courses_router)` |
| `frontend/app/api/_lib/backend.ts` | `ALLOWED_PREFIXES` 增加 `"custom-courses"` |
| `frontend/app/api/proxy/[...path]/route.ts` | 讲义 GET 单独 90s 超时；注释补白名单 |
| `frontend/services/http.ts` | `timeoutMs`；`detail` 为对象时读 `message`/`code` |
| `frontend/components/chat/ChatWindow.tsx` | 导航加「自定义课程」 |
| `frontend/app/review/page.tsx` | 同上 |
| `frontend/components/ai-learning/AiLearningBoard.tsx` | 侧栏加链到 `/courses` |
| `CHANGELOG.md` | 第二节当前状态 + 第三节 CHG 条目（落地时填实测输出） |

### 明确不改

`ai_learning_*` 模型/检索/满分逻辑、`study_plans`、`prompt_service._MODULE_PROMPTS`、chat 模块下拉、`docs/ai-learning/`、`frontend/proxy.ts` 的 matcher（已覆盖 `/courses`，不要把 `courses` 加进 PUBLIC_PATHS）。

---

### 任务 1: 常量与 ORM

**文件：**
- 创建: `backend/app/services/custom_course_constants.py`
- 创建: `backend/app/models/custom_course.py`
- 修改: `backend/app/models/__init__.py`

- [ ] **步骤 1: 写常量（禁止魔法数散落）**

```python
# backend/app/services/custom_course_constants.py
MIN_DAYS = 3
MAX_DAYS = 14
MAX_MATERIALS = 3
MAX_MATERIAL_CHARS = 80_000
MAX_MATERIALS_TOTAL_CHARS = 200_000
OUTLINE_MATERIAL_BUDGET = 8_000
LESSON_MATERIAL_BUDGET = 6_000
QUIZ_TOTAL = 3
PASS_SCORE = 2
GENERATING_TIMEOUT_SECONDS = 120
TOPIC_MAX_LEN = 200
DEFAULT_DAILY_MINUTES = 45
DEFAULT_LEVEL = "beginner"
SEARCHABLE_SECTIONS = ("material", "knowledge", "exercise")
STATUS_DRAFT = "draft"
STATUS_ACTIVE = "active"
STATUS_COMPLETED = "completed"
LESSON_GENERATING = "generating"
LESSON_READY = "ready"
LESSON_FAILED = "failed"
SOURCE_LLM = "llm"
SOURCE_MATERIALS = "materials"
LEVELS = ("beginner", "intermediate", "advanced")
```

- [ ] **步骤 2: 建五张表**

`custom_course.py` 对齐规格 §4。要点：

- 所有 `user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)`，**禁止 `default=`**。
- `CustomCourse.outline` / `assumptions` 用 `JSON`。
- `CustomCourseLesson`：`UniqueConstraint("course_id", "day", name="uq_custom_course_lesson_day")`。
- `CustomCourseProgress`：`UniqueConstraint("user_id", "course_id", "day", name="uq_custom_course_progress_day")`。
- `CustomCourseChunk`：`UniqueConstraint("course_id", "anchor", name="uq_custom_course_chunk_anchor")`。
- FK 可写 `ForeignKey("custom_course.id")` 作文档；**删除时仍由 repository 显式按表删除**（SQLite 运行时默认不开 `PRAGMA foreign_keys`）。
- 表名：`custom_course` / `custom_course_material` / `custom_course_chunk` / `custom_course_lesson` / `custom_course_progress`。

`CustomCourseLesson.quiz` 为 JSON list（含 answer）。`generating_started_at` 可空。

- [ ] **步骤 3: 注册模型**

在 `backend/app/models/__init__.py` 增加 import 并列入 `__all__`。`main.py` 已有 `import app.models  # noqa`，启动时 `create_all` 会建新表。

- [ ] **步骤 4: 验证**

```bash
cd backend
python -c "from app.models.custom_course import CustomCourse, CustomCourseMaterial, CustomCourseChunk, CustomCourseLesson, CustomCourseProgress; print('ok', CustomCourse.__tablename__)"
python -m scripts.sync_schema --dry-run
```

预期：打印 `ok custom_course`；dry-run 输出 **「schema 已与 ORM 定义一致」或仅提示新表将由 create_all 创建、旧表无缺列**。若 dry-run 把新表报成「缺表」，可启动一次 uvicorn 让 `create_all` 建表后再跑 dry-run，必须看到旧表（`ai_learning_*` / `study_plans` / `wrong_questions` / `user_profiles`）**没有新增列**。

---

### 任务 2: 错误类型与 Repository

**文件：**
- 创建: `backend/app/services/custom_course_errors.py`
- 创建: `backend/app/repositories/custom_course_repository.py`

- [ ] **步骤 1: 统一错误**

```python
class CustomCourseError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code

def not_found() -> CustomCourseError:
    return CustomCourseError("课程不存在", status_code=404)

def conflict(message: str, code: str | None = None) -> CustomCourseError:
    return CustomCourseError(message, status_code=409, code=code)

def bad_request(message: str) -> CustomCourseError:
    return CustomCourseError(message, status_code=422)

def llm_failed(message: str) -> CustomCourseError:
    return CustomCourseError(message, status_code=502)
```

API 层：`status_code==404` 且无 code → `HTTPException(404, detail=message)`；有 `code` → `detail={"code": code, "message": message}`。

- [ ] **步骤 2: Repository 方法（全部 `user_id` 必填、无默认值）**

```python
class CustomCourseRepository:
    def __init__(self, db: Session) -> None: ...

    def create_course(self, row: CustomCourse) -> CustomCourse: ...
    def get_course(self, user_id: str, course_id: int) -> CustomCourse | None:
        return self.db.query(CustomCourse).filter(
            CustomCourse.id == course_id, CustomCourse.user_id == user_id
        ).one_or_none()

    def list_courses(self, user_id: str) -> list[CustomCourse]:
        return (self.db.query(CustomCourse)
                .filter(CustomCourse.user_id == user_id)
                .order_by(CustomCourse.created_at.desc()).all())

    def add_materials(self, rows: list[CustomCourseMaterial]) -> None: ...
    def list_materials(self, user_id: str, course_id: int) -> list[CustomCourseMaterial]: ...

    def upsert_chunks(self, user_id: str, course_id: int, rows: list[CustomCourseChunk]) -> None:
        """按 (course_id, anchor) 已存在则更新 content/title/section_type/day/char_count。"""

    def list_chunks(self, user_id: str, course_id: int, section_types: tuple[str, ...] | None = None) -> list[CustomCourseChunk]: ...

    def get_lesson(self, user_id: str, course_id: int, day: int) -> CustomCourseLesson | None: ...
    def add_lesson(self, row: CustomCourseLesson) -> CustomCourseLesson: ...
    def save_lesson(self, row: CustomCourseLesson) -> None: ...

    def list_progress(self, user_id: str, course_id: int) -> list[CustomCourseProgress]: ...
    def get_progress_day(self, user_id: str, course_id: int, day: int) -> CustomCourseProgress | None: ...
    def upsert_progress(self, row_fields: dict) -> CustomCourseProgress: ...

    def delete_course(self, user_id: str, course_id: int) -> bool:
        """
        顺序：progress → lesson → chunk → material → course。
        每步都带 user_id + course_id。找不到 course 返回 False。
        """
```

`get_course` 不存在返回 `None`，由 service 转 `not_found()`（404，不 403）。

- [ ] **步骤 3: 验证**

```bash
cd backend
python -c "from app.repositories.custom_course_repository import CustomCourseRepository; import inspect; print(inspect.signature(CustomCourseRepository.get_course))"
```

预期：参数含 `user_id`，无默认值。

---

### 任务 3: 资料切块

**文件：**
- 创建: `backend/app/services/custom_course_chunker.py`

- [ ] **步骤 1: 实现**

资料：若正文含 `^#{2,3} ` 行（`re.MULTILINE`），按该标题切开；否则按空行分段，再把段落打包到 500–800 字窗口。

返回 `list[dict]`：`origin="material"`，`day=None`，`section_type="material"`，`seq` 从 1，`title`，`content`，`anchor` 稍后由 service 写成 `material:{material_id}:{seq}`（切块时 material_id 还没有，先返回 `seq`）。

讲义切块 `chunk_lesson(day, markdown, quiz) -> list[dict]`：

- 按 `^## ` 或 `^### ` 切 markdown；无标题则整篇一个 `day{N}:knowledge:1`。
- 每个知识块 `section_type="knowledge"`，`anchor=f"day{day}:knowledge:{seq}"`。
- 若标题含「动手练习」→ `exercise`，anchor `day{N}:exercise:1`。
- 每道 quiz 一卡：`section_type="question"`，content 只含题干+选项、**不含 answer**，anchor `day{N}:question:{seq}`。

- [ ] **步骤 2: 验证** — 见任务 5。

---

### 任务 4: 校验器与进度推导

**文件：**
- 创建: `backend/app/services/custom_course_validate.py`

- [ ] **步骤 1: `validate_create_payload`**

- `topic` strip 后 1..`TOPIC_MAX_LEN`
- `level` 若给则 ∈ `LEVELS`
- `target_days` 若给则 ∈ `[MIN_DAYS, MAX_DAYS]`
- `daily_minutes` 若给则 10..480
- `materials` 至多 3 条；每条 `name` 非空、`text` 非空且 `len<=MAX_MATERIAL_CHARS`；合计 ≤ `MAX_MATERIALS_TOTAL_CHARS`
- 失败 `raise bad_request("中文原因")`

- [ ] **步骤 2: `normalize_outline(raw: dict, target_days: int | None) -> dict`**

- 无 `error` 键；有 `title`、`days`
- `total_days` 缺省则 `len(days)`
- 钳制：若用户给了 `target_days`，要求 `total_days == target_days`（创建时已钳入 3..14）；若未给，`total_days` 必须已在 3..14，否则失败
- `days` 长度等于 `total_days`；`day` 恰好 1..N；每项 `title` 非空；`objectives` 为 1..5 个非空字符串；`estimated_minutes` 缺省填 `DEFAULT_DAILY_MINUTES`
- `assumptions` 缺省 `[]`；`follow_up_question` 缺省 `""`
- 失败 raise `llm_failed("大纲结构不合法：...")`

- [ ] **步骤 3: `normalize_lesson(raw: dict) -> dict`**

- `lesson_markdown` 非空
- 禁止子串「正确答案」
- `quiz` 恰好 `QUIZ_TOTAL` 题；每题 `options` 四个且 key 为 A/B/C/D；`answer` 大写后 ∈ {A,B,C,D}
- `knowledge_points` 缺省 `[]`
- 失败 `llm_failed`

- [ ] **步骤 4: `derive_progress(outline: dict, progress_rows, status: str) -> dict`**

```python
passed_days = sorted(r.day for r in progress_rows if r.passed)
total = int(outline["total_days"])
max_unlocked_day = max(passed_days) if passed_days else 0
if total in passed_days or status == STATUS_COMPLETED:
    current_day = total
else:
    current_day = min(max_unlocked_day + 1, total)
days = []
for item in outline["days"]:
    d = item["day"]
    if d in set(passed_days):
        st = "done"
    elif d == current_day:
        st = "unlocked"
    else:
        st = "locked"
    days.append({... topic: item["title"], status: st, quiz_score from row ...})
return {
    "max_unlocked_day": max_unlocked_day,
    "current_day": current_day,
    "total_days": total,
    "passed_days": len(passed_days),
    "days": days,
}
```

锁定期判定：`day > current_day`（completed 时 current=total，全天可读）。

---

### 任务 5: chunker / validate 单测

**文件：**
- 创建: `backend/tests/test_custom_course_chunker.py`
- 创建: `backend/tests/test_custom_course_validate.py`

不连真实库、不调 LLM。文件头 `sys.path.insert` 指向 `backend/`，与 `test_ai_learning_parser.py` 相同。

必须覆盖：

1. Markdown `##` 切开 ≥2 块
2. 无标题长文被打包，单块 ≤800 字（允许最后一块更短）
3. `chunk_lesson` 的 question 块 content 不含 `answer` 字母对应的「正确答案是 B」
4. 大纲 `days` 不连续 → 失败
5. `total_days=2`（低于 MIN）→ 失败
6. `derive_progress`：无进度 → `max_unlocked_day=0`，`current_day=1`
7. Day1 `passed` → `current_day=2`
8. 全部通过 → `current_day=total`

```bash
cd backend
python tests/test_custom_course_chunker.py
python tests/test_custom_course_validate.py
```

预期：打印 `[OK]`，exit 0。

---

### 任务 6: Prompt（独立，不注册进 prompt_service）

**文件：**
- 创建: `backend/app/prompts/custom_course_outline_prompt.py`
- 创建: `backend/app/prompts/custom_course_lesson_prompt.py`
- 创建: `backend/app/prompts/custom_course_ask_prompt.py`

不要改 `prompt_service.py`，不要把「自定义课程」加进考公模块表。

- [ ] **步骤 1: 大纲 prompt**

`OUTLINE_PROMPT` 用 `{{topic}}` `{{level}}` `{{target_days}}` `{{daily_minutes}}` `{{source_mode}}` `{{material_excerpts}}` 替换。硬性要求：

> **CHG-020 订正**：另加 `{{description}}` `{{learner_identity}}`（选填，各 ≤500 字，未提供时渲染为「（未提供）」），
> 并在模板中增加【个人化要求】段（描述决定取舍与天数分配、身份决定深度与单日份量）。

- 只输出一个 JSON 对象（可包在 \`\`\`json 中）
- 字段对齐规格 §5.1
- `source_mode=materials`：节奏必须能被资料覆盖；资料不够的天写入 `assumptions`，禁止把资料没有的 API/定理写成「资料原话」
- `source_mode=llm`：`assumptions` **必须**含「内容由模型生成，可能有错」
- 天数：若 `target_days` 非空必须等于该数字；否则 3..14

- [ ] **步骤 2: 讲义 prompt**

输入占位：`{{day}}` `{{day_title}}` `{{objectives}}` `{{prev_title}}` `{{next_title}}` `{{source_mode}}` `{{material_excerpts}}`。硬性要求：

> **CHG-020 订正**：另加独立 **【本课背景】** 块的 `{{course_topic}}` `{{course_description}}` `{{learner_identity}}`，
> 并显式声明「仅用于把握取舍与讲解方式，**严禁**据此讲解第 {{day}} 天之后的内容」——
> 只影响讲解方式，**不放松**「只讲当天」的门控。

- JSON：`lesson_markdown` / `knowledge_points` / `quiz`（恰好 3 题，A–D，`answer` 为字母）
- markdown 结构：今日目标 / 2~3 个知识点 / 动手练习
- **禁止**出现「正确答案」字样，禁止在 markdown 里写答案
- 只写当天；`next_title` 仅可一句话提及「下次将学…」，不得展开
- materials 模式只根据 excerpts 写；不够就写「资料未覆盖，从大纲目标作最低补充」并避免杜撰具体 API

- [ ] **步骤 3: 问答 prompt**

`ASK_PROMPT` 占位：`{{title}}` `{{source_mode}}` `{{current_day}}` `{{total_days}}` `{{outline_titles}}` `{{knowledge_block}}`。硬性要求：

- 只根据 knowledge_block 与大纲回答；块为空时说「本课资料/讲义里没有」
- `current_day` 之后的天：只可提大纲标题，不得展开、不得出题，引导回当天
- 不得泄露或推测小测答案
- `source_mode=llm` 时声明可能不准确
- **不要**使用考公人设或「胡小冬」

- [ ] **步骤 4: 验证**

```bash
cd backend
python -c "from app.prompts.custom_course_outline_prompt import OUTLINE_PROMPT; from app.prompts.custom_course_lesson_prompt import LESSON_PROMPT; from app.prompts.custom_course_ask_prompt import ASK_PROMPT; assert '{{topic}}' in OUTLINE_PROMPT and '胡小冬' not in ASK_PROMPT; print('ok')"
```

---

### 任务 7: 结构化 LLM 封装

**文件：**
- 创建: `backend/app/services/custom_course_llm.py`

复用 `app.services.llm_plan_helper.parse_llm_json`，不要复制解析器。

```python
def complete_json(system_prompt: str, user_prompt: str, temperature: float = 0.3, retries: int = 1) -> dict:
    last: dict = {}
    for _ in range(retries + 1):
        raw = llm_service.chat_completion(
            [{"role": "system", "content": system_prompt},
             {"role": "user", "content": user_prompt}],
            temperature=temperature,
        )
        last = parse_llm_json(raw)
        if "error" not in last:
            return last
    raise llm_failed(last.get("error") or "LLM JSON 解析失败")
```

`render(template: str, mapping: dict[str, str]) -> str`：对每个 `{{key}}` 做 `replace`，值里若含 `{{` 不递归。

---

### 任务 8: CustomCourseRetriever

**文件：**
- 创建: `backend/app/services/custom_course_retriever.py`

- [ ] **步骤 1: 实现**

从 `app.services.retriever` **只导入** `tokenize_zh` 与 `_BM25Index`，不要复用 `Retriever` 单例（那是「公共课 ∪ 用户私有」桶）。

```python
class CustomCourseRetriever:
    def __init__(self) -> None:
        self._buckets: dict[tuple[str, int], _Bucket] = {}

    def invalidate(self, user_id: str, course_id: int | None = None) -> None: ...

    def search(self, db, query: str, user_id: str, course_id: int, top_k: int = 5,
               sections: tuple[str, ...] = SEARCHABLE_SECTIONS) -> list[dict]:
        """仅 custom_course_chunk 且 user_id+course_id；排除 question。"""
```

签名：`(count, max_id, max_updated_at)` 仅针对该课 chunk。写入 chunk 后 service 必须 `invalidate(user_id, course_id)`。

预算截断在 service 组 `knowledge_block` 时做（大纲 8000 / 讲义检索 6000 / 问答沿用 `settings.ai_learning_max_context_chars` 若存在，否则 4000）。

模块级单例：`custom_course_retriever = CustomCourseRetriever()`。

标题重复两遍再 `tokenize_zh`，与平台课一致。

---

### 任务 9: 课程生命周期 Service

**文件：**
- 创建: `backend/app/services/custom_course_service.py`（本任务写创建/列表/详情/重生成/确认/删除；讲义小测问答可先 stub 或同文件后续任务追加）

单例 `custom_course_service = CustomCourseService()`。

- [ ] **步骤 1: `_require_course(db, user_id, course_id) -> CustomCourse`**

`repo.get_course` 为 None → `raise not_found()`。

- [ ] **步骤 2: `create_course(db, user_id, payload) -> CustomCourse`**

1. `validate_create_payload`
2. `source_mode = SOURCE_MATERIALS if payload.materials else SOURCE_LLM`
3. **先不写库** 调 LLM 生成大纲（`complete_json` + `normalize_outline`）。失败则不落行。
4. 成功后 insert course（`status=draft`，`confirmed_at=None`）
5. 若有资料：逐条 insert material，切块，`anchor=f"material:{material.id}:{seq}"`，`upsert_chunks`，`invalidate`

大纲 excerpts：按资料块顺序拼接至 `OUTLINE_MATERIAL_BUDGET`。

LLM 失败：不留草稿。用 try/except，尚未 commit 则 rollback。

- [ ] **步骤 3: `regenerate_outline`**

仅 `draft`，否则 `conflict("课程已确认，不能重新生成大纲")`。覆盖 title/outline/assumptions/follow_up/raw。资料不动。失败保留旧大纲并 `llm_failed`。

- [ ] **步骤 4: `confirm`**

仅 `draft`；`normalize_outline` 再跑一遍防脏数据；`status=active`，`confirmed_at=datetime.utcnow()`。**不**生成 Day1 讲义。

- [ ] **步骤 5: `get_detail` / `list_courses`**

详情带 `derive_progress`。列表每项：`id, title, topic, status, total_days, passed_days, max_unlocked_day, current_day, created_at`。

- [ ] **步骤 6: `delete_course`**

`delete_course` False → not_found。成功 `invalidate(user_id, course_id)`。

- [ ] **步骤 7: 验证**

用任务 15 的临时库 + monkeypatch；本任务可先手跑：

```bash
cd backend
python -c "from app.services.custom_course_service import custom_course_service; print(callable(custom_course_service.create_course))"
```

---

### 任务 10: 按天生成讲义

**文件：**
- 修改: `backend/app/services/custom_course_service.py`

- [ ] **步骤 1: `get_or_create_lesson(db, user_id, course_id, day) -> dict`**

1. `_require_course`；`status==draft` → `conflict("请先确认大纲")`
2. `day` 不在 1..total → 404 `not_found()`（与锁定期一样不暴露）
3. `progress = derive_progress(...)`；`day > current_day` → `not_found()`（规格：锁定期 404）
4. 已有 `ready` → 返回 **剥离 quiz.answer/explanation** 的 dict，并确保 progress 行存在（`studied_at` 首次写入）
5. 已有 `generating` 且未超时 → `conflict("正在生成当天讲义", code="generating")`
6. `failed` 或 generating 超时：接管，设 `generating` + `generating_started_at=now`
7. 无行：`INSERT generating`。`IntegrityError` → rollback 后回到步骤 4–6
8. 调 LLM：`material` 检索 `query=day_title + " " + " ".join(objectives)`，`sections=("material",)`，`top_k=5`，截断 `LESSON_MATERIAL_BUDGET`
9. `normalize_lesson`；成功写 markdown/quiz/knowledge_points/`ready`；`chunk_lesson` + upsert + invalidate
10. 失败：`status=failed`，`error_message=...`，raise `llm_failed`
11. 返回给 API 的 quiz **无答案**

`prev_title` / `next_title` 只从 outline 取字符串，不注入下一天讲义。

---

### 任务 11: 小测判分

**文件：**
- 修改: `backend/app/services/custom_course_service.py`

- [ ] **步骤 1: `get_quiz`**

讲义必须 `ready` 且 `day <= current_day`，否则 404。返回 3 题（index 1..3），无 answer/explanation。

- [ ] **步骤 2: `submit_quiz(db, user_id, course_id, day, answers)`**

- 课程 `draft` → 409
- 无 ready 讲义或锁定天 → 404
- `completed` 允许再交卷，更新分数，**不**把 status 改回 active，**不**回退 max_unlocked
- 判分：`answer.strip().upper()` 与标准答案比较，每题 0/1
- `passed = score >= PASS_SCORE`（2）
- upsert progress（覆盖 answers）
- 若 `passed` 且 `day == total_days`：`course.status = completed`
- 返回 `{score, total, passed, items: [{question_index, correct, answer, explanation}], current_day, max_unlocked_day}`
- **禁止**调用 `WrongQuestionRepository`

同一套 quiz 可重复提交。

---

### 任务 12: 问答 Agent 与 knowledge_block

**文件：**
- 创建: `backend/app/agents/custom_course_agent.py`
- 修改: `backend/app/services/custom_course_service.py`

- [ ] **步骤 1: Agent**

```python
class CustomCourseAgent:
    def run_stream(self, user_input: str, context: dict):
        messages = self._messages(user_input, context)
        yield from llm_service.chat_completion_stream(messages, temperature=0.3)

    def _messages(self, user_input, context):
        from app.prompts.custom_course_ask_prompt import ASK_PROMPT
        from app.services.custom_course_llm import render
        system = render(ASK_PROMPT, {k: str(context.get(k, "")) for k in
            ["title", "source_mode", "current_day", "total_days", "outline_titles", "knowledge_block"]})
        return [{"role": "system", "content": system}, {"role": "user", "content": user_input}]
```

`context` 全是 str/dict 已序列化字段，无 ORM。

- [ ] **步骤 2: `prepare_ask(db, user_id, course_id, question) -> dict`**

- 课程必须非 draft，否则 409
- search 全部 SEARCHABLE_SECTIONS（含已生成讲义，含「未来天」若存在）
- 拼接 knowledge_block，超预算截断并标注
- 返回纯 dict：`title, source_mode, current_day, total_days, outline_titles, knowledge_block, sources`
- **本方法返回后 API 必须关闭 db，再迭代 stream**

不要把自定义课接到 `orchestrator` / `/api/chat`。

---

### 任务 13: Schema 与 API

**文件：**
- 创建: `backend/app/schemas/custom_course_schema.py`
- 创建: `backend/app/api/custom_courses.py`

- [ ] **步骤 1: Pydantic**

```python
class MaterialIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    text: str = Field(..., min_length=1)

class CourseCreateRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=200)
    level: str | None = None
    target_days: int | None = Field(default=None, ge=3, le=14)
    daily_minutes: int | None = Field(default=None, ge=10, le=480)
    # CHG-020 新增（选填自由文本）
    description: str | None = Field(default=None, max_length=500)
    learner_identity: str | None = Field(default=None, max_length=500)
    materials: list[MaterialIn] = Field(default_factory=list)

class QuizSubmitRequest(BaseModel):
    answers: list[QuizAnswerIn]  # question_index: 1..3, answer: str

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
```

请求模型 **不得出现 `user_id` 字段**。列表/详情/讲义/小测响应用 `model_config = ConfigDict(from_attributes=True)` 或手拼 dict。

- [ ] **步骤 2: 路由 `prefix="/api/custom-courses"`**

全部 `user: User = Depends(get_current_user)`。捕获 `CustomCourseError` 转 HTTPException。

| 方法 | 路径 | 调用 |
|---|---|---|
| POST | `/` | create |
| GET | `/` | list |
| GET | `/{course_id}` | detail |
| POST | `/{course_id}/regenerate-outline` | regenerate |
| POST | `/{course_id}/confirm` | confirm |
| DELETE | `/{course_id}` | delete，成功 204 |
| GET | `/{course_id}/lessons/{day}` | get_or_create_lesson |
| GET | `/{course_id}/quiz/{day}` | get_quiz |
| POST | `/{course_id}/quiz/{day}/submit` | submit |
| POST | `/{course_id}/ask` | SSE |

Ask 实现照抄 `ai_learning.ask_stream` 的 **L7 模式**：

```python
@router.post("/{course_id}/ask")
def ask_stream(course_id: int, request: AskRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ctx = custom_course_service.prepare_ask(db, user.id, course_id, request.question)
    # 此处之后生成器不得使用 db
    def event_generator():
        try:
            yield f"data: {json.dumps({'sources': ctx['sources']}, ensure_ascii=False)}\n\n"
            for piece in CustomCourseAgent().run_stream(request.question, ctx):
                yield f"data: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
    return StreamingResponse(event_generator(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
```

`ctx["sources"]` 必须是已 `dict` 化的列表，不能是 ORM。

---

### 任务 14: 挂到 FastAPI

**文件：**
- 修改: `backend/app/main.py`

```python
from app.api.custom_courses import router as custom_courses_router
# include_router 放在 ai_learning_router 旁
app.include_router(custom_courses_router)
```

- [ ] **步骤 1: 验证路由**

```bash
cd backend
python -c "from app.main import app; print(sorted({getattr(r,'path',None) for r in app.routes if hasattr(r,'path') and 'custom-courses' in (r.path or '')}))"
```

预期：含 `/api/custom-courses/`、`/{course_id}`、`/confirm`、`/lessons/{day}`、`/quiz/{day}`、`/ask` 等。

重启 uvicorn 一次（若已在跑 `--reload` 会自己加载），再：

```bash
python -m scripts.sync_schema --dry-run
```

预期：旧表无缺列。

---

### 任务 15: 进度门控回归测试

**文件：**
- 创建: `backend/tests/test_custom_course_progression.py`

**不要**复制 `exam_agent.db`。用临时空库：

```python
_TMP = tempfile.mkdtemp(prefix="custom_course_prog_")
_DB = os.path.join(_TMP, "t.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "custom-course-test-secret")
# 然后 import Base, engine, models, create_all
```

构造用户 `prog_user`（写入 `users` 表，密码随意哈希）。

Monkeypatch `custom_course_llm.complete_json`：

- 大纲：固定 3 天 title Day1/2/3
- 讲义：固定 3 题答案 A/B/C，markdown 无「正确答案」

用例（`check` 函数同 `test_quiz_progression.py`）：

1. create → status draft；list 能看到
2. confirm → active；`current_day==1`；`max_unlocked_day==0`
3. GET lesson day=2 → 抛 `CustomCourseError` status 404；查库无 day=2 lesson 行
4. GET lesson day=1 → ready，返回 quiz 无 `answer` 键
5. submit 1/3（只对一题）→ `passed is False`，`current_day==1`
6. submit 2/3 → `passed is True`，`current_day==2`
7. GET lesson day=2 成功
8. 再 GET lesson day=1：同一 markdown（不二次调用 LLM）——用计数器包一层 fake，第二次 get_or_create_lesson 计数不增加
9. Day2、Day3 都 2/3 通过 → `status==completed`，`current_day==3`
10. completed 后再 submit day3 全错：`passed False` 但 `course.status` 仍 `completed`

```bash
cd backend
python tests/test_custom_course_progression.py
```

预期：全部 PASS，exit 0。

---

### 任务 16: 隔离 / 草稿锁 / 检索不串课

**文件：**
- 创建: `backend/tests/test_custom_course_isolation.py`

同样临时空库 + 两个用户 `cca` / `ccb`。Monkeypatch LLM 同上。

1. A 创建并 confirm 课 `ca`，写入一条 material chunk「只有A可见的Java关键字」
2. B 创建并 confirm 课 `cb`，material「只有B可见的Python关键字」
3. `repo.get_course("cca", cb.id)` 为 None；service 调 B 的 id 以 A 身份 → `CustomCourseError` 404
4. `delete_course("cca", cb.id)` False
5. `custom_course_retriever.search(db, "Java", "ccb", cb.id)` 命中标题/正文 **不含**「Java关键字」
6. `search(db, "Python", "cca", ca.id)` 不含 Python 关键字
7. 直接查 `AiLearningChunk` 不应被 custom retriever 读到：在库中 insert 一张 `PUBLIC_OWNER` 的假卡（可 skip 若不想碰该表：改为断言 search 的 SQL 只查 `CustomCourseChunk`——读 `custom_course_retriever.py` 源码 `assert "AiLearningChunk" not in inspect.getsource(...)`）
8. A 对已 confirm 的课 `regenerate_outline` / `confirm` → 409
9. A 的 ask `prepare_ask` 的 knowledge_block 不含 B 的资料原文

可选：用 `TestClient` + `issue_token` 打 HTTP，断言无 `user_id` 查询参数也能工作；body 塞 `user_id` 被 Pydantic 忽略，归属仍是 token 用户。若加 HTTP 用例，参考 `test_user_isolation.py` 的 token 写法。

```bash
cd backend
python tests/test_custom_course_isolation.py
```

预期：全部 PASS。

---

### 任务 17: BFF 白名单与讲义超时

**文件：**
- 修改: `frontend/app/api/_lib/backend.ts`
- 修改: `frontend/app/api/proxy/[...path]/route.ts`
- 修改: `frontend/services/http.ts`

写前端前先读：`frontend/node_modules/next/dist/docs/01-app/02-guides/authentication.md` 与 `.../03-file-conventions/proxy.md`（Next 16 是 `proxy.ts` 不是 middleware）。

- [ ] **步骤 1: 白名单**

`ALLOWED_PREFIXES` 增加 `"custom-courses"`。注释同步列出。

- [ ] **步骤 2: 仅讲义 GET 90s**

在 `handle()` 里 `fetch` 前：

```ts
const isLessonGet =
  method === "GET" &&
  segments[0] === "custom-courses" &&
  segments[2] === "lessons";
const timeoutMs = isLessonGet ? 90_000 : 60_000;
```

`fetch(upstream, { ..., signal: AbortSignal.timeout(timeoutMs) })`。全局其它请求可维持 60s 或保持原样不超时——**不要**把默认改成无限。

- [ ] **步骤 3: http.ts**

`requestJson` 增加可选 `timeoutMs`、`okStatuses?: number[]`（让 409 不直接 throw，或单独 `requestJsonAllow409`）。更干净：

```ts
export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}
```

`toError`：若 `detail` 是 `{message, code}`，message 用 `detail.message`，code 挂到 `ApiError`。401 仍 `UnauthorizedError`。

`requestJson` 支持 `timeoutMs`：`AbortSignal.timeout(timeoutMs)`。

- [ ] **步骤 4: 验证**

```bash
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：无错误。此时新页面可能尚未建，只要改动的 ts 能过。

---

### 任务 18: 前端类型与 service

**文件：**
- 创建: `frontend/types/customCourse.ts`
- 创建: `frontend/services/customCourseService.ts`

字段 **snake_case** 与后端一致。至少：

`CustomCourseSummary` / `CustomCourseDetail`（含 outline.days、progress 字段）/ `CourseLesson`（`lesson_markdown`, `knowledge_points`, `quiz` 无答案）/ `QuizView` / `QuizSubmitResult`。

```ts
export async function createCourse(body: CourseCreateRequest): Promise<CustomCourseDetail>
export async function listCourses(): Promise<{ items: CustomCourseSummary[]; total: number }>
export async function getCourse(id: number): Promise<CustomCourseDetail>
export async function regenerateOutline(id: number): Promise<CustomCourseDetail>
export async function confirmCourse(id: number): Promise<CustomCourseDetail>
export async function deleteCourse(id: number): Promise<void>  // 204
export async function getLesson(id: number, day: number): Promise<CourseLesson>
export async function getQuiz(id: number, day: number): Promise<QuizView>
export async function submitQuiz(id: number, day: number, answers: ...): Promise<QuizSubmitResult>
```

`getLesson`：`timeoutMs: 90_000`。捕获 `ApiError`：`status===409 && code==="generating"` 时 `await sleep(2000)` 再 GET，最多 30 次（60s），仍 generating 则 throw `new Error("讲义仍在生成，请稍后刷新")`。

Ask：`requestStream("custom-courses/${id}/ask", { question })`，事件格式与 ai-learning 相同（`data: {"text"}` / `[DONE]` / `{"error"}` / 首包 `sources`）。

页面与组件不得直接 `fetch` 后端 8000。

---

### 任务 19: 列表页与创建页

**文件：**
- 创建: `frontend/app/courses/page.tsx`
- 创建: `frontend/app/courses/CourseList.tsx`
- 创建: `frontend/app/courses/new/page.tsx`
- 创建: `frontend/app/courses/new/NewCourseForm.tsx`

`page.tsx` 保持 Server Component：`await verifySession()` + metadata，交互下沉客户端组件（对齐 `frontend/app/ai-learning/page.tsx`）。

列表卡片：title、status 中文（草稿/学习中/已完成）、`passed_days/total_days`、点进 `/courses/[id]`。空态按钮去 `/courses/new`。删除需确认。

创建表单：

- topic 必填
- level 下拉：不选 / 初级 / 中级 / 高级（不选则不传）
- target_days number 3–14 可选
- daily_minutes 可选
- **课程描述 / 自我身份（CHG-020）：** 两个 `<textarea maxLength={500}>`，选填；空值不传（`undefined`），成功创建后在草稿页回显
- 资料：可多次「粘贴」；也可 `<input type="file" accept=".md,.txt,text/plain,text/markdown" multiple>`，用 `FileReader.readAsText` 放进 `materials: [{name, text}]`，前端先拦 3 条与超长
- 提交 `createCourse`，成功 `router.push(`/courses/${id}`)`
- 生成中按钮 disabled「正在生成大纲…」

---

### 任务 20: 课程看板

**文件：**
- 创建: `frontend/app/courses/[id]/page.tsx`（Server：verifySession + `<CourseBoard />`）
- 创建: 任务清单中的 `frontend/components/custom-course/*`

布局 **必须** ADR D17：`flex h-screen overflow-hidden`；左侧常驻；`main` 唯一 `overflow-y-auto`。不要再套一层页面滚动。

- `status===draft`：渲染 `DraftOutline`（只读大纲表 + 确认 + 重新生成）。无讲义、无问答。
- `active|completed`：左 `OutlineNav` + `AskPanel`；右 `LessonPanel` + `QuizPanel`。Quiz 文案：**「答对 2 题即可进入下一天」**（不要写满分）。
- 锁定天在导航里灰色，点击提示先通过上一天。
- Lesson 加载中显示「正在生成当天讲义」。
- 复用 `@/components/ai-learning/MarkdownView`，不要改它的解析行为。
- 不要 import 平台课 `QuizPanel`（满分门控不同）。

AskPanel：解析 SSE；来源列表可简；流式正文用 MarkdownView。

完成后 `CourseBoard` 重新 `getCourse` 刷新 `current_day`。

---

### 任务 21: 导航入口

**文件：**
- 修改: `frontend/components/chat/ChatWindow.tsx`（`/review`、`/ai-learning` 旁加 `/courses`「自定义课程」）
- 修改: `frontend/app/review/page.tsx` 侧栏同样加
- 修改: `frontend/components/ai-learning/AiLearningBoard.tsx` 展开态与收起态各加一条链（收起用 `📖` 即可）

不要改登录成功默认跳转 `/ai-learning`。不要把自定义课塞进 chat `MODULES`。

`frontend/proxy.ts`：**不要改 matcher**。`/courses` 已被保护；不要加入 PUBLIC_PATHS。

---

### 任务 22: 前端类型检查

```bash
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：exit 0。禁止用 `npx tsc`（会触发 wsl shim）。

有浏览器工具时：登录 → `/courses/new` 建一门无资料 3 天课 → 确认 → 打开 Day1（允许等生成）→ 故意答错 2 题只对 1 题，确认未解锁 Day2 → 再答对 2 题解锁。无浏览器则依赖任务 15–16 的单测 + 本任务 tsc，并在 CHANGELOG 写明未做 UI 手测。

---

### 任务 23: 登记 CHANGELOG

**文件：**
- 修改: `CHANGELOG.md` 第二节「当前状态」模块表增加一行「自定义课程」；数据表增加五张；阶段规划增加 P6。
- 第三节倒序插入 `CHG-015`（若仓库在执行时已有更大序号则用下一个）。

必须附验证证据（复制真实输出，禁止写「应该没问题」）：

```text
python tests/test_custom_course_chunker.py
python tests/test_custom_course_validate.py
python tests/test_custom_course_progression.py
python tests/test_custom_course_isolation.py
python -m scripts.sync_schema --dry-run
cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
```

遗留/风险写：无资料讲义可能不准确；同步生成依赖 90s 超时；2/3 与平台课满分并存。

本任务在测试通过后做。提交 git **不是**本任务的一部分。

---

### 任务 24: 提交（可选，需用户明确要求）

仅当用户说「提交 / commit」时执行。不要 `--no-verify`，不要 `git add` `.env`。

建议说明（why）：

```text
新增独立的自定义课程模块，支持按主题生成大纲并按天学习。
```

---

## 规格覆盖对照

| 规格条款 | 任务 |
|---|---|
| 独立五张表、不改 ai_learning_* | 1, 14 |
| 混合资料 / 纯生成 | 3, 6, 9 |
| 多门课独立进度 | 2 unique(user,course,day), 16 |
| 大纲预览、不可改、可重生成 | 9, 20 |
| 确认后按天生成 | 10, 20 |
| 2/3 解锁、满分文案不混用 | 4, 11, 15, 20 |
| 问答检索本课全部已生成+资料、prompt 禁超前 | 8, 12, 16 |
| 不写 wrong_questions | 11 |
| 身份仅 get_current_user、他人 404 | 2, 13, 16 |
| Agent 不碰 Session / SSE L7 | 12, 13 |
| BFF 白名单 + 讲义 90s | 17, 18 |
| ADR D17 布局 | 20 |
| 复用 MarkdownView、仿写 Quiz | 20 |
| 导航 | 21 |
| CHANGELOG 实证 | 23 |
| 不引入新依赖 / 不注册 chat 模块 | 6, 12, 21 |

## 计划自审

- 无 TBD/TODO；常量、HTTP 码、通过分数均已写死。
- 方法名前后一致：`get_or_create_lesson` / `prepare_ask` / `CustomCourseError` / `complete_json`。
- 问答不走 `prompt_service`，避免考公人设泄漏——规格未写死文件，本计划选定独立 ASK_PROMPT，与「不改考公 prompt 语义」一致。
