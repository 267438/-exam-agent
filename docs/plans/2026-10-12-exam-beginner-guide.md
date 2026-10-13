# 考公小白须知实施计划

> 目标：在考公专项里增加一页只读的「小白须知」，讲清河南省考流程、报考事项和选岗方法。未确认训练计划的人也能看。阅读不产生今日待办，不记完成或掌握。

架构：须知与资料分析题包分开，放在 `docs/public-courses/henan-exam-guide/`。`GET /api/exam/guide` 只读该包，不额外注入业务数据库会话，不调用模型；沿用 `get_current_user` 的认证仍会只读查询用户。未人工发布时接口返回空小节和空事实表。2026 年度报名和笔试日期已过，日期只作为理解流程的例子，由服务端按上海日期计算 `cycle_status`。

验证：在 `backend/` 使用仓库虚拟环境运行 `tests/test_exam_guide.py`、`tests/test_exam_learning.py`；在仓库根目录执行 `powershell -ExecutionPolicy Bypass -File scripts/verify.ps1`。具体命令见 Task 4。浏览器核对入口、空态或已发布正文，以及首页待办不因阅读须知改变。

本计划不实现职位检索、报录比查询、进面分预测、国考或事业单位说明，也不把须知写进教练上下文。

---

## 设计评审结论（2026-10-12 修订）

方案可行：独立固定内容包、认证后的只读页和人工发布机制均能沿用当前架构，无需数据库迁移或新增依赖。实施前必须采用本次修订后的政策来源、发布过滤和回归要求。

原稿的报名、缴费与改报时间漏掉后续官方通知，现已修正。其余年度事实仍需在发布前逐条人工核对；本次访问河南省人事考试中心首发公告页面超时，不能把整张事实表标记为已全部核验。结构和关键词检查只验证内容约束，不证明政策准确性。

本文件中的实施步骤已完成。2026-10-12，审核者 `fdd` 在本次对话中确认人工审核完成并明确授权发布，正式 `release.json` 已通过 CLI 写入。浏览器已用合成登录与接口响应核对四种页面状态、两处入口和手机布局；真实登录后的线上页面仍需在实际运行环境核对。

## 已定边界

- 只写河南省考。开头说明不是国考、事业单位或选调。
- 选岗只教读表顺序：硬条件、开考比例、报录比不等于进面难度、生活约束。不返回职位代码，不排序推荐。
- 正文是固定 JSON，不由模型生成。资格判断以招录机关和当年公告为准，页面保留这句免责声明。
- 沿用 ADR D47 的人工发布：仓库可以提交 `guide.json`，但没有匹配哈希的 `release.json` 时，页面对用户只显示「尚未核对发布」。代理不得代填审核人。
- 登录用户无需诊断或确认计划即可阅读，须知也不依赖资料分析题包是否发布。只读须知服务不接收用户身份或数据库会话。
- 预期登记为 CHG-071、ADR D53。若实施时编号已被占用，顺延，不复用。

## 内容契约

`guide.json` 顶层字段：

- `exam` 固定为 `河南省考`
- `edition` 固定为 `2026`
- `title` 为 `考公小白须知`
- `official_home` 为 `http://www.hnrsks.com`
- `reference_after` 为 `2026-03-15`。上海日期晚于该日时，`cycle_status` 为 `past`，否则为 `current`；这里只区分本页报名、笔试日期是否已过，不表示整个招录流程结束，也不承诺当前能报名
- `disclaimer` 写明：本页不是报名依据
- `sections` 顺序固定为 `which-exam`、`flow`、`eligibility`、`choose-position`、`after-choice`
- `facts` 为带出处的年度事实。每条含 `id`、`text`、`source_label`、`source_url`、`published_on`

小节字段为 `id`、`title`、`paragraphs: string[]`、`bullets: string[]`、`steps` 和 `fact_ids: string[]`；不用的数组为空。每个步骤包含 `title`、`text`、`fact_ids: string[]`。小节级引用用于资格、选岗等非步骤内容，步骤级引用用于流程节点。小节和事实的标识须唯一，全部 `fact_ids` 只能引用已定义事实，每条事实至少被一个小节或步骤引用；允许同一事实被多个位置引用。前端在引用位置附来源，避免只在页面末尾堆一份事实表。

事实依据河南省公务员局首发公告及后续官方通知。后续通知明确调整的事项采用调整后的安排，并引用对应通知；未变更事项继续引用首发公告。`published_on` 使用公告署名日期，不使用转载页面的更新时间。允许招录主管机关、官方考试机构或政府网站的官方转载，不能用培训机构整理页替代政策依据。

- [2026-01-05 首发公告](http://www.hnrsks.com/sitesources/hnsrskszx/page_pc/hnstykslygwyzl/dnzkgg/article197f077a15884b4dbfa18ee21e68319f.html)：未变更的资格、考试及录用规则。
- [2026-01-12 顺延通知](https://www.hnrsks.com/sitesources/hnsrskszx/page_pc/hnstykslygwyzl/dnzkgg/article55bae2437584443fa42859ae3fc6a828.html)，可核对的[洛阳市人事考试中心转载](https://www.lysrsks.com/index/news/detail.html?id=2241)：报名截止改为 1 月 14 日 17:00，确认缴费及改报时间同步顺延 48 小时。
- [2026-01-26 核减取消职位公告](https://www.hnrsks.com/sitesources/hnsrskszx/page_pc/hnstykslygwyzl/dnzkgg/article3a0319169f7948da8f85917e5baec4a3.html)，可核对的[西峡县政府转载](https://www.xixia.gov.cn/2026/03-04/1388733.html)：取消职位改报截止为 1 月 28 日 17:00。

应写入的年度事实如下。以下仍是待人工核对的内容清单，不能无依据改写数字或省略适用条件；如后续官方通知修正事实，应更新正文和出处，再重新审核发布，不把旧值写成永远不可修改的校验常量。

| id | 可写进正文的事实 |
|---|---|
| `recruit-plan` | 计划录用 10429 人，职位表为附件 1 |
| `age` | 一般为 18 周岁以上、38 周岁以下；除对年龄有特殊要求的职位外，2026 年应届硕士、博士研究生放宽到 43 周岁以下。具体出生年月范围按公告原文核对，不由页面计算报考资格 |
| `education` | 大学专科及以上，仍须符合职位的学历学位要求；普通高等学校 2026 年应届毕业生应于 2026-07-31 前取得毕业证（学位证），并以即将获得的最高学历报考；其他报考者一般应在报名前取得相应学历（学位），特殊情形按原文核对 |
| `one-position` | 每名报考者限报一个职位 |
| `register-window` | 报名 2026-01-06 09:00 至 2026-01-14 17:00，经河南政务服务网身份认证；截止时间以 2026-01-12 顺延通知为依据 |
| `prelim-not-qualification` | 资格初审通过不等于符合职位条件；初审通过后在普通报名环节不能改报，后续职位取消后的重新选报另按公告办理 |
| `pay-window` | 确认缴费 2026-01-18 09:00 至 2026-01-22 17:00；依据 2026-01-12 通知，在首发公告窗口基础上顺延 48 小时 |
| `exam-fee` | 笔试考务费每科 30 元，依据首发公告；减免等特殊情形按原文办理 |
| `open-ratio` | 一般职位缴费人数与计划录用人数不低于 5:1；原连片特困地区重点县、国家扶贫开发重点县和省定扶贫开发工作重点县的乡镇职位（不含城关镇）可放宽到 3:1；不足则核减直至取消 |
| `reselect-window` | 职位被取消的，可在取消职位公告发布后至 2026-01-28 17:00 重新选报其他职位，不得报考已公布的取消职位；依据 2026-01-26 公告 |
| `ticket-window` | 准考证打印 2026-03-09 09:00 至 2026-03-15 09:30 |
| `written-schedule` | 行测 2026-03-14 09:00–11:00；申论当日 14:00–16:30；公安专业科目 2026-03-15 09:00–11:00 |
| `written-score` | 行测、申论各 100 分；笔试成绩为行测 50% 加申论 50%。市级以上与县级以下分别命题 |
| `police-score` | 公安机关人民警察职位另考公安专业科目；笔试成绩为行测 40%、申论 30%、专业科目 30% |
| `score-window` | 2026 年 4 月上旬查询本人笔试成绩和报考职位名次 |
| `interview-ratio` | 一般按拟录用人数 3:1，由笔试成绩从高到低确定面试人选 |
| `interview-window` | 首发公告拟将面试安排在 2026 年 4 月下旬，具体安排以面试通知或招录机关公告为准；如写“递补只进行一次”，须核对并注明它属于面试资格确认环节，不扩展为全流程规则 |
| `total-score` | 考试总成绩等于笔试成绩加面试成绩 |
| `police-fitness` | 人民警察职位须体能测评。监狱系统安排在面试前，其他警察职位安排在面试后、体检前 |
| `service-years` | 新录用公务员最低服务年限为 5 年（含试用期） |

选岗小节必须同时出现这些原句，校验器做字符串包含检查：`不提供职位检索`、`不预测能否进面`、`5:1`、`3:1`。全文禁止出现：`推荐你报`、`适合报考`、`预计进面`、`报录比约为`、`冲稳保`、第三方进面分或报名人数。不得粘贴公告全文。定向岗位、法律职业资格、回避情形只提示「以公告和职位表原文为准」。

关键词检查用于约束本页定位，不能替代人工检查同义表述、政策条件和数字出处。资格清单须写明“这里只帮助对照，是否符合条件由招录机关按当年公告和职位表判断”，不将一般条件作为资格承诺。

`GET /api/exam/guide` 响应字段为 `exam`、`edition`、`title`、`official_home`、`disclaimer`、`available: boolean`、`notice: string`、`cycle_status: "current" | "past"`、`cycle_note: string`、`sections` 和 `facts`。前端新增对应类型与 `getExamGuide()`。未发布时只返回固定的页面元信息，`sections=[]`、`facts=[]`、`notice="须知尚未人工核对发布"`；不能只清小节却把待审事实送到浏览器。已发布时返回完整小节和事实，`notice` 为空。响应不包含审核者信息或原始发布记录。

`past` 时接口固定返回：

`2026年度报名和笔试日期已过。下面的日期只帮助理解流程，不能当作下一次报考时间；不表示整个招录流程已结束。`

`current` 时返回：

`以下日期只适用于 2026 年度。下一年度以河南省人事考试中心新公告为准。`

---

## Task 1: 须知内容包

Files:

- Create: `docs/public-courses/henan-exam-guide/guide.json`
- Create: `docs/public-courses/henan-exam-guide/README.md`
- Create: `backend/app/services/exam_guide.py`

Steps:

- [x] 按上一节写入五个小节和事实表。`which-exam` 说明只覆盖河南省考。`flow` 按报名、缴费、核减改报、准考证、笔试、成绩、面试、体检考察、公示排列，并把对应 `fact_ids` 挂到步骤上。`eligibility` 用清单列出国籍、年龄、学历、专业目录、基层经历和「限报一个职位」。`choose-position` 按硬条件、开考比例、热度不等于分数、乡镇与体能约束排列，并写明本页不检索职位。`after-choice` 说明行测含资料分析，现有专项只练这一块，链回 `/exam`。
- [x] `exam_guide.py` 提供 `digest`、`validate_guide`、`ExamGuide.load` 和 `public_guide`。哈希采用与既有题包相同的 JSON 规范化规则（键排序、紧凑分隔符、UTF-8），但须知服务不导入题包模块。发布记录为整包 `sha256`、`human_reviewed`、`reviewer`、`reviewed_at`；仅在哈希匹配、`human_reviewed is True`、审核人去掉空白后非空、审核时间为带时区的合法 ISO 时间时，`available` 才为真。
- [x] 发布记录缺失、JSON 损坏、字段不合法或哈希失配均按未发布处理，清空小节和事实。内容包缺失、JSON 损坏或结构校验失败时，端点返回 503，`detail` 为 `须知内容暂不可用`，服务记录诊断日志，不返回文件路径或原始内容。须知加载不放到全应用启动门控中，不影响训练接口。
- [x] 用 `zoneinfo.ZoneInfo("Asia/Shanghai")` 取日期，与 `reference_after` 比较得到 `cycle_status` 和固定 `cycle_note`。纯函数允许测试注入日期，API 不新增日期查询参数。不导入题包，不读取数据库，不在运行时抓取公告或写文件。
- [x] README 写明检查命令、发布命令、逐条核对首发公告与后续通知的要求，以及「结构校验通过不等于人工审核」。不要创建正式 `release.json`。

## Task 2: 只读接口与发布脚本

Files:

- Modify: `backend/app/api/exam.py`
- Create: `backend/scripts/exam_guide.py`

Steps:

- [x] 增加 `GET /guide`，依赖 `get_current_user`，不额外注入 `get_db`，不依赖训练计划或题包发布状态。返回 `public_guide()`。认证会话仅用于既有用户查询，须知服务不接收会话或 ORM 对象。
- [x] 脚本默认只做 `validate_guide`。`--publish` 必须同时有非空 `--reviewer` 和 `--confirm-human-review`，否则非零退出。发布写入整包 SHA256、审核人和带上海时区的审核时间，先写同目录临时文件再原子替换 `release.json`。代理不得代填审核人或执行正式发布；合成发布记录只用于临时目录测试。
- [x] 确认 BFF 白名单已包含 `exam`，不要改 `frontend/app/api/_lib/backend.ts`。
- [x] 不改 `today_service.py`、`exam_content.py`、教练和聊天提示词。

## Task 3: 须知页面与入口

Files:

- Create: `frontend/app/exam/guide/page.tsx`
- Create: `frontend/components/exam/ExamGuide.tsx`
- Modify: `frontend/services/examService.ts`
- Modify: `frontend/types/exam.ts`
- Modify: `frontend/components/exam/ExamEnrollment.tsx`
- Modify: `frontend/components/exam/ExamDashboard.tsx`
- Modify: `frontend/components/layout/PageBand.tsx`

Steps:

- [x] 写页面前先读 `frontend/node_modules/next/dist/docs/` 中与页面、元数据有关的说明。页面保持 Server Component 导出 metadata，并调用 `verifySession()`；交互放在客户端组件。沿用现有 `Card`、`Banner`、`Link`。
- [x] `/exam/guide` 卷首标题为「小白须知」，副标题为「河南省考流程与选岗方法」。顶栏「考公专项」在该路径下保持激活，现有 `p.startsWith("/exam/")` 已覆盖。
- [x] 客户端仅经 `getExamGuide()` → `requestJson("exam/guide")` → 同源 BFF 取数，沿用既有 401 处理。区分加载中、请求失败可重试、未发布和已发布四种状态。未发布时只显示核对提示和返回 `/exam`；失败态不显示缓存的旧正文。已发布时先显示免责声明，再显示 `cycle_note`，然后按五个锚点渲染小节，引用事实就近附来源名称、发布日期和外部链接。
- [x] 未开计划的入门页增加「先看小白须知」。已开计划的训练页增加文字链接「报考流程与选岗方法」。链接不绑定题包可用性、诊断或计划确认条件；直接访问 `/exam/guide` 也能阅读。不新增训练页签，不把它放进今日任务。
- [x] 页底统一提供「返回考公专项」链接至 `/exam`，由该页现有状态决定显示入门页或今日训练。须知页不额外查询训练状态，阅读过程不调用任何训练 POST 接口。

## Task 4: 回归测试

Files:

- Create: `backend/tests/test_exam_guide.py`
- Modify: `backend/tests/test_exam_learning.py` 扩展现有只读断言及已确认计划场景

Steps:

- [x] `test_exam_guide.py` 仅测试内容、纯函数及发布脚本，直接校验仓库里的 `guide.json`：五个小节顺序、事实表完整、标识唯一、引用存在且无孤儿事实、禁止语不存在、选岗原句存在。构造无效副本验证校验器确实拒绝。关键词通过不能记为政策事实已审核。
- [x] 临时目录加合成发布记录后，上海日期 2026-10-12 得到 `past` 和固定过期说明；2026-01-07、阈值当日 2026-03-15 得到 `current`；次日 2026-03-16 得到 `past`。覆盖 UTC 2026-03-15 16:00 对应上海次日零点，日期不随机器时区变化。
- [x] 覆盖正文改一个字后哈希失配、缺失发布记录、损坏 JSON、缺失审核字段、空白审核人、非法时间和 `human_reviewed` 为字符串等情形；均 `available=false`，且 `sections`、`facts` 同时为空。覆盖内容包损坏的受控错误。发布脚本缺少任一确认参数须非零退出且不写清单；完整合成参数仅在临时目录验证发布和重新审核行为。
- [x] HTTP 回归放入 `test_exam_learning.py`，复用它已经配置好的 `tests/business_fixture.py` 临时 PostgreSQL 库、账号和客户端，不从其他测试模块导入夹具，以免重复初始化数据库。将须知内容和合成发布记录放在独立临时目录。未登录 GET 返回 401；未发布返回 200 空正文；已发布返回 200 完整正文；内容包损坏返回 503，其他专项 GET 仍可用。
- [x] 未开启计划：连续读取 guide、catalog、today、progress 和 `/api/today`，用户表及 `exam_plan`、`exam_task`、`exam_attempt` 完整数据快照不变，首页待办不含 `exam_session`；题包未发布时已发布须知仍可读。已开启计划：比较阅读前后的上述表及首页待办，既有计划、任务、作答和 `exam_session` 不变，不新增待办。
- [x] 功能实施后在 `backend/` 执行下列两条定点回归，预期退出码均为 0：

```powershell
../.venv/Scripts/python.exe -B tests/test_exam_guide.py
../.venv/Scripts/python.exe -B tests/test_exam_learning.py
```

- [ ] 在仓库根目录运行统一质量门，预期退出码为 0：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

- [ ] 浏览器：未开启和已开启计划的账号均能从 `/exam` 进入须知再返回；桌面和手机宽度能读完五个小节或看到未发布空态，来源链接可操作；加载失败可以重试，登录失效沿用既有跳转；阅读前后首页待办不变。未发布时不要为了截图临时提交正式 `release.json`。

## Task 5: 登记决策

Files:

- Modify: `CHANGELOG.md`

Steps:

- [x] 功能实施并验证后再登记；实施时重新检查 CHG/ADR 编号。本次仅修订计划，不提前写成已上线能力。
- [x] 第二节考公专项一行补上：小白须知是可选只读页，人工发布后才显示正文；2026 报名及笔试日期已过后仅为流程例子；不进今日待办。
- [x] 第四节增加 ADR D53：须知与资料分析训练分开，固定内容人工发布，只解释河南流程和选岗方法。否决项写明职位库、实时报录比和模型生成政策。
- [x] 第三节按模板写 CHG-071，20–40 行。验证只留上述命令、退出码和一行结论。遗留写：正式 `release.json` 待用户核对正文后发布；不需要数据库迁移。

人工发布不在本计划的实施步骤里。用户核对 `guide.json` 后，由用户在 `backend/` 执行：

```powershell
../.venv/Scripts/python.exe -B -m scripts.exam_guide --publish --reviewer "实际审核者姓名" --confirm-human-review
```
