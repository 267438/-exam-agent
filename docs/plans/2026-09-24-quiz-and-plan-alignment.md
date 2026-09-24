# 小测与学习计划对齐

> **实施状态：** 已落地 CHG-054。

> Goal: 让「三题」继续当每天的剂量，让页面上的计划说明与系统真做的事一致：未通过留在当天，错题第二天进待办，下一天开头只列出上一天没稳住的点。

Architecture: 不改两套过关线（公开课满分、自建课 2/3），不重排已确认大纲，不因错题重写讲义或再调一次模型。下一天开头用只读查询拼上一天的错题。自建课在同一次讲义生成里多备 3 道题，仅未通过的交卷把做错的位置换成备用题。公开课知识卡在未满分时不再整组改间隔。

Verification:

```powershell
cd backend
python tests/test_quiz_progression.py
python tests/test_lesson_service.py
python tests/test_custom_course_progression.py
python tests/test_generated_day_validate.py
python tests/test_today_service.py
```

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

浏览器：公开课讲义策略段不再出现「穿插复习 / 换角度重讲」；自建课大纲确认页在天数列表上方能看到天数、每日分钟和未填写身份时的假设；故意答错后下一天讲义顶部出现上一天的错题，且该次未通过不会换掉已做对的题。

---

## 产品决策

| 决策 | 结论 |
|---|---|
| 过关线 | 保持现状。公开课 `score >= total` 才进下一天；自建课 `score >= 2`。不把两边收成一套 |
| 三档文案 | 删掉「答对 2 题明天穿插复习」「答对更少则换角度重讲」。页面只描述两档：全对（或自建课 2 题）进入下一天；未通过留在今天 |
| 下一天开头 | 只读拼装。进入 Day N 时，若 Day N−1 仍有未掌握错题，讲义顶部列出题干摘要。不把这些点写回讲义，不因此调用生成 |
| 公开课间隔 | 满分仍把该天知识卡间隔前进一格。未满分不再改 `interval_days` / `due_date` / 本次 `is_weak`。错题仍写错题本，复习日仍是本地明天 |
| 重测换题 | 只做自建课。一次讲义生成 3 道在用题 + 按题号对齐的 3 道备用题。未通过的交卷才把做错的位置换成尚未用过的备用题；做对的位置不动。备用用尽就保留原题，交卷不再调模型 |
| 三题分工 | 只约束**新生成**的题：概念辨析、情景判断、针对当天动手练习的决策题各一道。已入库的作者题不改 |
| 开课确认 | 确认前把总天数、难度、每日分钟、以及「未填描述/身份则按通用初学者」放到天数列表上方。确认后仍不能改某一天，不满意只能整份重生成 |
| 时钟 | 不抬 `JSON_MAX_TOKENS`、`GENERATING_TIMEOUT_SECONDS`、审查四时钟。备用题必须塞进同一次讲义生成 |

落地后更新 `CHANGELOG.md` 第二节（若首页或过关文案的当前事实变了）并新增 CHG；第四节加一行 ADR：未满分不再整组改公开课知识卡间隔，下一天开头的错题条是只读拼装。

---

## 本计划不做

- 不改 `PASS_SCORE`、不改公开课满分门控、不改自建课 2/3。
- 不重排、不拆、不删已确认大纲里的某一天。
- 不因错题自动重写今天或明天的讲义，不把错题喂进 Day N+1 的生成 prompt。
- 不给公开课（含按需生成天）做换题。公共 chunk 一改会作用到所有人；公开课判分走 LLM 对照知识点，不是对字母。
- 不加「我做完练习了」勾选，不加第五题，不加主观大题。
- 不新建考公学习计划页，不动 `study_plans`。
- 不让 `GET /lesson`、`GET /quiz`、`GET /api/today` 写库或触发生成。
- 不回溯历史交卷，不为已生成的自建课补备用题。没有备用题的旧课，未通过后仍是原题。

---

## Task 1: 未满分不再整组改公开课知识卡间隔

Files:

- Modify: `backend/app/services/ai_learning_service.py`（`_reschedule_after_quiz`）
- Modify: `backend/tests/test_quiz_progression.py` 或新增同目录下的间隔断言（优先补进现有小测测试，不新开框架）

Steps:

- [ ] 阅读 `_reschedule_after_quiz`。现行规则：满分前进一格；约 2/3 原地并标薄弱；更差回到 `REVIEW_INTERVALS` 第一档；薄弱时间隔封顶 `WEAK_INTERVAL_CAP`。
- [ ] 改为：`score >= total` 时保持前进一格，并只解除「本次测验打上的薄弱」（`chunk.is_weak` 仍保留）。`score < total` 时对本天知识卡直接返回，不写 `interval_days`、`due_date`、`review.is_weak`。
- [ ] 错题写入与 `next_review_date = 本地明天` 保持不动。`list_passed_quiz_days` 的满分判据保持不动。
- [ ] 用数据库副本断言：3/3 后间隔前进；2/3 与 1/3 后间隔、到期日、`is_weak`、`review.status` 全部与交卷前相同（现行未满分分支还会写 `status="pending"`，改成直接返回后该字段同样不再写，断言要覆盖到）。

Verify:

```powershell
cd backend
python tests/test_quiz_progression.py
```

预期：退出码 0。未满分不再把该天全部知识卡打回短间隔。

---

## Task 2: 下一天讲义顶部只读列出上一天错题

Files:

- Modify: `backend/app/services/ai_learning_service.py`（`get_lesson`）
- Modify: `backend/app/services/custom_course_service.py`（取讲义的只读返回）
- Modify: `backend/app/schemas/ai_learning_schema.py` 与自定义课讲义响应模型（新增可选字段）
- Modify: `frontend/components/ai-learning/LessonPanel.tsx`
- Modify: `frontend/components/custom-course/LessonPanel.tsx`
- Modify: `frontend/types/aiLearning.ts`、`frontend/types/customCourse.ts`
- Modify: `backend/tests/test_lesson_service.py`、`backend/tests/test_custom_course_progression.py`

Steps:

- [ ] 在两个 `GET` 讲义响应里增加 `prior_misses`：最多 3 条，每条只含 `question`（题干，截断到 80 字）和 `knowledge_point`。没有则空数组。公开课的 `knowledge_point` 取小测题知识点标题，有语义；自建课错题本里该字段存的是 `"Day N"` 字符串（见 `custom_course_service._persist_wrong_answers`），展示无意义，返回空串，前端只渲染题干。
- [ ] 公开课只查当前用户、本课模块、`similar_training.day == 当前天 - 1`、`mastery_level < 2` 的错题。自建课同样，但用 `similar_training.course_id` 加 `day`。Day 1 恒为空数组。
- [ ] 去重与截断：现行错题落库是每次交卷都 INSERT、无去重，同一天多次未通过会在错题本里留下重复题干。候选错题按自增 `id` 降序取，再按题干去重（同题干只保留最新一条），截取前 3 条。单用户单天只有个位数条，内存过滤即可，不要为此加 SQL 去重或 JSON 索引。
- [ ] 查询放在已有的讲义组装里，不新开写入口，不更新复习日，不调用 `get_lesson` 里会写 `studied_at` 的路径之外的现有逻辑（自建课若取正文的函数会写 `studied_at`，错题查询贴在那次读之后，不要为了这条再读一遍会写库的函数）。`GET /api/today` 不返回题干。
- [ ] 前端在讲义正文最上方、仅当 `prior_misses.length > 0` 时渲染一块：「上一天没稳住的点」，列出题干。不要展示正确答案。
- [ ] 单测：上一天有未掌握错题时下一天讲义带 1 条；`mastery_level >= 2` 或别的天的错题不出现；同一天两次未通过交卷后（错题本里含重复题干），`prior_misses` 无重复题干且仍 ≤3 条；两次 GET 前后错题行数与 `next_review_date` 不变。

Verify:

```powershell
cd backend
python tests/test_lesson_service.py
python tests/test_custom_course_progression.py
```

预期：退出码都是 0。看下一天讲义不会改错题到期日。

---

## Task 3: 策略说明改成两档，并停止引用旧笔记里的假承诺

Files:

- Modify: `docs/ai-learning/ai-learning-day01.md` 至 `ai-learning-day04.md` 的「学习策略说明」
- Modify: `docs/public-courses/java-basics/day-01.md` 至 `day-12.md` 的「学习策略说明」
- Modify: `backend/app/prompts/ai_learning_day_prompt.py`（`strategy` 字段说明）
- Modify: `backend/app/services/ai_learning_service.py`（`_next_action`）
- Modify: `frontend/components/ai-learning/LessonPanel.tsx`（「3 题全对即进入下一 Day」旁边补一句未通过会留在今天）
- Modify: `backend/app/prompts/custom_course_lesson_prompt.py`（若生成正文里会写策略句，与自建课 2/3 对齐；不要写三档）

Steps:

- [ ] 作者笔记里的策略段改成两句。全对那句保留「明天学什么」的主题，例如「进入下一天（类型系统）」。未全对那句写：「留在今天。错题从明天起出现在待办。进入下一天时，讲义开头会列出还没稳住的题。」删除「穿插」「重讲」「重新讲解」。
- [ ] `_next_action` 不再从策略正文里摘「答对 2 题 / 1 题或更少」那几行。满分返回「可以进入下一天」；未满分返回「留在今天，错题从明天起出现在待办」。两条都可以带上一天错题会在下一天开头出现，但不要承诺改写讲义。摘行逻辑删掉后，`strategy_text` 入参与调用点一并收掉，不留死参数。
- [ ] 生成 Day N+1 的 prompt 要求 `strategy` 只写上述两档，并写明未通过不会换讲义。硬校验仍只要求恰好 1 个 strategy 块，不解析句子。
- [ ] 自建课学员可见文案保持「答对 2 题即可进入下一天」，补上「未答对 2 题留在今天」。不把自建课写成满分。
- [ ] 入库（在 `backend/` 下，不带 `--user-id`，不带 `--rebuild`）：

```powershell
cd backend
python -m scripts.ingest_ai_learning --slug agent-learning --check
python -m scripts.ingest_ai_learning --slug java-basics --check
```

upsert 只更新公共卡。已按需生成的私有天不会被这步改写；那些天的成绩单走 `_next_action` 的新句子，不再摘旧策略行。

Verify:

```powershell
cd backend
python tests/test_quiz_progression.py
python tests/test_ai_learning_parser.py
```

预期：退出码 0。策略段仍能被解析成 1 个 strategy 块。浏览器打开 Java Day 1 与 Agent Day 1，策略段没有「穿插」「重讲」。

---

## Task 4: 大纲确认页先展示计划假设

Files:

- Modify: `frontend/components/custom-course/DraftOutline.tsx`

Steps:

- [ ] 把现有「模型假设」从天数列表下方挪到列表上方，紧挨「共 N 天 / 难度 / 资料来源」。
- [ ] 在同一块写清：总天数、每天分钟（用各天 `estimated_minutes`，不一致时写「每天不一定相同，见下方」）、难度。`description` 与 `learner_identity` 都空时加一句：「未填写课程描述和身份，按通用初学者安排。」已填写的继续回显，不要编造背景。
- [ ] `follow_up_question` 留在这块里。主按钮仍是「开始学习」，仍不能逐天改标题。天数不满意的路径仍是「重新生成」。
- [ ] 不改大纲 JSON，不改确认接口。

Verify:

```powershell
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
```

预期：退出码 0。浏览器打开一份草稿大纲，第一眼在天数列表之前看到天数和假设；点「开始学习」后的学习页行为与现在相同。

---

## Task 5: 新生成的三题分成三种角色，第三题对准练习

Files:

- Modify: `backend/app/prompts/custom_course_lesson_prompt.py`
- Modify: `backend/app/prompts/ai_learning_day_prompt.py`
- Modify: `backend/app/services/custom_course_validate.py`（`normalize_lesson`）
- Modify: `backend/app/services/ai_learning_generation_validate.py`（`_normalize_quiz`）
- Modify: `backend/tests/test_generated_day_validate.py` 与自定义课讲义校验测试（若已有 `normalize_lesson` 单测则补在原文件）

Steps:

- [ ] 两份生成 prompt 写明三题角色，顺序固定：第 1 题概念辨析，第 2 题情景判断，第 3 题必须针对当天「动手练习」里的一个做法问「这样会怎样」，而不是再考定义。仍是 A–D 单选。正文继续禁止出现答案。
- [ ] JSON 每题增加 `role`：`concept` / `scenario` / `exercise`。归一化**按位置兜底**：第 1/2/3 题分别强制归为 `concept` / `scenario` / `exercise`，模型漏写 `role` 不算失败；只有**显式给出且与位置错乱**（如第 3 题标成 `concept`）才整单拒绝，走现有生成失败路径。理由：顺序已在 prompt 与校验里固定，`role` 又验不了「第 3 题真的是决策题」的语义，缺字段就打回只会让用户白付一次生成费。
- [ ] `GET /quiz` 不下发 `role`：归一化产物本身就不含 `role`（校验完即丢弃），公开课物化成 chunk、自建课落 `quiz` 列时天然不带，避免每个取题点都记得过滤。判分、错题、召回仍按题号，不按角色。
- [ ] 不改 `docs/ai-learning/` 与 `docs/public-courses/` 里已有题目。

Verify:

```powershell
cd backend
python tests/test_generated_day_validate.py
python tests/test_custom_course_validate.py
```

预期：退出码都是 0。三题角色齐全与漏写 `role` 的样例都通过（按位置兜底）；显式错乱的样例（如第 3 题标 `concept`）被拒绝。`test_custom_course_validate.py` 已有 `normalize_lesson` 单测，改了它就必须跑。

---

## Task 6: 自建课未通过时，只换做错的那几道

Files:

- Modify: `backend/app/models/custom_course.py`（`CustomCourseLesson` 增加 `quiz_spares` JSON，默认空列表）
- Modify: `backend/app/prompts/custom_course_lesson_prompt.py`
- Modify: `backend/app/services/custom_course_validate.py`
- Modify: `backend/app/services/custom_course_service.py`（落库讲义、`submit_quiz`）
- Modify: `backend/tests/test_custom_course_progression.py`
- 部署步骤写进 CHG：`python -m scripts.sync_schema`（`create_all()` 不给已有表补列）

Steps:

- [ ] 讲义 JSON 增加 `quiz_spares`，结构与 `quiz` 相同，恰好 3 题，`role` 由归一化按位置强制对齐（第 i 道备用题的 `role` 等于第 i 道在用题），不依赖模型自觉；备用题漏写 `role` 与在用题一样按位置兜底，不拒绝。`quiz` 对外仍是 3 题。不增加一次 LLM 调用，不提高 token 上限；超长或结构不对按现有讲义失败处理。
- [ ] 新列 `quiz_spares`。旧行默认 `[]`。落库点共 3 处，都是 `row.quiz = normalized["quiz"]` 旁边加一行 `row.quiz_spares = normalized["quiz_spares"]`：`_complete_lesson_generation`（首生成写成 ready）、`revise_lesson`（按审查意见修订）、`regenerate_lesson`（整单重生成）。漏首生成 → 该天永远没有备用题，未通过永不换题（静默失效）；漏修订/重生成 → 备用题还是旧稿的，与新 `quiz` 题号错位。失败保留旧稿时备用题也不动（现有失败路径本就不落库）。修订/重生成会经 `_reset_day_quiz` 清掉该天成绩，换题条件自动回到未通过态，无需额外处理。
- [ ] `submit_quiz` 在**本次未通过**且该天此前也未通过时：对 `correct is False` 的题号，若备用列表该位仍在，用它替换 `quiz` 同一位，并删掉该位备用。做对的位置不换。本次已通过（含 2/3）不换题。已通过后再测也不换题，避免已解锁的下一天被改掉前提。
- [ ] 替换发生在这次 POST 里，插入点必须在 `_persist_wrong_answers` 与 `_persist_quiz_recalls` **之后**——这两处传的都是 `row.quiz` 同一对象引用，先改 `row.quiz` 再落错题会把新题写进错题本，正好违反下句。顺序固定为：判分 → 落错题 → 落召回 → 换题 → 返回。错题本仍按**替换前**的错题写入（学员刚答错的是旧题）。下一次 `GET /quiz` 只读到新的在用题，不含答案。备用用尽后该位保持原题。
- [ ] 换题失败不得推翻本次判分返回（与错题落库同一条，ADR D9）。
- [ ] 单测用临时空库：生成结果含 3 道备用；1 对 2 错且未通过 → 只有错的两位被换掉，对的那位题干不变，备用只剩 1 道；再错到备用用尽 → 题干不再变，且没有新的 LLM 调用；2/3 通过 → `quiz` 与 `quiz_spares` 都不变；整单重生成成功 → `quiz_spares` 随 `quiz` 一起换成新版（旧备用不残留）。

Verify:

```powershell
cd backend
python -m scripts.sync_schema --dry-run
python tests/test_custom_course_progression.py
python tests/test_custom_course_validate.py
python tests/test_custom_course_recall.py
```

预期：`sync_schema --dry-run` 能看出 `custom_course_lesson.quiz_spares` 待补列；测试退出码全部 0。`test_custom_course_validate.py` 覆盖 `normalize_lesson` 新校验；`test_custom_course_recall.py` 覆盖 `submit_quiz` 里答对题的召回——换题动了 `row.quiz`，召回归必须跑。通过的交卷不换题。

---

## 收尾

- [ ] 按 `CHANGELOG.md` 第六节写一条 CHG：过关线未改；变的是未满分的间隔、讲义顶部错题条、策略文案、自建课备用题。验证只留命令和一行结论。
- [ ] Task 5/6 落地后用真实生成实测一次 token 消耗与耗时，对照 `JSON_MAX_TOKENS=16384` 与单次生成上界 ≈240s（锚点：11223 token ≈ 55s）。备用题 +3 题约 +1000~1500 token，三题角色约束还会推高 reasoning token，「没抬时钟」不等于有余量——实测值写进 CHG 验证行；若逼近任一上界，按 ADR D23 一并复核时钟与前端轮询，而不是事后救火。
- [ ] 第四节 ADR 加一行，不要在 CHG 正文再写一遍长决策。
- [ ] 浏览器走完：Java 或 Agent 的策略段、自建课大纲假设块、自建课答错后留在当天且错题被换掉、进入下一天时顶部能看到上一天的错题且没有答案。
