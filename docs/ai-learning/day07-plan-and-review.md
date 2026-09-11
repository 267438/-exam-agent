# Day 7 · 计划与错题闭环

> 学习日 Day 7（`exam-agent-repair` track）。规则见 `docs/ai-learning/00-learning-contract.md`。

---

## 一、今天要修的问题

修复前这两个接口是**真的空壳**：

```python
# backend/app/api/plan.py
@router.post("/generate")
async def generate_plan():
    """生成学习计划（骨架，待实现）。"""
    return {"message": "学习计划生成功能开发中，敬请期待。"}
```

```python
# backend/app/services/plan_service.py
def generate_plan(self, request: dict) -> str:
    return "学习计划生成功能开发中。"
```

也就是说：Prompt 里写着「长期陪伴、记住高频错因」，但**没有任何一条计划或错题能被查出来**。
`/api/review/analyze` 同理。

---

## 二、动手改动

| 文件 | 改动 |
|---|---|
| `backend/app/repositories/study_plan_repository.py` | 真读写：`get_by_user_id(user_id, limit)`（最新在前）、`save(user_id, data)` |
| `backend/app/repositories/wrong_question_repository.py` | 真读写：同上 |
| `backend/app/services/plan_service.py` | `generate_plan()` = 读档案 → 补字段 → 调 LLM → 落库；新增 `get_recent_plans()` |
| `backend/app/services/review_service.py` | `analyze()` = 拼题面 → 调 LLM → 抽错因 → 落库；新增 `get_recent_reviews()` |
| `backend/app/services/router_service.py` | 按模块注入「最近 3 条计划摘要」/「最近 5 条错因」 |
| `backend/app/api/plan.py` | `POST /generate`（真实现）、`GET /list` |
| `backend/app/api/review.py` | `POST /analyze`（真实现）、`GET /list` |
| `backend/app/schemas/plan_schema.py` | 请求加 `user_id` / `user_request`；响应加 `plan_id` / `profile_used`；新增列表 schema |
| `backend/app/schemas/review_schema.py` | 请求加 `user_id`；响应加 `error_type` / `question_id`；新增列表 schema |

### 三条设计取舍

1. **Agent 只返回文本，保存动作留在 service。** 这是重构计划任务 8 的原始约束，
   本次执行不改：`PlanningAgent.run()` 里没有一行数据库代码。
2. **错因抽取允许粗糙。** 在 `【错误原因】` 小节里找 6 个标准分类关键词，取**文本位置最靠前**的那个
   （模型通常把主因写在前面）；小节里没有关键词时，只有「短标签」（≤ 12 字）才被采纳，
   否则存 `"未分类"`。**不上 JSON mode**——第一期宁可粗糙也不猜，更不让一句长描述污染错因列。
   实测被这条规则救过一次：真实输出的小节首行是「主要归为两类，按可能性排序：」，
   按旧规则会把这句话当成错因存进库；新规则正确抽到「计算错误」。
3. **注入有硬上限。** 计划 3 条、错因 5 条、每条摘要 60 字，总附加文本约 1000 字，
   防止把上下文窗口塞满（这条写进了 `router_service.py` 的常量）。

---

## 三、验收命令

```bash
cd backend
python tests/test_plan_review_api.py
```

期望输出：`6/6 通过`（脚本用固定文本桩替换模型调用，数据库指向临时目录）。

真实 key 手工验证：

```bash
curl -X POST http://127.0.0.1:8000/api/plan/generate -H "Content-Type: application/json" -d "{\"target_exam\":\"省考\",\"user_request\":\"帮我制定两周计划\"}"
curl http://127.0.0.1:8000/api/plan/list

curl -X POST http://127.0.0.1:8000/api/review/analyze -H "Content-Type: application/json" -d "{\"question\":\"工程题\",\"user_answer\":\"5天\",\"correct_answer\":\"6天\",\"module\":\"行测\"}"
curl http://127.0.0.1:8000/api/review/list
```

期望：`/list` 能查到刚落库的记录（`total ≥ 1`）。

---

## 四、小测（3 题）

1. 为什么保存动作放在 `PlanService` 而不是 `PlanningAgent`？破了这条约束会有什么后果？
2. `extract_error_type()` 的三级兜底是什么？最后一档为什么返回 `"未分类"` 而不是让模型「再猜一次」？
3. 聊天注入为什么给计划 3 条、错因 5 条，而不是全量注入？

---

## 五、掌握门槛

**`/api/plan/generate` 与 `/api/review/analyze` 各落库一行，且 `GET /list` 能查出来。**

实测（2026-09-10）：

```text
python tests/test_plan_review_api.py  → 6/6 通过
  test_plan_generate_and_list         → PASS（plan_id 非空，/list total≥1）
  test_review_analyze_and_list        → PASS（error_type=计算错误，/list total≥1）
  test_rows_actually_in_sqlite        → PASS（直接查 SQLite 计数）
  test_chat_injects_recent_plans_and_errors → PASS（system prompt 含【历史学习计划】【近期错因】）
  test_chat_still_works_without_profile     → PASS（无档案回归）
```

达标后翻页：

```bash
python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/day07-attempt.md --repo-check-passed
```
