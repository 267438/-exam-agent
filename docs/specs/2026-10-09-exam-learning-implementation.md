# 考公专项实现契约

2026-10-09 用户授权按原设计实施。工程顺序：内容/输入契约 → 后端闭环 → 前端 → 可选教练。
设计原稿：[河南专项闭环设计](2026-10-09-exam-learning-design.md)。实现入口 `/exam`，任务页 `/exam/tasks/{id}`。

## 当前实现

三张独立表 `exam_plan/task/attempt`：用户最多一个active计划；任务键、作答键与每任务题号唯一。
计划是可执行快照，需显式预览再确认；每周一个核心方法，地图覆盖读表单位、增长关系、基期反求。
预算是上限，不为凑满时长重复微课；题不足减少任务。复习优先原到期日，每天最多预算的1/3，完成后刷新也不重置已用额度。
60→20分钟默认5分钟回忆、10分钟练习、5分钟总结；已完成与已开始任务占用预算，不能覆盖历史内容。
未开始任务取消另计；恢复或下周确认新建计划并替换旧计划，已开始/暂停任务沿用ID与内容，调整历史延续。
下周可以提前预览，当前周结束后才能确认替换，避免提前取消本周任务。中断至少7天建议可选3题起点检查：5分钟替代当天未开始回忆，已用时间继续计入恢复预算。

GET catalog/today/progress/tasks以及首页聚合全部只读，既不播种也不月切记账。未来任务、被预算移出的任务不能绕过今日清单直接开始。
题目快照保留在私有任务中，未提交只投影题干/选项/来源，答案在提交或主动揭晓后才返回。
独立首答、辅助、重复、跳过、争议分别记录；窗口14天，至少8题且跨2组才讨论稳定表现，≥24小时的首次无提示复习另计。
同题数字变化只报告近迁移。复习间隔1/3/7/14天，失败回到次日，提示或重复不晋级；无新题只记回忆，迁移未测。
错因默认待确认，提交后自报作为注解保存，原始attempt不覆盖；普通错题本人工掌握标记不进入专项证据。
归档用savepoint，失败保留成绩，使用原提交键可补齐。所有按ID访问先按属主过滤，他人ID返回404。

## HTTP契约

后端 `/api/exam`，浏览器仅经同源 `/api/proxy/exam`，沿用httpOnly Cookie。

| 方法/相对路径 | 输入与结果 |
|---|---|
| GET catalog / today / progress / tasks/{id} | 范围、今日预算、证据、无答案任务；无计划为not_started |
| POST diagnostics | idempotency_key、count=12或3；入门12题可暂停/只答部分，已开计划可做5分钟3题起点检查，重复请求恢复任务 |
| POST plans/preview | target：河南省考、可未知年度/职位、每日20–120分钟、一周7个0或20–120分钟、是否学过 |
| POST plans/confirm | target + basis + idempotency_key；重算依据，事务保存一周，无隐式生效 |
| POST tasks/{id}/start | 幂等开始，日期和今日预算由服务端校验 |
| POST tasks/{id}/actions | action=pause/resume/recall/complete，text可选；题目任务必须全部交答或明确跳过 |
| POST tasks/{id}/attempts | submission_id、question_id、answer或skipped、列式/信心/有效耗时/自报错因；返回persisted、固定判分与任务 |
| POST tasks/{id}/attempts/{qid}/reflection | error_reason；已提交题的用户注解，不覆盖对错 |
| POST tasks/{id}/hints | question_id、level1/2提示或3揭晓；记录辅助 |
| POST tasks/{id}/coach | question_id、message；一次显式AI调用，标AI解释 |
| POST plans/{id}/adjust | mode=preview/confirm；time/recover/next_week，daily_minutes、expected_revision；确认另带basis和幂等键 |

严格输入拒绝额外user_id/score/题版本。409表示状态、预览或版本冲突；404不泄漏他人资源；503表示核验内容未发布；429额度不足；502解释失败。
教练仅接纯数据：本题依据、对应微课、明确目标、剩余预算、最近2次同技能错误；单轮、输出2048 token上限、SDK max_retries=0、用途exam_coach。
固定学练不调用模型。失败保留输入和作答，费用未知；不自动重试。不新增流式会话、在线出题、后台付费生成或第三方依赖。

## 前端与部署

今日/本周/地图/记录，诊断续做、回忆后揭题、分级提示、暂停恢复、错因确认、减量预览和历史记录已接入。
单题草稿存sessionStorage，键含用户/任务/题版本，24小时过期，登出清理。恢复/暂停/失焦的计时不作为速度证据，网络失败沿用提交键。
手机教练默认折叠，桌面宽屏并列。无核验内容时显示待人工发布，开始动作禁用；不伪造可用课程。

新增三表及索引由启动create_all建立，未改旧列；正常部署仍按start.bat先自检/sync_schema。新表的唯一约束不依赖sync_schema补列。
正式内容需真实人工审核后CLI发布，详见[内容维护](../public-courses/henan-data-foundations/README.md)。目前待审60题可通过算术检查，但不等于人工审核。
原设计的3天人工内容观察、20个真实教练样例与14天自用效果评估仍需实际进行，自动回归不替代这些结果。
