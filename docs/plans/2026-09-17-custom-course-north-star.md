# 通用自建课作为产品主任务

> **实施状态：** 已落地（CHG-038）。
>
> 2026-09-22：主路径已由 [学习工作台收口](2026-09-22-learning-workbench-focus.md) 收窄。自建课不再是今日待办的唯一第一项；已开始的公开课按最近活动与它一起排。下文保留当时的实施记录。

> Goal: 把默认用户路径从「考公对话 + 25 天 Agent 课」改成「给主题 → 确认大纲 → 按天学自建课」。

Architecture: 不新建模块、不改生成状态机、不碰 GET 只读与 2/3 过关。本周只改入口权重、开课表单信息层级、以及自定义课小测与错题本的接缝。平台课与考公对话保留路由，退出默认路径。

Verification:

```bash
cd backend && python tests/test_today_service.py
cd backend && python tests/test_custom_course_progression.py
cd backend && python tests/verify_today_api.py
cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
```

浏览器手测：新号登录 → 首页开课 → 只填主题 → 确认大纲 → 读 Day 1 → 故意答错 → 错题本能筛到。

---

## 产品决策（已拍板）

| 决策 | 结论 |
|---|---|
| 主任务 | 通用自建课 |
| 过关规则 | 保持自定义课 2/3；不把平台课改成 2/3 |
| 大纲确认 | 保留「看大纲再开始」；缩短的是表单和审查噪音 |
| 平台课 | 降为旁路入口，不删除 |
| 考公对话 / 学习计划页 / 资料总结 | 本周不建设；对话去掉名实不符的「学习计划」 |

落地后必须更新 `CHANGELOG.md` 第二节「当前状态」，并新增 CHG（入口改锚属于产品契约，待办规则变更属于 API 语义变更）。

---

## Task 1: 入口改锚（W1-A）

Files:

- Modify: `frontend/components/layout/TopNav.tsx`
- Modify: `frontend/components/HomeDashboard.tsx`
- Modify: `frontend/components/TodayTodo.tsx`
- Modify: `frontend/app/login/page.tsx`
- Modify: `frontend/app/register/page.tsx`
- Modify: `backend/app/services/today_service.py`
- Modify: `backend/tests/test_today_service.py`
- Modify: `backend/tests/verify_today_api.py`
- Modify: `docs/specs/2026-09-17-today-todo-design.md`（待办排序规则）

Steps:

- [ ] 顶栏 `NAV_ITEMS`：`/courses` 紧挨 `/`，label 改为「课程」。`/ai-learning` 移到课程之后，label 仍用「大模型学习」（降级不改名，避免老用户找不到）。
- [ ] `HomeDashboard`：课程卡放到网格第一位；无课时空态主按钮链到 `/courses/new`（文案「用一个主题开课」）；有进行中课程时主数字与「继续」跟 `activeCourses[0]`。大模型学习卡挪到后面，不再占据欢迎区主句。
- [ ] 欢迎区主句：有自建课则说当前课进度；无课则说「给一个主题，生成大纲并按天学习」。额度行保留。
- [ ] 登录/注册副文案：去掉「个人考公备考智能体」，改为「给一个主题，生成你的课程」。
- [ ] `today_service._build_todos`：**默认不再输出 `learn_day`**。平台课退出今日主清单；用户仍可从首页旁路卡进入。`review_due` 仅在 `count > 0` 时保留（这些人已经用过平台课复习）。`course_lesson` 优先级提到 10 起。
- [ ] `TodayTodo` 空态：无待办且无进行中课程时，按钮「用一个主题开课」→ `/courses/new`；有课但清单空（例如全完成）保持现有休息文案。
- [ ] 更新 `test_today_service.py` 新用户断言：无 `learn_day`，todos 可为空。有 active 自定义课时 `course_lesson` 为第一条。保留只读性定点断言。

Verify:

```bash
cd backend && python tests/test_today_service.py
cd backend && python tests/verify_today_api.py
```

预期：新用户 todos 不含 `learn_day`；active 课产生 `course_lesson`；聚合仍不写 `custom_course_progress` / `users.seeded_at`。

---

## Task 2: 缩短开课（W1-B）

Files:

- Modify: `frontend/app/courses/new/NewCourseForm.tsx`
- Modify: `frontend/components/custom-course/DraftOutline.tsx`
- Modify: `frontend/components/custom-course/CourseBoard.tsx`
- Modify: `frontend/app/courses/page.tsx`（metadata description 可改为「课程」口径）

Steps:

- [ ] 新建表单默认只渲染「学习主题」+ 提交。描述、自我身份、难度、期望天数、每日分钟、资料折叠在「更多设置」（默认收起）。校验与后端契约不变，空值仍发 `undefined`。
- [ ] `DraftOutline`：主按钮文案「开始学习」（仍调 `confirmCourse`）。`GenerationReviewPanel` 默认不展开，用一句话「需要检查大纲质量再开始」展开。不把审查改成门控。
- [ ] `CourseBoard` 的 `LessonReviewSection`（讲义质检）默认收起，避免和讲义抢第一屏。
- [ ] 确认开课后的学习视图已经走讲义+小测；确认本次不要改后端预生成 Day 1（CHG-035）。不要让 GET 讲义触发生成。
- [ ] 不删除阅读门禁（CHG-030）；本周不靠砍门禁来「变快」。

Verify:

```bash
cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
```

浏览器：只填主题能提交；大纲页第一眼是大纲列表 +「开始学习」；点开始后看到 Day 1 讲义区，质检需再点才出现。

---

## Task 3: 自建课错题接入 + 去掉假计划（W1-C）

Files:

- Modify: `backend/app/services/custom_course_service.py`（`submit_quiz`）
- Modify: `backend/tests/test_custom_course_progression.py`
- Modify: `frontend/app/review/page.tsx`
- Modify: `frontend/components/chat/ChatWindow.tsx`
- Modify: `frontend/types/chat.ts`（若 ModuleType 去掉「学习计划」，同步 schema 使用者；后端枚举可保留以免旧客户端 422）

Steps:

- [ ] 在 `submit_quiz` 判分循环里，对 `correct is False` 的题调用 `WrongQuestionRepository.create`，字段对齐平台课 `_persist_wrong_answers`：`user_id` 必填、`module="自定义课程"`、`similar_training` 带 `course_id` / `day` / `source`。落库失败不得推翻本次判分返回（对齐 ADR D9：判分/落库分离）。
- [ ] 同一题重复提交：允许再写一条（与平台课小测当前行为一致），本周不做去重。
- [ ] 单测：提交一份 1 对 2 错的答案，`wrong_questions` 增 2 行且 `user_id` / `module` 正确；再次提交满分时 `passed` 不回退。
- [ ] 错题本 `MODULES` 增加「自定义课程」。新建表单的模块下拉同样加上，避免手录时只能选考公模块。
- [ ] `ChatWindow` 的 `MODULES` 去掉「学习计划」。`STAGES` 四个考公阶段对本周主路径无意义：改为不渲染阶段下拉（请求仍传后端允许的默认值 `"基础学习"`，避免改 API 枚举）。

Verify:

```bash
cd backend && python tests/test_custom_course_progression.py
cd frontend && node ./node_modules/typescript/bin/tsc --noEmit
```

---

## 明确不做（本周与近期）

- 跳过大纲确认、创建后直接 `active`。
- GET `/lessons/{day}` 或 GET `/api/today` 触发生成。
- 审查失败自动修订（ADR D24）。
- 今日待办打卡、连续学习天数、错题到期项（ADR D26；W1-C 只做写入）。
- 新建学习计划页、用户画像页、资料总结实现。
- 删除 `/ai-learning`、ingest、生成状态机。
- 把平台课满分门控改成 2/3。
- 对话历史落库、向量检索替换。

---

## 以后（不进本周）

1. 公共 prompt 去掉「胡小冬」人设（聊天已降级，不挡主路径）。
2. 额度文案译成「大约还能生成 N 讲」。
3. 自建课错题有了写入之后，再单独设计到期复习是否进待办。
4. 若平台课长期无人使用，再评估删除而不是继续藏。
