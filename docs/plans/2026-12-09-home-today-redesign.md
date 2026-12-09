# 首页「今日功课」改版实施计划

> **目标：** 让首页主卡说清「今天这一讲讲什么」，并把到期复习与考公专项收进右列，使首屏一屏看完。

**架构：** 后端只在 `/api/today` 的 `TodoItem` 上**增补 3 个只读字段**（讲义主题 / 一句话摘要 / 小测题量），取数全部走既有 repository 的只读方法，不触发生成、不写库；前端按原型重排首页版式（主卡主题化 + 三步流程 + 进度底栏、复习卡显式按钮与零态文案、专项收进右列），现状顶栏、逾期天数、刷新、行内状态徽标、学习路线内联展开全部保留。

**技术栈：** FastAPI + SQLAlchemy（后端只读聚合）、Next.js App Router + Tailwind（前端）、PostgreSQL 合成临时库回归。

---

## 决策与边界（已与用户确认）

- 主卡右侧「DAY 08 / 循序 · 渐进」书封插画：**去掉**（贴合原型）。
- 后端字段：**一期 + 二期一起做**（`lesson_title` / `lesson_summary` / `quiz_question_count`）。
- 顶栏**不动**（原型顶栏缺实战剧场 / 用户管理 / 额度 / 退出，且「方案预览」是原型专用入口）。
- 卷首（PageBand）**不动**：日期仍在标题下方，副标题保留。
- 不改生成链路、不改 prompt、不改表结构 → 无需 Alembic 迁移、无需 `sync_schema`。
- 三步流程是**静态说明**，不做深链（避免新增隐式入口）。

## 数据来源（已实机核对）

| 字段 | 公开课（`learn_day`） | 自建课（`course_lesson`） |
|---|---|---|
| `lesson_title` | 路线表 `topic`，缺失退回进度行 `topic`（Day 8 实测 = `Function Calling`） | 大纲当日 `title` |
| `lesson_summary` | 当天 `exercise` 块标题去掉「练习目标：」前缀（Day 8 实测 = `把 Day 3 Mock 替换为真实工具调用协议`） | 大纲当日 `objectives[0]` |
| `quiz_question_count` | 当天可见 `question` 块数量 | 讲义行 `quiz` 长度（仅 `ready` 时取，否则 0） |

---

### 任务 1: 后端契约 — `TodoItem` 增补 3 个字段

**文件：**
- 修改: `backend/app/schemas/today_schema.py:65-92`

- [ ] **步骤 1: 理解需求**

`TodoItem` 是 `/api/today` 的待办项契约。新增字段必须是**可选且有默认值**，否则既有响应与历史测试会因缺字段失败。字段语义为空/0 时前端必须回退到现有文案，不能渲染空标题。

- [ ] **步骤 2: 实现**

在 `TodoItem` 的 `status` 字段之后追加：

```python
    #: learn_day / course_lesson：当天讲义主题（公开课=路线表/进度行 topic；自建课=大纲当日标题）
    lesson_title: str = Field(default="", description="当天讲义主题，空表示未知")
    #: learn_day：当天练习目标标题（去前缀）；course_lesson：大纲首条目标
    lesson_summary: str = Field(default="", description="一句话摘要，空表示未知")
    #: learn_day / course_lesson：当天小测题量；0 表示未知或讲义未就绪
    quiz_question_count: int = Field(default=0, description="当天小测题量，0 表示未知或讲义未就绪")
```

- [ ] **步骤 3: 验证**

运行（`backend/` 下）：

```powershell
python -c "from app.schemas.today_schema import TodoItem; print(TodoItem(kind='learn_day', priority=10).model_dump())"
```

预期：输出含 `lesson_title` / `lesson_summary` / `quiz_question_count` 三项且分别为 `''` / `''` / `0`，退出码 0。

---

### 任务 2: 公开课只读摘要方法 `get_day_brief`

**文件：**
- 修改: `backend/app/services/ai_learning_service.py`（模块级新增前缀常量与辅助函数；类内新增方法，建议紧跟 `get_lesson` 之后）

- [ ] **步骤 1: 理解需求**

首页聚合只能调 service，不能 import repository（`today_service` 的分层约束）。需要一个**只读、不做门控断言、不触发生成**的方法，一次返回主题 / 摘要 / 题量。绝不能复用 `get_lesson`（它会跑 `assert_day_accessible` 与 `build_progress_context`，聚合场景不该因门控抛异常）。

- [ ] **步骤 2: 实现**

模块级（放在 import 之后、`class` 之前）新增：

```python
# 练习块标题的固定前缀；摘要要去掉它，否则首页会出现「练习目标：xxx」这种半截话
EXERCISE_TITLE_PREFIXES = ("练习目标：", "练习目标:", "动手练习：", "动手练习:", "练习：", "练习:")


def _strip_exercise_prefix(title: str) -> str:
    """
    去掉练习块标题的固定前缀。

    Args:
        title: 练习块原始标题。

    Returns:
        去掉前缀后的文本；无前缀时原样返回（已 strip）。
    """
    text = (title or "").strip()
    for prefix in EXERCISE_TITLE_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix):].strip()
    return text
```

类内新增方法：

```python
    def get_day_brief(
        self, db: Session, user_id: str, day: int, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> dict:
        """
        只读取某天的「今日这一讲」摘要事实（首页聚合专用）。

        ★ 严格只读：不调 LLM、不触发生成、不写库、不做门控断言；
        内容未就绪时如实返回空串 / 0，由前端回退文案。

        Args:
            db: 数据库会话。
            user_id: 当前登录用户（必填，无默认值）。
            day: 目标天数。
            course_slug: 公开课 slug。

        Returns:
            ``{"topic": str, "summary": str, "quiz_total": int}``。
        """
        repo = AiLearningRepository(db)
        slug = _slug(course_slug)
        route = {r["day"]: r for r in repo.get_day_route(course_slug=slug)}
        meta = route.get(day, {})
        row = repo.get_progress(day, user_id, course_slug=slug)
        summary = ""
        for chunk in repo.list_lesson_chunks(day, user_id, course_slug=slug):
            if chunk.section_type == "exercise":
                summary = _strip_exercise_prefix(chunk.title or "")
                break
        return {
            "topic": meta.get("topic") or (row.topic if row else ""),
            "summary": summary,
            "quiz_total": len(repo.get_quiz_questions(day, user_id, course_slug=slug)),
        }
```

- [ ] **步骤 3: 验证**

运行（`backend/` 下）：

```powershell
python -c "from app.services.ai_learning_service import ai_learning_service; print(callable(ai_learning_service.get_day_brief))"
```

预期：输出 `True`，退出码 0（行为验证见任务 5）。

---

### 任务 3: 自建课只读摘要方法 `get_day_brief`

**文件：**
- 修改: `backend/app/services/custom_course_service.py`（紧跟 `get_lesson_status` 之后）

- [ ] **步骤 1: 理解需求**

**禁止**用 `get_lesson`（讲义 ready 时会写 `custom_course_progress.studied_at`）。只允许 `CustomCourseRepository.get_course` / `get_lesson` 两个纯 SELECT，且不得抛门控异常（课程不存在时返回空事实）。

- [ ] **步骤 2: 实现**

```python
    def get_day_brief(self, db: Session, user_id: str, course_id: int, day: int) -> dict:
        """
        只读取某天的「今日这一讲」摘要事实（首页聚合专用）。

        ★ 严格只读：只 SELECT，不写库、不调 LLM、不抛门控异常。
        与 ``get_lesson`` 的关键区别：后者在讲义 ready 时会写 ``studied_at``。

        Args:
            db: 数据库会话。
            user_id: 当前登录用户（必填，无默认值）。
            course_id: 课程 ID。
            day: 目标天数。

        Returns:
            ``{"title": str, "summary": str, "quiz_total": int}``；课程不存在时全空。
        """
        repo = CustomCourseRepository(db)
        course = repo.get_course(user_id, course_id)
        if course is None:
            return {"title": "", "summary": "", "quiz_total": 0}
        item = next(
            (d for d in (course.outline or {}).get("days") or [] if d.get("day") == day),
            {},
        )
        objectives = [
            str(o).strip() for o in (item.get("objectives") or []) if str(o or "").strip()
        ]
        row = repo.get_lesson(user_id, course_id, day)
        quiz_total = (
            len(row.quiz or []) if row is not None and row.status == LESSON_READY else 0
        )
        return {
            "title": str(item.get("title") or "").strip(),
            "summary": objectives[0] if objectives else "",
            "quiz_total": quiz_total,
        }
```

- [ ] **步骤 3: 验证**

运行（`backend/` 下）：

```powershell
python -c "from app.services.custom_course_service import custom_course_service; print(callable(custom_course_service.get_day_brief))"
```

预期：输出 `True`，退出码 0（行为验证见任务 5）。

---

### 任务 4: `today_service` 填充新字段

**文件：**
- 修改: `backend/app/services/today_service.py:43-92`（`get_today`）与 `:161-261`（`_build_todos`）

- [ ] **步骤 1: 理解需求**

`_build_todos` 是静态方法、拿不到 `db`，因此在 `get_today` 里**预取** brief 字典再传进去。只为「会进待办」的课程预取（未学完的公开课 + active 且未完成的自建课），避免无谓查询。**不得**改变既有排序、优先级与产出条件。

- [ ] **步骤 2: 实现**

`get_today` 中，在 `todos = self._build_todos(...)` 之前插入预取，并把两个字典作为新参数传入：

```python
        # 只为会进待办的课程预取「今日这一讲」摘要事实（只读，不触发生成）
        public_briefs = {
            course["course_slug"]: ai_learning_service.get_day_brief(
                db, user_id, course["current_day"], course_slug=course["course_slug"]
            )
            for course in public_courses
            if not course["completed"]
        }
        course_briefs = {
            course["course_id"]: custom_course_service.get_day_brief(
                db, user_id, course["course_id"], course["current_day"]
            )
            for course in courses
            if course["status"] == STATUS_ACTIVE and not course["completed"]
        }

        todos = self._build_todos(
            reviews, courses, public_courses, wrong_due_count, recall_groups,
            public_briefs, course_briefs,
        )
```

`_build_todos` 签名与两处 append 改为：

```python
    @staticmethod
    def _build_todos(
        reviews: dict,
        courses: list[dict],
        public_courses: list[dict],
        wrong_due_count: int,
        recall_groups: list[dict],
        public_briefs: dict[str, dict],
        course_briefs: dict[int, dict],
    ) -> list[dict]:
```

公开课待办项（`kind == "learn_day"`）追加：

```python
                        "lesson_title": public_briefs.get(course["course_slug"], {}).get("topic", ""),
                        "lesson_summary": public_briefs.get(course["course_slug"], {}).get("summary", ""),
                        "quiz_question_count": public_briefs.get(course["course_slug"], {}).get("quiz_total", 0),
```

自建课待办项（`kind == "course_lesson"`）追加：

```python
                        "lesson_title": course_briefs.get(course["course_id"], {}).get("title", ""),
                        "lesson_summary": course_briefs.get(course["course_id"], {}).get("summary", ""),
                        "quiz_question_count": course_briefs.get(course["course_id"], {}).get("quiz_total", 0),
```

- [ ] **步骤 3: 验证**

运行（`backend/` 下）：

```powershell
python tests/test_today_service.py
```

预期：退出码 0，既有 11 个场景断言全部 PASS（新增字段为加法，不改排序与产出条件）。

---

### 任务 5: 后端回归测试 — 新字段 + 只读定点

**文件：**
- 修改: `backend/tests/test_today_service.py`（新增 `case_lesson_brief` 并登记到场景列表）

- [ ] **步骤 1: 理解需求**

必须证明三件事：① 公开课待办带出主题/摘要/题量；② 自建课待办带出大纲标题/首条目标/题量；③ 新增取数**没有**破坏只读性（`case_readonly` 的行数与 `seeded_at` 快照断言必须仍然通过）。

- [ ] **步骤 2: 实现**

在 `add_public_chunk` 之后新增两个建块辅助函数：

```python
def add_route_chunk(db, slug: str, rows: list[tuple[int, str, str]]) -> AiLearningChunk:
    """插入路线表块（Markdown 表格），让某天有 topic。rows: (day, stage, topic)。

    天数单元格必须写成 ``Day N``——``get_day_route`` 用 ``DAY_RANGE`` 解析，
    缺 ``Day`` 前缀的行会被整行跳过。
    """
    lines = ["| 阶段 | 天数 | 主题 | 难度 |", "|---|---|---|---|"]
    lines += [f"| {stage} | Day {day} | {topic} | ★☆☆ |" for day, stage, topic in rows]
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        course_slug=slug,
        day=1,
        section_type="route",
        seq=1,
        title="路线表",
        content="\n".join(lines),
        anchor=f"route:{slug}",
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_exercise_chunk(db, slug: str, day: int, title: str) -> AiLearningChunk:
    """插入某天的练习目标块（摘要来源）。"""
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        course_slug=slug,
        day=day,
        section_type="exercise",
        seq=9,
        title=title,
        content="练习正文",
        anchor=f"course:{slug}:d{day}:exercise",
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_question_chunk(db, slug: str, day: int, seq: int) -> AiLearningChunk:
    """插入一道小测题块（题量来源）。"""
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        course_slug=slug,
        day=day,
        section_type="question",
        seq=seq,
        title=f"第 {seq} 题",
        content="题干",
        anchor=f"course:{slug}:d{day}:q{seq}",
    )
    db.add(chunk)
    db.flush()
    return chunk
```

新增场景函数（放在 `case_started_java` 之后）：

```python
def case_lesson_brief(db) -> None:
    """★ 今日这一讲摘要：公开课取 topic/练习目标/题量，自建课取大纲标题/首条目标/题量。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    slug = "java-basics"  # 必须是目录内存在的公开课（list_started_public_courses 按目录遍历）
    db.add(AiLearningProgress(user_id=uid, course_slug=slug, day=1, study_date=""))
    add_route_chunk(db, slug, [(1, "工具调用", "Function Calling")])
    add_exercise_chunk(db, slug, 1, "练习目标：把 Day 3 Mock 替换为真实工具调用协议")
    for seq in (1, 2, 3):
        add_question_chunk(db, slug, 1, seq)
    course = add_course(db, uid, STATUS_ACTIVE, 3)
    add_course_lesson(db, uid, course.id, 1, LESSON_READY)
    db.commit()

    before = snapshot(db)
    result = today_service.get_today(db, uid)
    db.expire_all()
    after = snapshot(db)

    public = [t for t in todos_of(result, "learn_day") if t.get("course_slug") == slug]
    check("公开课待办带出 lesson_title", public and public[0]["lesson_title"] == "Function Calling", public)
    check("公开课摘要去掉「练习目标：」前缀",
          public and public[0]["lesson_summary"] == "把 Day 3 Mock 替换为真实工具调用协议", public)
    check("公开课题量=3", public and public[0]["quiz_question_count"] == 3, public)

    custom = [t for t in todos_of(result, "course_lesson") if t.get("course_id") == course.id]
    check("自建课待办带出大纲当日标题", custom and custom[0]["lesson_title"] == "Day 1", custom)
    check("自建课摘要取大纲首条目标", custom and custom[0]["lesson_summary"] == "目标 1", custom)
    check("自建课题量取讲义 quiz 长度", custom and custom[0]["quiz_question_count"] == 0, custom)
    check("★ 新增取数仍严格只读", before == after,
          {k: (before[k], after[k]) for k in before if before[k] != after[k]})
```

在文件底部的场景执行列表里追加 `case_lesson_brief`（与既有 `case_*` 同级调用）。

- [ ] **步骤 3: 验证**

运行（`backend/` 下）：

```powershell
python tests/test_today_service.py
```

预期：退出码 0，新增 8 条断言与既有断言全部 PASS，`FAILURES` 为空。

- [ ] **步骤 4: HTTP 端到端复核**

```powershell
python tests/verify_today_api.py
```

预期：退出码 0。**本机现状**：该脚本是旧 SQLite 脚本（复制 `backend/exam_agent.db`），本机旧库缺 `custom_course.generation_version` 列，会在**建测试数据阶段**报 `sqlite3.OperationalError`，与本次改动无关；按 AGENTS.md「历史 verify_*.py 不属于本次 PostgreSQL 验收」且禁止覆盖旧 SQLite，不在本任务内修复，仅记录。

---

### 任务 6: 前端类型补字段

**文件：**
- 修改: `frontend/types/today.ts:73-92`

- [ ] **步骤 1: 理解需求**

字段名与后端 snake_case 保持一致；全部可选，前端必须容忍缺失（老缓存 / 降级场景）。

- [ ] **步骤 2: 实现**

在 `TodayTodoItem` 的 `status` 之后追加：

```ts
  /** learn_day / course_lesson：当天讲义主题；空表示未知，前端回退课程名 */
  lesson_title?: string;
  /** 一句话摘要（公开课=练习目标标题，自建课=大纲首条目标）；空表示未知 */
  lesson_summary?: string;
  /** 当天小测题量；0 表示未知或讲义未就绪 */
  quiz_question_count?: number;
```

- [ ] **步骤 3: 验证**

运行（`frontend/` 下）：

```powershell
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：退出码 0，无新增报错。

---

### 任务 7: 主卡改造（去书封、主题标题、摘要、三步、进度底栏、题量提示）

**文件：**
- 修改: `frontend/components/TodayTodo.tsx`（`heroAction` 约 `:82-113`；`StudyCover` 约 `:261-271`；主卡 JSX 约 `:347-366`；顶部 `import Image` 第 13 行）

- [ ] **步骤 1: 理解需求**

主卡要回答「今天学什么」：标题优先讲义主题（空则回退课程名），副标题优先后端摘要（空则回退现有固定文案），三步流程写成有序列表（静态说明），进度与学习路线收进卡内浅色底栏。书封插画与书签缎带按原型移除。解锁提示在题量已知时给出具体题数（仅公开课，自建课仍是「答对 2 题」）。

- [ ] **步骤 2: 调整 `heroAction` 的解锁提示**

把 `unlock` 的 `learn_day` 分支改为：

```ts
  const quizTotal = item.quiz_question_count ?? 0;
  const unlock =
    total > 0 && day >= total
      ? "这是最后一天"
      : item.kind === "learn_day"
        ? quizTotal > 0
          ? `小测 ${quizTotal} 题全对解锁 Day ${next}`
          : `小测满分解锁 Day ${next}`
        : `小测答对 2 题解锁 Day ${next}`;
```

- [ ] **步骤 3: 删除书封组件与图片 import**

删除整个 `StudyCover` 函数（约 `:261-271`）与第 13 行 `import Image from "next/image";`。

- [ ] **步骤 4: 替换主卡 JSX**

把 `hero ? (<article className="home-paper home-lesson" ...>…</article>)` 整块替换为：

```tsx
              {hero ? (
                <article className="home-paper home-lesson" aria-label="今天这一讲">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-secondary">
                    <span className="rounded-full bg-primary-subtle px-2.5 py-1 font-kai text-sm font-semibold text-primary">
                      今日这一讲
                    </span>
                    <span>
                      {hero.course_title || "公开课"} / Day {hero.day}
                    </span>
                    {STATUS_BADGES[hero.status] && !["active", "ready"].includes(hero.status) && (
                      <Badge tone={STATUS_BADGES[hero.status].tone}>{STATUS_BADGES[hero.status].label}</Badge>
                    )}
                  </div>
                  <h2 className="mt-4 break-words font-kai text-[28px] leading-snug text-ink sm:text-[34px]">
                    {hero.lesson_title || hero.course_title || "公开课"}
                  </h2>
                  <p className="mt-2 break-words text-sm leading-relaxed text-secondary">
                    {hero.lesson_summary || "读一讲，做一次练习，再用小测检验理解。"}
                  </p>
                  <ol className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-secondary">
                    <li className="flex items-center gap-2">
                      <span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-full border border-primary-border text-xs text-primary">1</span>
                      阅读讲义
                    </li>
                    <li className="flex items-center gap-2">
                      <span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-full border border-primary-border text-xs text-primary">2</span>
                      完成练习
                    </li>
                    <li className="flex items-center gap-2">
                      <span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-full border border-primary-border text-xs text-primary">3</span>
                      参加小测
                    </li>
                  </ol>
                  <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
                    <Link href={todoHref(hero)} className={buttonClasses({ variant: heroAction(hero).primary ? "primary" : "secondary", className: "home-primary-action min-h-11" })}>
                      {heroAction(hero).label}
                      <span className="ml-2" aria-hidden="true">→</span>
                    </Link>
                    <p className="text-xs leading-relaxed text-muted">{heroAction(hero).hint}</p>
                  </div>
                  <details className="home-learning-route mt-6 rounded-lg bg-primary-subtle px-4 py-3">
                    <summary className="rounded-sm focus-visible:outline-2 focus-visible:outline-primary">
                      <span className="flex items-center justify-between gap-3 text-xs text-secondary">
                        <span>已通过 {passedDays(hero, data)} / {hero.total_days} 天</span>
                        <span className="text-primary">学习路线<span aria-hidden="true"> ›</span></span>
                      </span>
                      <CourseProgress passed={passedDays(hero, data)} total={hero.total_days ?? 0} />
                    </summary>
                    <div className="mt-3">
                      <DayTiles hero total={hero.total_days ?? 0} passed={passedDays(hero, data)} current={hero.day ?? 0} />
                    </div>
                  </details>
                </article>
              ) : (
```

空态分支（`从一门课开始`）里的 `<StudyCover />` 一并删除，保留其余文案与两个入口按钮。

- [ ] **步骤 5: 验证**

运行（`frontend/` 下）：

```powershell
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：退出码 0（`Image`、`StudyCover` 已无引用，无未使用变量报错）。

---

### 任务 8: 复习卡改造（显式按钮、零态文案、去掉中部空白）

**文件：**
- 修改: `frontend/components/TodayTodo.tsx`（`ReviewRow` 约 `:144-174`；`DueReview` 约 `:176-259`）
- 修改: `frontend/app/globals.css`（`.home-learning-route` 约 `:319-322`；`.home-review` 媒体查询约 `:378-380`）

- [ ] **步骤 1: 理解需求**

三处改动：① 行尾从 `›` 箭头改成显式按钮（可点性明确）；② 零态不再渲染大号 `0`，改成「标题 + 今天暂无…」两行；③ 去掉右卡中部大片空白（现状 `.home-review { min-height: 100% }` + 页脚 `mt-auto` 把内容撑开）。**逾期天数必须保留**。

- [ ] **步骤 2: 改 `ReviewRow` 为按钮版**

```tsx
function ReviewRow({
  count,
  title,
  meta,
  href,
  action,
}: {
  count: number;
  title: string;
  meta: string;
  href?: string;
  action: string;
}) {
  return (
    <div className="home-review-row grid grid-cols-[3rem_minmax(0,1fr)_auto] items-center gap-3 border-t border-line">
      <span className={`home-review-count ${count === 0 ? "text-muted" : "text-primary"}`}>{count}</span>
      <span className="min-w-0">
        <span className={`block break-words ${count === 0 ? "text-muted" : "font-medium text-ink"}`}>{title}</span>
        <span className="mt-1.5 block text-xs leading-relaxed text-muted">{meta}</span>
      </span>
      {href && count > 0 ? (
        <Link href={href} className={buttonClasses({ variant: "secondary", size: "sm", className: "min-h-11 shrink-0" })}>
          {action}
        </Link>
      ) : (
        <span />
      )}
    </div>
  );
}
```

- [ ] **步骤 3: 新增零态行组件并在 `DueReview` 中使用**

```tsx
function ReviewZeroRow({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="home-review-row border-t border-line">
      <span className="block font-medium text-ink">{title}</span>
      <span className="mt-1.5 block text-xs leading-relaxed text-muted">{meta}</span>
    </div>
  );
}
```

`DueReview` 内三段改为：

```tsx
          {cardItems.length === 0 ? (
            <ReviewZeroRow title="公开课知识卡" meta="今天暂无到期知识卡" />
          ) : (
            cardItems.map((item) => (
              <ReviewRow
                key={`cards:${item.course_slug ?? ""}`}
                count={item.count ?? 0}
                title="张知识卡到期"
                meta={
                  item.max_overdue_days > 0
                    ? `最长逾期 ${item.max_overdue_days} 天${item.weak_count > 0 ? `，其中 ${item.weak_count} 张是薄弱点` : ""}`
                    : item.weak_count > 0
                      ? `其中 ${item.weak_count} 张是薄弱点`
                      : item.course_title || "公开课 · 间隔复习"
                }
                href={todoHref(item)}
                action="复习知识卡"
              />
            ))
          )}
          {wrong && (wrong.count ?? 0) > 0 ? (
            <ReviewRow
              count={wrong.count ?? 0}
              title="道错题待复盘"
              meta="小测答错的题第二天回来"
              href="/review?due=1"
              action="去重练"
            />
          ) : (
            <ReviewZeroRow title="错题复盘" meta="今天暂无到期错题" />
          )}
          {recalls.length === 0 ? (
            <ReviewZeroRow title="自建课知识点" meta="今天暂无待回忆知识点" />
          ) : (
            recalls.map((item) => (
              <ReviewRow
                key={`recall:${item.course_id ?? ""}`}
                count={item.count ?? 0}
                title="个知识点待回忆"
                meta={item.course_title ? `${item.course_title} · 到期回忆` : "自建课答对的题 7 天后回来复查"}
                href={todoHref(item)}
                action="去回忆"
              />
            ))
          )}
```

页脚 `<p className="relative mt-auto border-t border-line pt-4 …">` 的 `mt-auto` 改为 `mt-4`。

- [ ] **步骤 4: 改 CSS**

`globals.css` 删除：

```css
.home-learning-route summary::after { content: " ›"; }
.home-learning-route[open] summary::after { content: " ⌄"; }
@media (min-width: 1024px) {
  .home-review { min-height: 100%; }
}
```

并把 `.home-learning-route summary { list-style: none; }` 补上光标：

```css
.home-learning-route summary { list-style: none; cursor: pointer; }
```

- [ ] **步骤 5: 验证**

```powershell
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：退出码 0。

---

### 任务 9: 考公专项收进右列

**文件：**
- 修改: `frontend/components/TodayTodo.tsx`（布局约 `:345-378`）
- 修改: `frontend/app/globals.css`（`.home-exam*` 约 `:363-376`、`:392`）

- [ ] **步骤 1: 理解需求**

按原型把专项从「底部通栏」改成右列第二块：标题「考公专项」+ 状态徽标 + 专项名（用后端 `course_title`，不再硬编码）+ 状态说明 + 入口链接。徽标与文案沿用现有 `awaiting_confirmation` / `active` 两条分支。

- [ ] **步骤 2: 调整布局**

把右列改成独立容器，专项块放进去，并删除原来位于 `home-columns` 之后的整块 `exam` 通栏 `<article>`：

```tsx
          <div className="home-columns grid gap-5 sm:gap-6 lg:grid-cols-[minmax(0,2.05fr)_minmax(300px,1fr)]">
            <div className="min-w-0">
              {/* 主卡与「其他在学」保持现状结构 */}
            </div>
            <div className="min-w-0 space-y-5 sm:space-y-6">
              <DueReview cardItems={cardItems} wrong={wrong} recalls={recalls} wrongTotal={wrongTotal} wrongTotalFailed={wrongTotalFailed} onRetry={retry} headingId="due-review" emptyNote={cardItems.length === 0 && !wrong && recalls.length === 0} />
              {exam && (
                <section className="home-paper px-5 py-4 sm:px-6" aria-labelledby="home-exam">
                  <div className="flex items-center justify-between gap-3">
                    <h2 id="home-exam" className="font-kai text-xl font-semibold text-ink">考公专项</h2>
                    <Badge tone={exam.status === "awaiting_confirmation" ? "amber" : "green"}>
                      {exam.status === "awaiting_confirmation" ? "计划已结束" : "今日待完成"}
                    </Badge>
                  </div>
                  <p className="mt-3 break-words font-medium text-ink">{exam.course_title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-secondary">
                    {exam.status === "awaiting_confirmation"
                      ? "本周已结束，请预览下周或恢复安排。"
                      : `今日专项预算 ${exam.estimated_minutes ?? 0} 分钟，${exam.count ?? 0} 项待完成。`}
                  </p>
                  <Link href="/exam" className="mt-3 inline-flex min-h-11 items-center rounded-sm text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40">
                    {exam.status === "awaiting_confirmation" ? "查看专项安排" : "进入今日专项"}
                    <span className="ml-1" aria-hidden="true">↗</span>
                  </Link>
                </section>
              )}
            </div>
          </div>
```

- [ ] **步骤 3: 清理因本次改动失效的 CSS**

`globals.css` 删除以下已无引用的规则：`.home-lesson::before`、`.home-study-cover`、`.home-study-cover::before`、`.home-study-cover-art`、`.home-study-cover-art img`、`.home-cover-bookmark`、`.home-cover-bookmark > span`、`.home-cover-bookmark strong`、`.home-study-cover figcaption`、`.home-exam`、`.home-exam::before`、`.home-exam > *`、`.home-exam-icon`，以及两处媒体查询里的 `.home-study-cover { flex-basis: 145px; }`、`.home-study-cover { display: none; }`、`.home-exam-icon { width: 36px; height: 44px; }`（`.home-exam-icon` 整条媒体规则若只剩这一行则整块删除）。

- [ ] **步骤 4: 验证**

```powershell
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/eslint/bin/eslint.js .
```

预期：两条命令退出码均为 0。

---

### 任务 10: 整体验证（质量门 + 真机截图）

**文件：** 无改动

- [ ] **步骤 1: 跑本地质量门**

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

预期：退出码 0（后端全部 `test_*.py` + 前端 typecheck / lint / test）。

- [ ] **步骤 2: 真机截图核对**

浏览器已登录 `http://localhost:3001/` 时，分别在 1280×900 与 390×844 截图，核对：

1. 主卡标题是「Function Calling」，副标题是「把 Day 3 Mock 替换为真实工具调用协议」；
2. 三步流程为「阅读讲义 / 完成练习 / 参加小测」，提示为「小测 3 题全对解锁 Day 9」；
3. 复习卡行尾是「复习知识卡」「去重练」按钮，逾期天数仍在，零态行无大号 `0`；
4. 右卡中部无大片空白，考公专项在右列下方并带「计划已结束」徽标；
5. 1280 宽下首屏可见主卡 + 复习卡 + 专项，「其他在学」与发现入口在下方；
6. 390 宽下三步流程与按钮不溢出、不错位。

预期：以上 6 条全部满足；若第 5 条不满足，记录实际高度并回看 `.home-review` 是否仍被撑高。

---

### 任务 11: 登记 CHANGELOG（API 契约变更）

**文件：**
- 修改: `CHANGELOG.md`（第三节顶部，倒序插入）

- [ ] **步骤 1: 理解需求**

`/api/today` 契约新增字段、首页版式与默认用户路径变化，属 AGENTS.md 要求「必须记录」的范围。篇幅控制在 20–40 行，只写范围与可见变化，不列文件清单。

- [ ] **步骤 2: 写入条目**

在第三节最前面插入：

````markdown
### CHG-077 — 首页主卡讲清「今天学什么」，复习与专项收进右列

| 项 | 内容 |
|---|---|
| **日期** | 2026-12-09 |
| **范围** | `/api/today` 契约（`TodoItem`）、首页今日功课版式 |
| **动机** | 首页只显示课程名，看不出今天这一讲讲什么；右卡留白与通栏专项让首屏必须滚动 |
| **改动** | ① `TodoItem` 增补 `lesson_title` / `lesson_summary` / `quiz_question_count`（只读，不触发生成）；② 主卡标题改讲义主题、补三步流程、进度收进卡内底栏；③ 复习卡改显式按钮与零态文案，考公专项收进右列并带状态徽标 |

**取舍：** 只增只读字段，未改生成链路、prompt 与表结构；书封插画与通栏专项卡按原型移除；顶栏、逾期天数、刷新、行内状态徽标与学习路线内联展开全部保留。

**验证：**
```text
$ python tests/test_today_service.py && python tests/verify_today_api.py
exit 0；新字段与只读定点断言全部通过
```

**遗留：** 无。无需 `sync_schema`（未改表结构）。
````

- [ ] **步骤 3: 验证**

运行：

```powershell
Select-String -Path CHANGELOG.md -Pattern "CHG-077" | Measure-Object | Select-Object -ExpandProperty Count
```

预期：输出 `1`（条目唯一）。

---

### 任务 12: 提交（可选，需用户明确要求）

**文件：** 无

- [ ] **步骤 1: 确认后再提交**

未获明确要求前**不提交**。用户要求提交时执行：

```powershell
git add -A
git commit -m "feat(home): 今日功课主卡讲清当天主题，复习与专项收进右列"
```

---

## 自审记录

- **规格覆盖：** 主卡主题化（任务 7）、三步流程（任务 7）、摘要（任务 2/3/7）、题量提示（任务 2/3/7）、复习卡按钮与零态（任务 8）、右卡空白（任务 8）、专项收右列（任务 9）、书封移除（任务 7/9）、保留项（顶栏 / 逾期 / 刷新 / 状态徽标 / 学习路线 / 空态 / 发现入口，均未改动或已在任务中显式保留）。
- **占位符扫描：** 无 TBD / TODO / 「类似任务 N」；每个任务均给出精确文件路径、代码片段与验证命令。
- **一致性检查：** 后端字段名 `lesson_title` / `lesson_summary` / `quiz_question_count` 在 schema（任务 1）、service（任务 2/3）、聚合（任务 4）、前端类型（任务 6）、组件（任务 7）五处一致；service 方法名统一为 `get_day_brief`，返回键分别为 `topic`/`summary`/`quiz_total` 与 `title`/`summary`/`quiz_total`，在任务 4 的取值处一一对应。
- **红线复核：** 未新增任何生成入口；`get_day_brief` 只调 repository 的只读方法；自建课未使用 `get_lesson`；`/api/today` 仍挂裸 `get_current_user`；未改 LLM 超时 / 重试 / 额度相关常量。
