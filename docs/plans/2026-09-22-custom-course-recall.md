# 自建课答对的点，7 天后回来

> **实施状态：** 已落地（CHG-049）。下文保留当时的实施计划。

> Goal: 自建课小测答对的题，在本地第 7 天回到今日待办；还记得就拉长间隔，没记住就明天再出现。公开课知识卡和错题的现有到期规则保持不动。

Architecture: 答对的题不写入错题本。新建表 `custom_course_recall`，只在 `submit_quiz` 成功判对时插入或更新。`GET /api/today` 只读计数，按课产出 `recall_due`。复习动作走显式 POST：还记得按 7 → 15 → 30 天后毕业（没记住过一次的题重置为 7），没记住则到期日改为本地明天。整单重生成或按审查意见修订该天讲义、删除课程时，清掉对应行。已完成的课程仍会收到 recall 待办。

Verification:

```powershell
cd backend
python tests/test_custom_course_recall.py
python tests/test_today_service.py
python tests/test_custom_course_progression.py
```

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

浏览器：自建课答对一题后，当天今日待办没有这条复习；把该行 `due_date` 改成今天再刷新，出现「复习《课名》N 个已掌握的点」，点进去先看到题目、再看答案，点「还记得」后该项从列表消失。

---

## 产品决策

| 决策 | 结论 |
|---|---|
| 回来的对象 | 这一次判对的小测题（题干 + 正确答案的快照）。不按讲义 `knowledge_points` 整表排期 |
| 第一次到期 | 本地今天 + 7 天。答错的题仍只走错题本的「明天」，不另建 recall |
| 还记得 | 间隔 7 → 15 → 30，再点一次「还记得」则 `status=done`，不再进待办。「没记住」过一次（`interval_days=1`）后再点「还记得」，间隔重置为 7 |
| 没记住 | `due_date` 改为本地明天，`interval_days=1`，仍是 `pending`。不新写一条错题 |
| 课程完成后 | 已完成（`completed`）的课仍产出 `recall_due`——最后一批答对的点也要回来；课程页对 completed 照常渲染复习列表 |
| 双轨重复 | 先错后对的题同时留在错题本与 recall 表，两套「记住」判定互相独立；已知且接受，答对时不反向关闭错题本的同题 |
| 待办位置 | 继续学习项之后。`wrong_due` 仍是 30，`recall_due` 为 35，公开课 `review_due` 仍是 40 |
| 过关 | 自建课仍是答对 2 题解锁。本计划不改判分 |

本计划不把公开课的 `(1, 2, 4, 7, 15, 30)` 搬到自建课，也不引入 FSRS。7 天是「答对之后还会再见到一次」的固定第一档。新 ADR 为 D38。

落地后更新 `CHANGELOG.md` 第二节今日待办说明，并新增 CHG-049。

---

## 本计划不做

- 不回溯已经交过的小测。只有本计划上线后的新答对才建行。
- 不把答对的题写进 `wrong_questions`；也不在答对时反向关闭错题本里的同题（先错后对的题两处并存，见产品决策「双轨重复」）。
- 不改公开课 `ai_learning_review` 的间隔，不改错题 `next_review_date`。
- 不在 `GET /api/today`、取课、取题时插入或顺延 recall。
- 不做笔记摘录、下载、打卡、连续天数、PDF/视频导入、视频讲义。
- 不把审查改成门控，不把自建课过关改成满分。

---

## Task 1: 回忆行只在答对时写入

Files:

- Create: `backend/app/models/custom_course_recall.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/repositories/custom_course_repository.py`
- Modify: `backend/app/services/custom_course_service.py`
- Create: `backend/tests/test_custom_course_recall.py`

Steps:

- [ ] 新表 `custom_course_recall`。列：`user_id`、`course_id`、`day`、`question_index`、`question`、`answer`、`due_date`（`YYYY-MM-DD`）、`interval_days`、`status`（`pending` / `done`）、`created_at`、`updated_at`。唯一约束 `(user_id, course_id, day, question_index)`。在 `__init__.py` 导入该模型，让启动时的 `create_all()` 能建出缺表。不新增列到旧表，因此不跑 `sync_schema`。
- [ ] `submit_quiz` 在错题落库之外，对 `correct is True` 的题调用写入。快照题干和正确答案。`due_date = today_iso() + 7`，`interval_days = 7`，`status = pending`。已有 `pending` 且 `due_date` 仍晚于今天时，不要把到期日改到更晚（避免反复交卷把 7 天无限后推）；已有 `pending` 且已过期（`due_date <= today_iso()`）时，重置为今天 + 7（到期未处理，重测答对视为重新排期）。已有 `done` 时重新打开，到期日重新设为今天 + 7。
- [ ] 同一题本次判错：若已有 `pending` 行，把它标成 `done`，让「明天」只出现在错题待办里。没有行则不建。
- [ ] 写入失败不得推翻本次判分返回（与错题落库同一条，ADR D9）。
- [ ] `regenerate_lesson` 与 `revise_lesson` 在重写该天讲义成功后，都删除该用户该课该天的全部 recall。★ `revise_lesson` 不能漏：按审查意见修订同样重写小测并重置小测进度，且它不限当前天（任何已解锁天都能修订，比只能重生成当前天的 `regenerate_lesson` 门控更宽）——不清的话旧快照会与讲义脱节，重测答对同 `question_index` 的新题还会撞唯一约束。`delete_course` 的显式删除顺序在 progress 之前加上 recall（SQLite 默认不级联）。
- [ ] 单测用临时空库，不碰 `exam_agent.db`。覆盖：答对 1 题 → 1 行且到期为本地 +7；答错的题没有 recall 行；当天再次答对同一题，到期日不变；曾答对后又答错，该行变为 `done`；已过期的 `pending` 行再次答对后到期重置为本地 +7；重生成该天讲义后行数为 0；按审查意见修订该天讲义后行数为 0。

Verify:

```powershell
cd backend
python tests/test_custom_course_recall.py
python tests/test_custom_course_progression.py
```

预期：两条退出码都是 0。答对的题到期日是本地第 7 天；答错的题仍只增加错题，且复习日仍是本地明天。

---

## Task 2: 到期之后出现在今日待办，并可以记一笔

Files:

- Modify: `backend/app/services/custom_course_service.py`
- Modify: `backend/app/api/custom_courses.py`
- Modify: `backend/app/services/today_service.py`
- Modify: `backend/app/schemas/today_schema.py`
- Modify: `backend/tests/test_today_service.py`
- Modify: `backend/tests/test_custom_course_recall.py`
- Modify: `frontend/types/today.ts`
- Modify: `frontend/components/TodayTodo.tsx`
- Create: `frontend/components/custom-course/RecallDueList.tsx`
- Modify: `frontend/components/custom-course/CourseBoard.tsx`
- Modify: `frontend/services/customCourseService.ts`
- Modify: `frontend/types/customCourse.ts`

Steps:

- [ ] `custom_course_service.list_due_recalls(db, user_id, as_of, course_id=None)` 只读：`status=pending` 且 `due_date <= as_of`，按课汇总条数，并返回题目快照。`today_service` 只调这个方法，不直接查表。题目快照只经本课 `GET .../recalls` 下发，不进 `GET /api/today` 的响应（`TodoItem` 无此字段）。
- [ ] `_build_todos` 对每个有到期条数的自建课追加一条 `kind=recall_due`，带 `course_id`、`course_title`、`count`，`priority=35`。排在 `wrong_due`（30）之后、`review_due`（40）之前。不限定课程状态：`active` 与 `completed` 的课都产出（最后一批答对的点也要回来）；多门课同时到期时按 `course_id` 升序稳定排序。没有到期行时不产出。
- [ ] `POST /api/custom-courses/{course_id}/recalls/{recall_id}/complete`，请求体 `{"remembered": true|false}`。必须带当前用户；他人的行返回 404。`remembered=true`：新 `due_date = as_of + 新间隔`；当前间隔 7 则改为 15，15 改为 30，30 则 `status=done` 且不再设置下一次到期，1（没记住过一次）则重置为 7。`remembered=false`：`due_date` 为本地明天，`interval_days=1`，`status` 保持 `pending`。此接口是唯一会改到期日的写入口，除了 Task 1 的交卷。
- [ ] `GET /api/custom-courses/{course_id}/recalls` 只返回本课已到期的 `pending` 行。不在这个 GET 里改日期。
- [ ] 前端 `TodayTodo`：文案「复习《{course_title}》{count} 个已掌握的点」，链接 `/courses/{course_id}`。`CourseBoard` 在讲义上方挂 `RecallDueList`：先显示题干，点「看答案」再显示快照里的正确答案；「还记得」「没记住」各调一次 complete，成功后从列表去掉或按新到期日留到明天。没有到期项时不渲染这块。`TodayTodo` 的 `KIND_ICONS` / `todoText` / `todoHref` 都要加 `recall_due` 分支（`KIND_ICONS` 是 `Record<kind, string>` 全量映射，漏加 tsc 直接报错）。
- [ ] `test_today_service.py` 增加：到期日为今天的 recall 产出一条 `recall_due` 且 priority 为 35；到期日为明天的不产出；`GET` 聚合前后 recall 行数与 `due_date` 不变。`test_custom_course_recall.py` 增加：还记得两次后间隔变为 30，第三次变为 `done`；没记住则到期日为明天。

Verify:

```powershell
cd backend
python tests/test_custom_course_recall.py
python tests/test_today_service.py
cd ../frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：全部退出码 0。今天到期的答对题进入今日待办；明天到期的不进入；点「还记得」不会在 `GET /api/today` 里发生。

---

## Task 3: 把决策写回约束

Files:

- Modify: `CHANGELOG.md`（第二节今日待办一行、第四节 ADR D38、第三节 CHG-049）
- Modify: `AGENTS.md`（第 15 条今日待办那一小节末尾加一句：自建课答对题的到期只在交卷和 `POST .../recalls/{id}/complete` 写入）
- Modify: `docs/specs/2026-09-17-today-todo-design.md`（文末修订表补上 `recall_due`）

Steps:

- [ ] 第二节写明：`recall_due` 来自 `custom_course_recall`，`pending` 且 `due_date <= as_of`，priority 35。错题与公开课知识卡的优先级不变。
- [ ] ADR D38：答对的小测题第一次 7 天后回来；还记得走到 30 天后结束（没记住过一次的重置为 7）；没记住则明天再出现；答错不进这张表；已完成的课程仍会产出 recall 待办；先错后对的题与错题本双轨并存、两套判定独立，已知且接受。替代方案写明：把答对题塞进错题本会让「错题」失去含义；照搬公开课 1/2/4 天会和「错题明天回来」叠在同一天。
- [ ] CHG-049 用第六节模板，20–40 行。验证只留命令和一行结论。部署一行写明：重启后端即可，`create_all()` 会建新表，不需要 `sync_schema`。

Verify:

```powershell
cd backend
python tests/test_custom_course_recall.py
python tests/test_today_service.py
```

预期：退出码 0。新用户没有 recall 行；交卷答对后有一行，到期日为本地 +7 天。

---

## 浏览器手测

1. 新建或打开一门进行中的自建课，Day 1 小测故意对 1 题、错 1 题。错题本多 1 条，复习日是明天。今日待办没有「已掌握的点」。
2. 把那条 recall 的 `due_date` 改成今天，刷新首页。继续学习项下面出现复习该课已掌握的点，链进这门课。
3. 看答案后点「还记得」，列表里这项消失。再把间隔走到毕业之前，待办条数减少。点「没记住」的另一题，明天才会再出现，当天刷新后不再列出。
4. 重生成当前天讲义后，该天的 recall 不再出现；按审查意见修订该天讲义后，同样不再出现。
