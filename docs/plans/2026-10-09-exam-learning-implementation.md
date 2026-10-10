# 河南省考资料分析专项实施计划

状态：2026-10-09 工程MVP已实现并验证；2026-10-10 用户确认人工审核通过，已发布全部60题与3节微课；自用观察仍待实际验证。

目标：可选专项完成诊断、规则计划、学练、延迟复习、周检与显式调整；不替代原课程门控。

架构：Next.js 页面经同源 BFF 调用 FastAPI；新增 exam_plan/task/attempt 三表，仓储负责属主过滤、事务与幂等。只读版本化内容包与人工发布清单分离；规则排程与固定判分无需模型，AI 教练仅显式调用。

## 1. 内容与接口契约
- [x] 新增 `docs/public-courses/henan-data-foundations/` 三节微课、60 道原创待审题与独立算术依据。
- [x] `backend/app/services/exam_content.py` 校验结构、答案唯一性、审核清单与内容哈希。
- [x] `backend/scripts/exam_content.py` 提供检查与真实审核者发布命令，不虚构人工记录。
- [x] `backend/app/schemas/exam_schema.py` 明确输入、状态、版本、幂等键与结果。

## 2. 后端闭环
- [x] 新增 `models/exam_learning.py`、`repositories/exam_repository.py`、`services/exam_rules.py`、`services/exam_learning_service.py`、`api/exam.py`。
- [x] 确认计划事务创建一周任务；开始/暂停/回忆/提示/逐题提交只走 POST。
- [x] 提交保存题目快照、判分与延迟任务；重复/提示/跳过/争议不计独立迁移。
- [x] 时间减量、漏学恢复、下周预览与版本冲突；已开始与已完成内容保持。
- [x] 首页增加只读 `exam_session`，错题归档保持人工自评与专项证据分离。

## 3. 前端接入
- [x] 先阅读本地 Next.js 页面、组件边界与数据修改指南。
- [x] 新增 `/exam` 与 `/exam/tasks/[id]`、类型与 service；沿用现有原语和顶栏。
- [x] 实现入门、周预览确认、今日训练、地图、记录、单题、回忆、反馈与教练。
- [x] 未提交草稿按用户/任务隔离，登出清理；提交失败保留原幂等键。

## 4. 教练、审查与交付
- [x] 新增只接收纯数据的 `ExamCoachAgent`，固定输出上限、关闭 SDK 自动重试、复用 usage_scope。
- [x] 临时内容包/空库运行 HTTP 与规则测试：14 天、60→20 分钟、漏学、7 天中断、耗尽、409、A/B 404、读取不写、并发幂等、答案隐藏、模型超时/额度。
- [x] 运行 `python -B tests/test_exam_learning.py` 和 `powershell -ExecutionPolicy Bypass -File scripts/verify.ps1`，均退出码0；质量门旧测试答案硬编码问题已定位修复。
- [x] 审查本次新增与集成差异，记录 CHG-064/ADR D47、接口说明、实际验证结果和人工审核待办。

另完成真实Cookie/BFF验收与桌面/手机浏览器检查，详见[验收记录](../reviews/2026-10-09-exam-learning-review.md)。2026-10-10正式内容已按用户人工审核确认发布，详见[内容发布说明](../public-courses/henan-data-foundations/README.md)；真实教练样例与自用观察仍待实际验证。

不自动执行真实付费模型、Git 提交/推送或人工题库审批；不把两周自用观察当作已完成验证。
