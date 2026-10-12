# 收口为按天学习工作台

> **实施状态：** 已落地（CHG-048）。下文保留当时的实施计划。

> Goal: 把产品主句收成「今天学完计划中的那一讲」；进行中的公开课和自建课都能排进今日待办第一项；小测错题从第二天起回到待办。

Architecture: 不新引擎、不改过关规则、不让 `GET /api/today` 写库。公开课「已开始」只认已有进度或播种标记，目录里的课不会因为出现在 catalog 就变成每个新用户的每日任务。错题到期写在小测提交时（`next_review_date = 本地明天`），首页只读计数。文案与待办规则分开落地，先统一说法，再改聚合。

Verification:

```powershell
cd backend
python tests/test_today_service.py
python tests/test_custom_course_progression.py
python tests/test_quiz_progression.py
python tests/verify_today_api.py
```

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

浏览器：新号首页没有「去学 Agent / Java」的待办，空态指向公开课和自建课；打开一门公开课后再回首页，待办第一项是这门课的当前天；自建课答错一道，当天待办不出现该错题，把系统日期拨到本地明天后出现一条「复习到期错题」。

---

## 产品决策

| 决策 | 结论 |
|---|---|
| 主句 | 今天学完计划中的那一讲。公开课打开就能学；没有现成课再用主题生成 |
| 今日第一项 | 用户已经开始、且未学完的课（公开课或自建课）。未打开过的公开课不进待办 |
| 排序 | 继续学习按最近活动时间从新到旧；其后是到期错题；再后是公开课到期知识卡 |
| 错题召回 | 仅学习中的课（自建课、大模型学习、目录课标题）。提交当天不进待办，本地次日进入。行测 / 申论不进这条待办 |
| 过关与审查 | 自建课保持 2/3，公开课保持满分。审查仍只建议 |
| 考公对话 | 路由和模块保留。首页、登录、注册、站点描述、对话空态不再自称考公助手 |

本计划改写 ADR D27 的「平台课退出今日主清单」：退出的是「新用户默认被推进某门公开课」，已开始的公开课回到今日待办。D26 的「待办不打卡、不算连续天数、GET 不写库」继续有效；D26 里「错题不进待办」由新 ADR D37 替换。

落地后更新 `CHANGELOG.md` 第一、二节与第四节，并新增 CHG-048。同步改 `AGENTS.md` 第 15 条里「不要把 `learn_day` 加回去」那一句，避免后续实现按旧约束删掉已开始公开课的待办。

---

## 本计划保持

- `GET /api/today`、取课、取题保持只读。不挂 `ensure_seeded`，不调用 `get_lesson`。
- 不新增表、不新增列。`wrong_questions.next_review_date` 已存在，部署不跑 `sync_schema`。
- `platform` 段继续表示 `agent-learning`（`total_days = 25`），现有断言不改口径。
- 待办仍不返回 `href`。前端按 `kind` 映射。
- 历史错题 `next_review_date` 为空的，不回溯补日期，也不出现在待办里。
- 不新增第三门公开课，不把审查失败改成自动重写，不把两套过关规则合成一套，不删除考公对话模块。

---

## Task 1: 统一主句与入口权重

Files:

- Modify: `frontend/app/layout.tsx`
- Modify: `frontend/app/login/page.tsx`
- Modify: `frontend/app/register/page.tsx`
- Modify: `frontend/components/chat/MessageList.tsx`
- Modify: `frontend/components/layout/TopNav.tsx`
- Modify: `frontend/components/HomeDashboard.tsx`
- Modify: `frontend/components/TodayTodo.tsx`（仅空态文案；待办种类在 Task 2 / 3）
- Modify: `frontend/app/courses/page.tsx`
- Modify: `frontend/app/courses/CourseList.tsx`

Steps:

- [ ] 站点 `description`、登录副文案、登录 metadata、注册副文案改成同一句：「按天学完一门课。公开课打开就能学，也可以用主题再开一门。」
- [ ] 顶栏 `/courses` 的 label 从「课程」改为「自建课」。href 仍是 `/courses`。
- [ ] `HomeDashboard` 欢迎语：有进行中自建课时仍点出当前课进度；没有自建课时写主句，不再写「给一个主题，生成大纲并按天学习」，也不再用 `agent-learning` 的 Day 进度充当整站进度。
- [ ] 首页模块卡：公开课与自建课并排，公开课在前。公开课卡去掉单一进度条（该条来自 `getLearningProgress()` 的默认 slug `agent-learning`，会把 Java 进度显示成 0）。卡上只留目录说明和入口。自建课卡不再 `sm:col-span-2` 独占第一行。
- [ ] 自建课列表与页面 description 写明「用主题生成，答对 2 题解锁下一天」，与公开课的「满分过关」分开。
- [ ] `TodayTodo` 空态：没有任何进行中的课时，两句并列——「从公开课选一门」链到 `/public-courses`，「用主题开一门自建课」链到 `/courses/new`。
- [ ] `MessageList` 空态主句改为「就今天这一讲提问，或切换模块练习。」去掉「专属考公助手」和「制定学习计划」。模块下拉保持现状（通用 / 行测 / 申论 / 错题复盘 / 大模型学习）。

Verify:

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：退出码 0。登录页、首页、对话空态、顶栏不再出现「考公备考」「考公助手」「给一个主题，生成大纲并按天学习」。

---

## Task 2: 已开始的公开课进入今日待办

Files:

- Modify: `backend/app/services/ai_learning_service.py`
- Modify: `backend/app/services/today_service.py`
- Modify: `backend/app/schemas/today_schema.py`
- Modify: `backend/tests/test_today_service.py`
- Modify: `backend/tests/verify_today_api.py`
- Modify: `frontend/types/today.ts`
- Modify: `frontend/components/TodayTodo.tsx`

Steps:

- [ ] 在 `ai_learning_service` 增加只读方法，列出「已开始且未学完」的公开课。对 `public_course_catalog.list_courses()` 的每门课：没有 `ai_learning_seed` 且没有该 slug 的 `ai_learning_progress` 行，就跳过。有则用现有 `derive_unlock` 与 `get_generation_status`（二者均只读）。`max_unlocked_day >= unlock_ceiling()` 视为学完，不产出。返回 `course_slug`、`title`、`current_day`、`total_days`（ceiling）、`status`、`touched_at`（该 slug 进度行 `updated_at` 的最大值）。不调用 `ensure_user_seeded`。
- [ ] `today_service.get_today` 调用该方法。`_build_todos` 对每门已开始未完成的公开课产出一条 `learn_day`，带上 `course_slug`、`course_title`、`day`、`total_days`、`status`。
- [ ] 继续学习项（`learn_day` 与 `status == active` 且未完成的 `course_lesson`）按 `touched_at` 从新到旧排，priority 从 10 递增。自建课的 `touched_at` 用该课进度行里最新的 `updated_at`；没有进度行时用课程 `updated_at`。不用 `study_date`（运行期不写，ADR D26）。
- [ ] 没有任何开始记录的新用户：`todos` 仍不含 `learn_day`。`platform` 段保持现在的 `agent-learning` 事实，即使它不进待办。
- [ ] 响应可增加只读字段 `public_courses`（已开始的公开课事实，含学完的）。不删 `platform`。`TodoItem` 注释改为：`learn_day` 在「该公开课已开始且未学完」时产出。
- [ ] 前端 `todoText`：`learn_day` 显示 `继续《{course_title}》Day {day}`。`todoHref`：有 `course_slug` 时去 `/public-courses/{slug}`，否则 `/public-courses`。`todoKey` 带上 `course_slug`，避免两门课挤成一条。
- [ ] 单测补四条：新用户无 `learn_day` 且调用前后 seed / progress 行数不变；只给 `java-basics` 插入 Day 1 进度行 → 一条 `learn_day` 且 `course_slug=java-basics`、`day=1`；该课满分通过到 ceiling → 无对应 `learn_day`；一门已开始公开课与一门 active 自建课同时存在 → 两条继续学习项，较新的 priority 更小。保留现有「GET 不写 `studied_at` / `seeded_at`」定点断言，并加上「不写 `ai_learning_seed`」。

Verify:

```powershell
cd backend
python tests/test_today_service.py
python tests/verify_today_api.py
```

预期：两条退出码都是 0。新用户 todos 无 `learn_day`；已有 Java 进度的用户 todos 含 `java-basics`；`platform.total_days` 仍为 25。

---

## Task 3: 学习错题本地次日回到待办

Files:

- Modify: `backend/app/services/ai_learning_service.py`（`_persist_wrong_answers`）
- Modify: `backend/app/services/custom_course_service.py`（`_persist_wrong_answers`）
- Modify: `backend/app/services/review_service.py`
- Modify: `backend/app/repositories/wrong_question_repository.py`
- Modify: `backend/app/api/review.py`
- Modify: `backend/app/services/today_service.py`
- Modify: `backend/app/schemas/today_schema.py`
- Modify: `backend/tests/test_today_service.py`
- Modify: `backend/tests/test_custom_course_progression.py`
- Modify: `backend/tests/test_quiz_progression.py`
- Modify: `frontend/types/today.ts`
- Modify: `frontend/components/TodayTodo.tsx`
- Modify: `frontend/app/review/page.tsx`
- Create: `frontend/app/review/ReviewBoard.tsx`（把现有客户端列表从 `page.tsx` 移出）
- Modify: `frontend/services/reviewService.ts`
- Modify: `frontend/types/review.ts`

Steps:

- [ ] 两处小测错题落库把 `next_review_date` 写成 `today_iso()` 的次日（`YYYY-MM-DD`），与 `list_due_reviews` 使用同一个本地日。`mastery_level` 仍为 0。落库失败仍不得推翻判分返回（ADR D9）。
- [ ] `review_service` 增加只读 `count_due_wrong(db, user_id, as_of)`：`user_id` 匹配、`next_review_date` 非空且 `<= as_of`、`mastery_level < 2`，模块属于「自定义课程」「大模型学习」以及 `catalog` 里每门课的 `title`。行测、申论、通用、错题复盘不计入。`today_service` 只调这个 service，不直接 import repository。
- [ ] `_build_todos` 在 `count > 0` 时追加一条 `kind=wrong_due`，`priority=30`，`count` 为条数。排在继续学习项之后、`review_due`（40）之前。
- [ ] `GET /api/review/wrong-questions` 增加查询参数 `due=1`，过滤条件与上面相同，日期用服务端 `today_iso()`，不接受客户端传入的日期。
- [ ] `frontend/app/review/page.tsx` 改为 Server Component：读 `searchParams.due`，把布尔传给 `ReviewBoard`。列表在 `due` 时请求 `due=1`。避免在客户端页直接 `useSearchParams()`（本仓库登录页已避开这条 Next.js 16 限制）。
- [ ] `TodayTodo`：`wrong_due` 文案「复习 {count} 道到期错题」，href `/review?due=1`。待办点击不改 `mastery_level`。
- [ ] 单测：自建课与公开课小测写错题后 `next_review_date` 为本地明天；`as_of` 等于今天时 todos 无 `wrong_due`；把该字段改成今天或更早则有一条且 count 正确；行测错题即使日期已到也不计入；`due=1` 列表与 count 同口径。`GET /api/today` 前后错题行数不变。

Verify:

```powershell
cd backend
python tests/test_today_service.py
python tests/test_custom_course_progression.py
python tests/test_quiz_progression.py
cd ../frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：全部退出码 0。错题在写入当日不进今日待办，本地日期到达 `next_review_date` 后出现一条，且不包含考公模块。

---

## Task 4: 把决策写回约束

Files:

- Modify: `CHANGELOG.md`（第一节定位、第二节今日待办与公开课说明、第四节 ADR、第三节 CHG-048）
- Modify: `AGENTS.md`（第 15 条 `learn_day` 那一句）
- Modify: `docs/specs/2026-09-17-today-todo-design.md`（文末追加 2026-09-22 修订，替换待办规则表里「不再产出 learn_day / 错题不纳入」）
- Modify: `docs/plans/2026-09-17-custom-course-north-star.md`（文首三行：主路径已由本计划收窄，自建课不再是唯一第一项）

Steps:

- [ ] 第一节定位改为：个人按天学习工作台。公开课是写好的课，自建课是按主题生成的课，考公对话是旁路。
- [ ] 第二节写明：`learn_day` 只在该公开课已有进度或播种标记且未学完时产出；`wrong_due` 读 `next_review_date <= as_of`。`platform` 段仍是 `agent-learning`。
- [ ] 新增 ADR D37：错题进今日待办的条件是学习模块、日期已到、未掌握；空日期不召回；待办本身不写入。替代方案写明：把所有未掌握错题恒列进待办会失去「今日」含义（这是 D26 否决过的做法）。
- [ ] CHG-048 用第六节模板，20–40 行。验证只留命令和一行结论。
- [ ] `AGENTS.md` 第 15 条改为：未开始的公开课不得产出 `learn_day`；已开始未学完的必须产出。禁止恢复「每个新用户默认一条 Agent 课」。

Verify:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

预期：退出码 0。若当时后端未启动，跳过依赖已启动服务的 `verify_*.py`，但 `test_today_service.py` 必须包含在通过的集合里。

---

## 浏览器手测

1. 新注册账号进入首页：今日待办为空，能点到公开课目录和新建自建课；顶栏是「自建课」；对话空态没有「考公助手」。
2. 打开 Java 基础再回首页：第一条是继续这门课的当前天，链到 `/public-courses/java-basics`。此时仍没有另一条「去学大模型 Agent」，除非该账号已经有 Agent 课进度。
3. 同时有一门进行中自建课：两条都在，最近学过的排在前面。
4. 自建课小测故意答错：错题本看得到；当天今日待办没有错题项。把该条 `next_review_date` 改成今天后再刷新首页，出现「复习 N 道到期错题」，打开后是 `?due=1` 的列表，掌握状态不变。
