# 按审查意见修订（Revise）实施计划

> **实施状态：** 已落地（CHG-027）。下文保留当时的实施计划。

> **目标：** 在 CHG-026「生成内容 AI 审查」之上，新增手动触发的「按审查意见修订」：
> 把审查结论的 `issues` 连同**当前原文**回喂给主生成模型，产出针对性修订后的新稿。
> 覆盖三类生成物：自定义课程大纲、每日讲义、按需 Day N+1。

**架构：** 新增独立 `revise` POST 端点（与 `review` / `generate` 分离）。修订走**主模型**的既有生成链路（`custom_course_llm.complete_json`，ADR D23 时钟），只把 `user_prompt` 换成「原文 + 审查意见」的修订指令；修订结果走既有 `normalize_*` 校验；修订成功即清空旧审查结论（复用 CHG-026 失效规则）。不新建表、不加依赖、不动两套时钟。

**技术栈：** FastAPI + SQLAlchemy（SQLite）+ OpenAI SDK（后端）；Next.js App Router + BFF 代理（前端）。

**规格：** `docs/specs/2026-09-16-generation-review-revision-design.md`

---

## 执行约定（每个任务都适用）

- 所有新代码含中文注释（类/方法/参数/返回值/异常），UTF-8 编码。
- 分层不越界：API 鉴权与 HTTP 语义；service 编排（持 `db` 经 repository）；prompt/SDK 在 service 之下。
- 用户身份只来自 `get_current_user` / `ensure_seeded`（AGENTS 规则 7）；他人资源 404（规则 9）。
- 验证命令均在 `backend/`（后端）或 `frontend/`（前端）目录执行；本机 npm shim 被封禁时用
  `node ./node_modules/typescript/bin/tsc --noEmit`、`node ./node_modules/next/dist/bin/next build`。
- 每个任务完成后立即勾选；不提交 git（除非用户明确要求）。

---

## 任务 1：修订指令渲染函数（纯函数 + 单测）

**文件：**
- 创建: `backend/app/services/generation_revision_prompt.py`
- 创建: `backend/tests/test_generation_revision.py`（本任务先建骨架，任务 6 补数据库部分）

- [ ] **步骤 1.1：创建 `generation_revision_prompt.py`**

```python
"""
按审查意见修订：把「当前原文 + 审查结论」渲染成主模型的修订指令（纯函数）。

与审查（generation_review_prompt）刻意分离：审查 prompt 给**第二家模型**、
产出「意见」；本模块把**意见回喂给主模型**、产出「修订后的新稿」。
两者方向相反，混在一个文件里会让人误以为审查模型能改稿。

★ 走主模型的 JSON Output（``response_format=json_object``），因此渲染产物
必须出现 "JSON" 字样并要求只输出一个 JSON 对象（CHG-024 同名约束）。
"""

from __future__ import annotations

import json


def render_revision_instruction(payload: object, review: dict) -> str:
    """
    渲染「原文 + 审查意见」的修订 user_prompt，供主模型针对性修订。

    Args:
        payload: 当前生成物原文（大纲 dict / 讲义三件套 dict / Day 的 content_json+quiz dict）。
        review: 审查结论 dict（含 ``issues`` 数组，结构见 generation_review_validation）。

    Returns:
        可直接作为 ``complete_json(system, user_prompt)`` 的 user_prompt 字符串。

    说明:
        - ``target`` / ``problem`` 为空的条目直接跳过（与 normalize_review 的丢弃判据一致）；
        - ``suggestion`` 为空时只陈述问题，不编造建议；
        - issues 全部无效时给占位行（正常情况下入口已保证非空，这里是防御）。
    """
    issues = review.get("issues") if isinstance(review, dict) else None
    lines: list[str] = []
    seq = 0
    for item in issues or []:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target") or "").strip()
        problem = str(item.get("problem") or "").strip()
        if not target or not problem:
            continue
        seq += 1
        severity = str(item.get("severity") or "medium").strip()
        category = str(item.get("category") or "").strip()
        suggestion = str(item.get("suggestion") or "").strip()
        head = f"{seq}. [{severity}" + (f"/{category}" if category else "") + f"] {target}：{problem}"
        lines.append(head + (f" → 建议：{suggestion}" if suggestion else ""))
    body = "\n".join(lines) or "（审查未给出可定位的问题）"
    original = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    return (
        "下面是已生成内容的原文（JSON）：\n\n"
        f"{original}\n\n"
        "另一家审查模型对这份内容指出了以下问题：\n\n"
        f"{body}\n\n"
        "请针对上述问题修订这份内容，并输出修订后的**完整新稿**。\n"
        "修订纪律（必须遵守）：\n"
        "1. 只修改被明确指出的问题点；未被提及的部分一律保持原样、原文照搬。\n"
        "2. 保持原 JSON 结构不变：字段名、数组长度约束（天数 / 知识点数 / 题目数）不得改变。\n"
        "3. 不要新增或删除天、知识点或小测题目（除非问题明确要求）。\n"
        "4. 只输出一个 JSON 对象（可包在 ```json 代码块中），不要输出任何解释性文字。\n"
    )
```

- [ ] **步骤 1.2：在 `test_generation_revision.py` 写纯函数单测**

测试骨架（沿用 `tests/test_generation_review.py` 的文件头模式：`BACKEND_DIR` / `sys.path` / `stdout.reconfigure`）：

```python
def test_render_revision_instruction_basic():
    """含原文 + issues 渲染 + 「JSON」字样 + 修订纪律。"""
    payload = {"title": "旧标题", "days": []}
    review = {
        "issues": [
            {"severity": "high", "category": "correctness", "target": "第 2 题",
             "problem": "答案写错", "suggestion": "改为 B"},
            {"severity": "medium", "category": "coverage", "target": "Day 3",
             "problem": "目标未覆盖", "suggestion": ""},
            {"severity": "low", "category": "clarity", "target": "", "problem": "无法定位", "suggestion": ""},
            "不是 dict 的脏条目",
        ]
    }
    text = render_revision_instruction(payload, review)
    assert "旧标题" in text                       # 原文被注入
    assert "第 2 题" in text and "答案写错" in text and "改为 B" in text
    assert "目标未覆盖" in text
    assert "→ 建议：改为 B" in text               # 有建议时给建议
    assert "无法定位" not in text                 # 缺 target 的条目被跳过
    assert "JSON" in text                         # JSON Output 前提
    assert "只修改被明确指出的问题点" in text       # 修订纪律

def test_render_revision_instruction_no_issues():
    """issues 全空 → 占位行，不抛异常。"""
    text = render_revision_instruction({"a": 1}, {"issues": []})
    assert "审查未给出可定位的问题" in text
```

- [ ] **步骤 1.3：运行验证**

```bash
cd backend && python tests/test_generation_revision.py
```
预期：纯函数部分全部 PASS（骨架中数据库部分先留空或 SKIP）。

---

## 任务 2：大纲修订（service + API）

**文件：**
- 修改: `backend/app/services/custom_course_service.py`（`_generate_outline` 加可选参数；新增 `revise_outline`）
- 修改: `backend/app/api/custom_courses.py`（新增 `POST /{course_id}/revise-outline`）

- [ ] **步骤 2.1：`_generate_outline` 支持自定义 user_prompt**

`_generate_outline`（现约 119-148 行）签名追加一个参数，`_complete_outline_json` 的调用点改用它：

```python
    def _generate_outline(
        self,
        *,
        topic: str,
        level: str | None,
        target_days: int | None,
        daily_minutes: int | None,
        description: str,
        learner_identity: str,
        source_mode: str,
        material_blocks: list[str],
        user_prompt: str | None = None,   # 新增：缺省用 topic；修订时传修订指令
    ) -> tuple[dict, dict]:
        ...
        raw = self._complete_outline_json(system, user_prompt or topic)
```

- [ ] **步骤 2.2：新增 `revise_outline`（放在 `regenerate_outline` 之后）**

```python
    def revise_outline(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """
        按审查意见修订草稿大纲（仅 draft，且必须已审查出问题）。

        与 ``regenerate_outline``（从零重写）的区别：把当前大纲原文与审查
        ``issues`` 一起回喂主模型，让它**只改被指出的点**。

        Raises:
            CustomCourseError: 404 非本人；409 非 draft；400 未审查或无 issues。
        """
        course = self._require_course(db, user_id, course_id)
        if course.status != STATUS_DRAFT:
            raise conflict("课程已确认，不能修订大纲")
        review = course.outline_ai_review or {}
        if not (review.get("issues") or []):
            raise CustomCourseError("请先审查大纲，再按审查意见修订", status_code=400)

        repo = CustomCourseRepository(db)
        materials = repo.list_materials(user_id, course_id)
        raw, outline = self._generate_outline(
            topic=course.topic,
            level=course.level,
            target_days=course.target_days,
            daily_minutes=course.daily_minutes,
            description=course.description or "",
            learner_identity=course.learner_identity or "",
            source_mode=course.source_mode,
            material_blocks=self._material_blocks(materials),
            user_prompt=render_revision_instruction(course.outline or {}, review),
        )

        course.title = outline["title"]
        course.outline = outline
        course.assumptions = outline.get("assumptions") or []
        course.follow_up_question = outline.get("follow_up_question") or ""
        course.raw_outline_llm = json.dumps(raw, ensure_ascii=False)
        # 内容被重写 → 旧审查结论立即失效（CHG-026 失效规则，同 regenerate_outline）
        course.outline_ai_review = {}
        course.outline_ai_reviewed_at = None
        course.outline_ai_review_model = ""
        repo.save_course(course)
        return course
```

顶部 import 增加：

```python
from app.services.generation_revision_prompt import render_revision_instruction
```

- [ ] **步骤 2.3：API 路由（`custom_courses.py`，放在 `regenerate_outline` 路由之后）**

```python
@router.post("/{course_id}/revise-outline")
def revise_outline(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """按审查意见修订草稿大纲（仅 draft 且已审出问题）。LLM 失败保留旧大纲。"""
    try:
        custom_course_service.revise_outline(db, user.id, course_id)
        return custom_course_service.get_detail(db, user.id, course_id)
    except CustomCourseError as e:
        _raise(e)
```

- [ ] **步骤 2.4：验证**

```bash
cd backend && python -c "from app.main import app; print('import ok')"
```
预期：输出 `import ok`（路由注册无冲突、无循环导入）。

---

## 任务 3：讲义修订（service 重构 + API）

**文件：**
- 修改: `backend/app/services/custom_course_service.py`（抽取 `_render_lesson_prompt`；新增 `revise_lesson`）
- 修改: `backend/app/api/custom_courses.py`（新增 `POST /{course_id}/lessons/{day}/revise`）

- [ ] **步骤 3.1：抽取讲义 system prompt 构造为私有方法**

把 `get_or_create_lesson` 中「lessons/item/day_title/objectives/prev_title/next_title → 检索 → excerpts → render(LESSON_PROMPT)」这段（现约 528-560 行）抽为：

```python
    def _render_lesson_prompt(self, db: Session, course: CustomCourse, day: int) -> str:
        """
        构造讲义生成的系统 prompt（当日大纲定位 + 检索资料节选）。

        供 ``get_or_create_lesson``（正常生成）与 ``revise_lesson``（按意见修订）共用，
        两者只是 user_prompt 不同。
        """
        lessons = (course.outline or {}).get("days") or []
        item = next((d for d in lessons if d.get("day") == day), {})
        day_title = item.get("title", "")
        objectives = item.get("objectives") or []
        prev_title = next((d.get("title", "") for d in lessons if d.get("day") == day - 1), "")
        next_title = next((d.get("title", "") for d in lessons if d.get("day") == day + 1), "")

        query = f"{day_title} {' '.join(str(o) for o in objectives)}".strip()
        hits = custom_course_retriever.search(
            db, query, course.user_id, course.id, top_k=5, sections=("material",)
        )
        excerpts = self._join_blocks([h["content"] for h in hits], LESSON_MATERIAL_BUDGET) or "（无资料）"

        return render(
            LESSON_PROMPT,
            {
                "day": day,
                "day_title": day_title,
                "objectives": "；".join(str(o) for o in objectives) or "（无）",
                "prev_title": prev_title or "（无）",
                "next_title": next_title or "（无）",
                "course_topic": course.topic or "（无）",
                "course_description": course.description or "（未提供）",
                "learner_identity": course.learner_identity or "（未提供）",
                "source_mode": course.source_mode,
                "material_excerpts": excerpts,
            },
        )
```

`get_or_create_lesson` 原位置改为 `system = self._render_lesson_prompt(db, course, day)`，**行为零变化**（本步完成后先跑 `python tests/test_custom_course_progression.py` 与 `python tests/test_lesson_service.py` 确认仍绿）。

- [ ] **步骤 3.2：新增 `revise_lesson`（放在 `_is_stale` 之前）**

```python
    def revise_lesson(self, db: Session, user_id: str, course_id: int, day: int) -> dict:
        """
        按审查意见修订某天已就绪的讲义（同步重写，含小测）。

        与 ``get_or_create_lesson`` 的区别：``ready`` 不直接返回，而是把当前
        讲义原文与审查 ``issues`` 回喂主模型强制重写。

        修订成功后：
        - 清空 ``ai_review`` 三列（内容重写 → 旧结论失效）；
        - **重置该天小测进度**（quiz_taken/passed/score/answers 清空、studied_at 保留）：
          题目已变，旧成绩对新题无意义；
        - 重建讲义 chunk 并失效检索桶。

        修订失败（LLM / 校验）**不落库**，旧稿原样保留。

        Raises:
            CustomCourseError: 404 非本人/越界/无讲义行；409 非 ready；400 未审查；502 LLM 失败。
        """
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_DRAFT:
            raise conflict("请先确认大纲")
        total = int((course.outline or {}).get("total_days") or 0)
        if not (1 <= day <= total):
            raise not_found()

        repo = CustomCourseRepository(db)
        derived = derive_progress(
            course.outline or {}, repo.list_progress(user_id, course_id), course.status
        )
        if day > derived["current_day"]:
            raise not_found()

        row = repo.get_lesson(user_id, course_id, day)
        if row is None:
            raise not_found()
        if row.status != LESSON_READY:
            raise conflict(
                f"讲义当前状态为 {row.status}，只有已就绪的讲义可以修订", code="not_ready"
            )
        review = row.ai_review or {}
        if not (review.get("issues") or []):
            raise CustomCourseError("请先审查讲义，再按审查意见修订", status_code=400)

        # 修订指令：讲义三件套（与审查指纹覆盖范围一致，含小测答案）
        payload = {
            "lesson_markdown": row.lesson_markdown or "",
            "knowledge_points": list(row.knowledge_points or []),
            "quiz": list(row.quiz or []),
        }
        system = self._render_lesson_prompt(db, course, day)
        user_prompt = render_revision_instruction(payload, review)

        try:
            raw = custom_course_llm.complete_json(system, user_prompt, temperature=0.3)
            normalized = normalize_lesson(raw)
        except Exception as e:  # noqa: BLE001
            # 失败不落库：旧稿保留，用户可重试
            if isinstance(e, CustomCourseError):
                raise
            logger.exception("讲义按审查意见修订失败: %s", e)
            raise llm_failed(str(e))

        row.lesson_markdown = normalized["lesson_markdown"]
        row.knowledge_points = normalized["knowledge_points"]
        row.quiz = normalized["quiz"]
        row.raw_llm_output = json.dumps(raw, ensure_ascii=False)
        row.error_message = ""
        self._clear_lesson_ai_review(row)
        repo.save_lesson(row)

        # 题目已变 → 重置该天小测记录（upsert 只更新传入字段，studied_at 自动保留）
        prev = repo.get_progress_day(user_id, course_id, day)
        if prev is not None:
            repo.upsert_progress(
                {
                    "user_id": user_id,
                    "course_id": course_id,
                    "day": day,
                    "quiz_score": None,
                    "quiz_total": QUIZ_TOTAL,
                    "quiz_taken": False,
                    "passed": False,
                    "answers": [],
                }
            )

        # 重建讲义 chunk 并失效检索桶（口径同 get_or_create_lesson 的写回段）
        chunk_rows = [
            CustomCourseChunk(
                course_id=course_id,
                user_id=user_id,
                origin=b["origin"],
                day=b["day"],
                section_type=b["section_type"],
                seq=b["seq"],
                title=b["title"],
                content=b["content"],
                anchor=b["anchor"],
                char_count=len(b["content"]),
            )
            for b in chunk_lesson(day, row.lesson_markdown, row.quiz)
        ]
        repo.upsert_chunks(user_id, course_id, chunk_rows)
        custom_course_retriever.invalidate(user_id, course_id)
        return self._lesson_view(course, row)
```

- [ ] **步骤 3.3：API 路由（`custom_courses.py`，放在 `get_lesson_ai_review` 路由之后）**

```python
@router.post("/{course_id}/lessons/{day}/revise")
def revise_lesson(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """按审查意见修订某天讲义（须已就绪且已审出问题）。同步重写，可能耗时 10–40s。"""
    try:
        return custom_course_service.revise_lesson(db, user.id, course_id, day)
    except CustomCourseError as e:
        _raise(e)
```

- [ ] **步骤 3.4：验证**

```bash
cd backend && python tests/test_lesson_service.py && python tests/test_custom_course_progression.py
```
预期：既有回归全部通过（重构零行为变化）。

---

## 任务 4：Day N+1 修订（service + API）

**文件：**
- 修改: `backend/app/services/ai_learning_service.py`（`_call_llm_and_store` 加修订注入；新增 `revise_day_content`）
- 修改: `backend/app/api/ai_learning.py`（新增 `POST /day-content/{day}/revise`）

- [ ] **步骤 4.1：`_call_llm_and_store` 支持修订指令**

签名与 user_prompt 段改为：

```python
    def _call_llm_and_store(
        self, db: Session, user_id: str, day: int, revision: dict | None = None
    ) -> str:
        """……（原 docstring 保留，追加 revision 参数说明）

        Args:
            revision: 修订上下文 ``{"payload": 原文, "review": 审查结论}``；
                非 None 时 user_prompt 换成修订指令（按审查意见修订路径）。
        """
        repo = AiLearningRepository(db)
        if revision is not None:
            user_prompt = render_revision_instruction(revision["payload"], revision["review"])
        else:
            user_prompt = f"请生成第 {day} 天的课程内容。"
        try:
            raw = complete_json(
                self._render_day_prompt(db, user_id, day),
                user_prompt,
                temperature=0.3,
            )
        ...
```

顶部 import 增加 `from app.services.generation_revision_prompt import render_revision_instruction`。

- [ ] **步骤 4.2：新增 `revise_day_content`（放在 `generate_day_content` 之后）**

```python
    def revise_day_content(self, db: Session, user_id: str, day: int) -> dict:
        """
        按审查意见修订某天的按需生成内容（``pending_review`` / ``active``）。

        复用 ``generate_day_content`` 的门控与状态机（撤物化 → restart → 重新生成），
        区别仅在 user_prompt 注入「原文 + 审查意见」，且必须已审出问题。

        失败恢复：``restart_generated`` 已清空旧稿，修订失败时用**内存中留存的
        原稿**恢复（状态回到 ``pending_review``），避免「修订失败把待审稿弄丢」。
        已生效（active）的 Day 失败后需重新「确认生效」（物化卡已撤下）。

        Raises:
            GenerationError: 404 无记录；409 状态不符 / 非当前待学天；400 未审查。
        """
        repo = AiLearningRepository(db)
        row = repo.get_generated_day(user_id, day)
        if row is None:
            raise GenerationError("该 Day 没有生成记录", status_code=404)
        if row.status not in (STATUS_PENDING_REVIEW, STATUS_ACTIVE):
            raise GenerationError(
                f"该 Day 当前状态为 {row.status}，只有待审或已生效的内容可以修订",
                status_code=409,
                code="not_ready",
            )
        review = row.ai_review or {}
        if not (review.get("issues") or []):
            raise GenerationError("请先审查该 Day 内容，再按审查意见修订", status_code=400)

        # 门控同 generate_day_content：只允许修订当前待学的那一天
        max_unlocked, current_day = self.derive_unlock(db, user_id)
        if max_unlocked < 1 or day != current_day or day > TOTAL_DAYS:
            raise GenerationError(
                "只能修订当前待学的 Day", status_code=409, code="day_locked"
            )

        # ★ 先在内存留存原稿（restart_generated 会清空 content_json / quiz / raw）
        saved_payload = {
            "content_json": row.content_json or {},
            "quiz": list(row.quiz or []),
        }
        saved_raw = row.raw_llm_output or ""

        # 撤下已物化内容（active 时），避免「旧内容可学」与「新稿待审」并存
        if repo.delete_generated_chunks(user_id, day):
            retriever.invalidate(user_id)

        # 重置为 generating（清 ai_* 三列，不动人工 reviewed_at）
        repo.restart_generated(user_id, day)

        status = self._call_llm_and_store(
            db, user_id, day, revision={"payload": saved_payload, "review": review}
        )
        if status == STATUS_FAILED:
            # 修订失败：恢复原稿到待审（内容未变，但旧结论已清，需重新审查）
            repo.save_generated_content(
                user_id,
                day,
                content_json=saved_payload["content_json"],
                quiz=saved_payload["quiz"],
                raw_llm_output=saved_raw,
            )
            logger.info("用户 %s 修订 Day %s 失败，已恢复原稿待审", user_id, day)
            return {"day": day, "status": STATUS_PENDING_REVIEW, "revised": False}
        return {"day": day, "status": status, "revised": True}
```

（`GenerationError` / `STATUS_*` / `retriever` / `TOTAL_DAYS` 均为该模块既有名字，无需新增 import。）

- [ ] **步骤 4.3：API 路由（`ai_learning.py`，放在 `review_day_content` 路由之后）**

```python
@router.post("/day-content/{day}/revise", response_model=GenerationActionResponse)
async def revise_day_content(
    day: int = Path(..., ge=1, le=25, description="目标 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> GenerationActionResponse:
    """
    按审查意见修订某天的生成内容（主模型重写，生成级耗时）。

    - 仅 ``pending_review`` / ``active`` 且已审出问题可修订；否则 409 / 400。
    - 门控同 ``/generate``：只允许修订当前待学的 Day。
    - 修订成功清空旧审查结论；失败恢复原稿到待审。
    """
    try:
        result = ai_learning_service.revise_day_content(db, user.id, day)
    except GenerationError as e:
        detail: object = e.message
        if e.code:
            detail = {"code": e.code, "message": e.message}
        raise HTTPException(status_code=e.status_code, detail=detail) from e
    except Exception as e:  # noqa: BLE001
        logger.exception("修订课程内容失败: %s", e)
        raise HTTPException(status_code=500, detail="修订失败，请稍后重试")
    return GenerationActionResponse(**result)
```

（`GenerationActionResponse` / `GenerationError` / `ensure_seeded` 为该文件既有 import，若 `GenerationError` 未导入则补到既有 `from app.services.ai_learning_service import ...` 行。）

- [ ] **步骤 4.4：验证**

```bash
cd backend && python tests/test_generated_day_flow.py && python tests/test_generated_day_validate.py
```
预期：既有回归全部通过。

---

## 任务 5：后端回归测试与端到端验证脚本

**文件：**
- 修改: `backend/tests/test_generation_revision.py`（任务 1 骨架上补全）
- 创建: `backend/tests/verify_generation_revision_api.py`

- [ ] **步骤 5.1：补全 `test_generation_revision.py` 的数据库副本部分**

沿用 `tests/test_generation_review.py` 的全套模式（复制 `exam_agent.db` 到临时目录、`APP_ENV=production`、stub 掉 LLM）。桩的注入点：

- 大纲 / 讲义修订走 `custom_course_llm.complete_json` → 用 `monkeypatch` 式替换
  `custom_course_llm.complete_json`（`custom_course_service` 经模块属性调用，替换模块属性即生效）；
- Day 修订走 `ai_learning_service` 模块级导入的 `complete_json` → 替换 `ai_learning_service.complete_json`。

桩函数签名 `def fake_complete_json(system, user_prompt, temperature=0.3, retries=1)`，
返回**可过校验的修改版 JSON**（大纲：正常 `normalize_outline` 可过的 dict；
讲义：`normalize_lesson` 可过的 dict；Day：`normalize_generated_day` 可过的 dict），
并断言 `user_prompt` 含 "JSON" 与审查 issue 的 target 文本。

必须覆盖的用例：

1. **大纲**：draft + 无审查结论 → 400；draft + 已写入 `outline_ai_review`（含 issues）→ 修订后 outline 更新、`outline_ai_review*` 三列清空；`status=active` → 409。
2. **讲义**：造 ready 讲义行 + `ai_review` 含 issues + 进度行（quiz_taken=True, passed=True, quiz_score=2）→ 修订后讲义三字段更新、`ai_review*` 清空、进度行 `quiz_taken=False / passed=False / quiz_score=None / answers=[]` 且 **`studied_at` 不变**；`status=generating` 的讲义 → 409；无审查结论 → 400。
3. **讲义失败保留旧稿**：桩抛异常 → 抛 `CustomCourseError`(502)，行内容与修订前一致。
4. **Day（pending_review）**：写入 content_json/quiz + `ai_review` 含 issues → 修订后 content 更新、status=`pending_review`、`ai_review` 为空、人工 `reviewed_at` **不变**。
5. **Day（active）**：先物化 chunk → 修订后旧 chunk 被撤下、status=`pending_review`。
6. **Day 失败恢复**：桩抛异常 → 最终 status=`pending_review` 且 content_json/quiz 与修订前一致。
7. **Day 门控**：`day != current_day` → 409；无记录 → 404；无审查结论 → 400。

- [ ] **步骤 5.2：创建 `verify_generation_revision_api.py`**

参照 `tests/verify_generation_review_api.py` 的骨架（TestClient + 临时数据库副本 + monkeypatch LLM，
**不调真实模型**），覆盖 HTTP 层：

- `POST /api/custom-courses/{id}/revise-outline`：200（修订后 detail 的 `outline_ai_review` 为空）；400（未审查）；409（非 draft）；404（他人课程）。
- `POST /api/custom-courses/{id}/lessons/{day}/revise`：200（返回学习视图 quiz 无 answer）；404（无讲义行）；409（非 ready）。
- `POST /api/ai-learning/day-content/{day}/revise`：200（`status=pending_review`）；404（无记录）；400（未审查）。

- [ ] **步骤 5.3：运行全部验证**

```bash
cd backend && python tests/test_generation_revision.py && python tests/verify_generation_revision_api.py
python tests/test_generation_review.py && python tests/test_user_isolation.py && python tests/test_generated_day_isolation.py
```
预期：全部 PASS（旧审查 / 隔离回归不受影响）。

---

## 任务 6：前端面板与服务层

**文件：**
- 修改: `frontend/components/generation-review/GenerationReviewPanel.tsx`
- 修改: `frontend/services/customCourseService.ts`
- 修改: `frontend/services/aiLearningService.ts`
- 修改: `frontend/app/api/proxy/[...path]/route.ts`

- [ ] **步骤 6.1：`GenerationReviewPanel` 增加修订入口**

新增 props：`onRevise?: () => void | Promise<void>`、`revising?: boolean`、`reviseError?: string | null`。
组件内计算：

```tsx
  /** 有可执行的修订入口：已审查且（fail 或存在 high 问题）才渲染修订按钮 */
  const canRevise =
    reviewed && !!onRevise && (verdict === "fail" || issues.some((i) => i.severity === "high"));
```

在「AI 审查」按钮旁渲染修订按钮（`canRevise` 为真时）：

```tsx
        {canRevise && (
          <button
            onClick={() => void onRevise?.()}
            disabled={revising || loading}
            className="text-xs px-3 py-1.5 rounded-lg border border-amber-400 text-amber-700 hover:bg-amber-50 disabled:opacity-50"
            title="把当前内容与审查意见发回生成模型，只针对被指出的问题重写"
          >
            {revising ? "修订中…" : "按审查意见修订"}
          </button>
        )}
```

在 `error` 提示块之后加修订错误块（结构同 error 块，文案前缀「修订失败」）：

```tsx
      {reviseError && (
        <div className="text-xs bg-red-50 border border-red-200 text-red-600 rounded-lg px-3 py-2">
          <span>❌ {reviseError}（可重试）</span>
        </div>
      )}
```

在 `reviewed` 区块末尾（「结论仅供参考」一行之前）加说明：

```tsx
          {canRevise && (
            <p className="text-[11px] text-gray-500">
              「按审查意见修订」会把当前内容与问题清单发回**生成模型**重写（不是审查模型）；
              修订后本清单会被清空，请重新审查确认。
            </p>
          )}
```

- [ ] **步骤 6.2：`customCourseService.ts` 增加两个方法**

在文件审查区之后追加：

```ts
/**
 * 修订调用的超时上限（毫秒）。
 *
 * 修订是**主模型的完整生成调用**（与「重新生成大纲 / 讲义」同级），
 * 必须与 BFF 的 `REVISE_TIMEOUT_MS`（route.ts）同值；不用审查的 300s 语义混淆，
 * 但数值上同为 300s（覆盖 2×120s read + 重试 + 网络余量）。
 */
const REVISE_TIMEOUT_MS = 300_000;

/** 按审查意见修订草稿大纲（仅 draft 且已审出问题；成功后旧结论清空） */
export async function reviseOutline(id: number): Promise<CustomCourseDetail> {
  return requestJson<CustomCourseDetail>(`custom-courses/${id}/revise-outline`, {
    method: "POST",
    fallbackMessage: "按审查意见修订大纲失败",
    timeoutMs: REVISE_TIMEOUT_MS,
  });
}

/** 按审查意见修订某天讲义（须已就绪且已审出问题；成功后该天小测需重做） */
export async function reviseLesson(id: number, day: number): Promise<CourseLesson> {
  return requestJson<CourseLesson>(`custom-courses/${id}/lessons/${day}/revise`, {
    method: "POST",
    fallbackMessage: "按审查意见修订讲义失败",
    timeoutMs: REVISE_TIMEOUT_MS,
  });
}
```

- [ ] **步骤 6.3：`aiLearningService.ts` 增加修订方法**

```ts
/**
 * 按审查意见修订某天生成内容（主模型重写；仅 pending_review / active 且已审出问题）。
 *
 * 修订是生成级调用（同 `generateDayContent`），复用 `GENERATE_TIMEOUT_MS`。
 * 成功后旧审查结论清空、内容回到待审（active 修订会先撤下已物化内容）。
 */
export async function reviseDayContent(
  day: number,
): Promise<GenerationActionResponse> {
  return requestJson<GenerationActionResponse>(
    `ai-learning/day-content/${day}/revise`,
    {
      method: "POST",
      fallbackMessage: "按审查意见修订失败",
      timeoutMs: GENERATE_TIMEOUT_MS,
    },
  );
}
```

- [ ] **步骤 6.4：BFF 超时白名单（`route.ts`）**

在 `isGenerationReviewPost` 之后新增（写法对齐，精确匹配）：

```ts
/**
 * 判断是否为「按审查意见修订」的三个 POST。
 *
 * 修订是主模型的完整生成调用（同「重新生成」量级），走生成级超时。
 * ★ 必须**精确**匹配三条路径，禁止 includes/startsWith（同 isGenerationReviewPost 的理由）。
 */
function isGenerationRevisePost(method: string, segments: string[]): boolean {
  if (method !== "POST") return false;
  // /custom-courses/{id}/revise-outline
  if (segments[0] === "custom-courses" && segments[2] === "revise-outline") {
    return true;
  }
  // /custom-courses/{id}/lessons/{day}/revise
  if (
    segments[0] === "custom-courses" &&
    segments[2] === "lessons" &&
    segments[4] === "revise"
  ) {
    return true;
  }
  // /ai-learning/day-content/{day}/revise
  if (
    segments[0] === "ai-learning" &&
    segments[1] === "day-content" &&
    segments[3] === "revise"
  ) {
    return true;
  }
  return false;
}
```

顶部常量（`REVIEW_TIMEOUT_MS` 旁）：

```ts
/**
 * 按审查意见修订（主模型完整生成）的超时上限（毫秒）。
 * 与前端 services 的 REVISE_TIMEOUT_MS / GENERATE_TIMEOUT_MS 同值（300s）。
 */
const REVISE_TIMEOUT_MS = 300_000;
```

`handle` 内（`isReviewPost` 旁）：

```ts
  const isRevisePost = isGenerationRevisePost(method, segments);
```

`signal` 三元链改为：

```ts
      signal: isRevisePost
        ? AbortSignal.timeout(REVISE_TIMEOUT_MS)
        : isReviewPost
          ? AbortSignal.timeout(REVIEW_TIMEOUT_MS)
          : isLessonGet
            ? AbortSignal.timeout(90_000)
            : undefined,
```

- [ ] **步骤 6.5：验证**

```bash
cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
```
预期：无类型错误。

---

## 任务 7：三个宿主组件接入修订按钮

**文件：**
- 修改: `frontend/components/custom-course/DraftOutline.tsx`
- 修改: `frontend/components/custom-course/CourseBoard.tsx`
- 修改: `frontend/components/ai-learning/DayGenerationPanel.tsx`

- [ ] **步骤 7.1：`DraftOutline.tsx`（大纲）**

1. import 增加 `reviseOutline`。
2. 新增状态与处理器（对齐 `handleReview` 的写法）：

```tsx
  const [reviseBusy, setReviseBusy] = useState(false);
  const [reviseError, setReviseError] = useState<string | null>(null);

  /** 按审查意见修订大纲：成功后旧审查清单清空，必须重拉详情。 */
  const handleRevise = async () => {
    setReviseBusy(true);
    setReviseError(null);
    try {
      await reviseOutline(detail.id);
      await onChanged();
    } catch (err) {
      setReviseError(err instanceof Error ? err.message : "修订失败");
    } finally {
      setReviseBusy(false);
    }
  };
```

3. `<GenerationReviewPanel>` 增加三个 props：`onRevise={handleRevise}`、`revising={reviseBusy}`、`reviseError={reviseError}`；`failHint` 改为
   `"可直接按审查意见修订，或重新生成大纲后再确认开课。"`。

- [ ] **步骤 7.2：`CourseBoard.tsx`（讲义质检区）**

1. import 增加 `reviseLesson`。
2. `LessonReviewSection` 的 props 增加 `onChanged?: () => void | Promise<void>`（讲义被重写后宿主需刷新讲义/小测面板）；新增状态与处理器（对齐 `handleReview`）：

```tsx
  const [reviseBusy, setReviseBusy] = useState(false);
  const [reviseError, setReviseError] = useState<string | null>(null);

  /** 按审查意见修订讲义：成功后重拉审查结论，并通知宿主刷新讲义与小测。 */
  const handleRevise = async () => {
    setReviseBusy(true);
    setReviseError(null);
    try {
      await reviseLesson(courseId, day);
      await load(true);
      await onChanged?.();
    } catch (err) {
      setReviseError(err instanceof Error ? err.message : "修订失败");
    } finally {
      setReviseBusy(false);
    }
  };
```

3. `<GenerationReviewPanel>` 增加 `onRevise={handleRevise}`、`revising={reviseBusy}`、`reviseError={reviseError}`；`failHint` 改为
   `"可按审查意见修订（会重写讲义并重置该天小测），或人工核对后再作答。"`。
4. `CourseBoard` 组件内加刷新键并下传：

```tsx
  /** 讲义被修订重写后自增，强制重挂 LessonPanel / QuizPanel 拉新内容 */
  const [contentRev, setContentRev] = useState(0);
```

`main` 区渲染处：给 `<LessonPanel ...>` 与 `<QuizPanel ...>` 加 `key={contentRev}`，
并把 `onChanged={async () => { await load(); setContentRev((n) => n + 1); }}` 传给 `<LessonReviewSection>`。

- [ ] **步骤 7.3：`DayGenerationPanel.tsx`（Day N+1）**

1. import 增加 `reviseDayContent`（自 `@/services/aiLearningService`）。
2. 仿照文件内 `handleGenerate` / `handleAiReview` 的既有模式新增：

```tsx
  const [reviseBusy, setReviseBusy] = useState(false);
  const [reviseError, setReviseError] = useState<string | null>(null);

  /** 按审查意见修订：走主模型重写，成功后状态回 pending_review、旧审查结论清空。 */
  const handleRevise = async () => {
    setReviseBusy(true);
    setReviseError(null);
    try {
      await reviseDayContent(day);
      // 与 handleGenerate 相同的刷新路径：重拉生成状态与内容视图
      await onStatusChange?.();   // ★ 用该组件实际的状态刷新回调名（见 handleGenerate 内的刷新调用）
    } catch (err) {
      setReviseError(err instanceof Error ? err.message : "修订失败");
    } finally {
      setReviseBusy(false);
    }
  };
```

> ★ 实现时先读 `DayGenerationPanel.tsx` 顶部（1-240 行）确认 `handleGenerate` 成功后的刷新调用
> （组件的刷新回调/加载函数名以实际代码为准），`handleRevise` 复用**同一个**刷新路径；上面的
> `onStatusChange` 只是示意。

3. `<GenerationReviewPanel>` 增加 `onRevise={handleRevise}`、`revising={reviseBusy}`、`reviseError={reviseError}`；`failHint` 改为
   `"可按审查意见修订，或重新生成后再确认生效。"`。

- [ ] **步骤 7.4：验证**

```bash
cd frontend && node ./node_modules/typescript/bin/tsc --noEmit && node ./node_modules/next/dist/bin/next build
```
预期：tsc 无错误、build 成功。

---

## 任务 8：登记 CHANGELOG（CHG-027）

**文件：**
- 修改: `CHANGELOG.md`

- [ ] **步骤 8.1：登记 CHG-027**

按 `CHANGELOG.md` 第六节模板新增条目：新增 3 个 revise 端点（API 契约变更）、
新文件 `generation_revision_prompt.py`、讲义修订重置该天小测的行为说明、
前端三处按钮接入；附**可复现的验证命令与实际输出**（任务 5.3 与 7.4 的命令及结果摘要）。
同时更新第二节「当前状态」的模块能力描述（审查→可修订闭环）。

- [ ] **步骤 8.2：手工冒烟（可选，需启动前后端与已配置 REVIEW_LLM_*）**

1. 新建课程 → 审查大纲（出现 issues）→ 点「按审查意见修订」→ 大纲更新、清单消失。
2. 开课 → 进 Day 1 → 审查讲义 → 修订 → 讲义更新、该天小测显示需重做、清单消失。
3. `/ai-learning` 生成 Day N+1 → 审查 → 修订 → 回到待审、清单消失 → 重新审查 → 确认生效。

---

## 自审记录（已对照规格逐节核对）

- 规格 §3（修订指令）→ 任务 1；§4.1（大纲）→ 任务 2；§4.2（讲义 + 重置小测）→ 任务 3；§4.3（Day + 失败恢复）→ 任务 4；§6（API 契约与错误码）→ 任务 2.3 / 3.3 / 4.3；§7（前端按钮 + 超时）→ 任务 6、7；§10（验证）→ 任务 5、6.5、7.4、8；§12（CHG-027）→ 任务 8。
- 规格中「Day N+1 修订沿用 day == current_day 门控」「讲义修订重置小测」「先审前置 400」三个已确认决策分别落在任务 4.2 / 3.2 / 各 revise 入口。
- 与规格的一处细化：Day 修订失败时原稿已因 `restart_generated` 清空，任务 4.2 用内存留存的原稿恢复到 `pending_review`（spec §8「旧稿保留」的可执行实现），active Day 失败后需重新「确认生效」——已在 docstring 写明。
- 占位符扫描：任务 7.3 的 `onStatusChange` 是「以实际代码为准」的显式指示，非占位符（组件刷新回调名必须读源码确认，写死反而误导）。
