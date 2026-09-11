# Day 1–4 → 本仓库对照桥

> 目的：**不重写四篇 Java 长文**，用一张表把旧课的知识点映射到 `backend/` 的真实文件与缺口上。
> 读完这张表，你应该知道「下一步改哪个 Python 文件」，而不是再背一遍概念。
>
> 旧课文（`ai-learning-day01.md` ~ `ai-learning-day04.md`）保留在原处，**降级为参考阅读**。

---

## 一、对照表

| 旧课知识点 | 本仓库对应位置 | 当前缺口（修复目标） |
|---|---|---|
| Prompt Engineering / Few-shot | `backend/app/prompts/`、`backend/app/services/prompt_service.py` | 无 Few-shot、无版本评测 |
| Token / 滑动窗口 | `backend/app/services/router_service.py`（`max_history_turns`）、`backend/app/memory/session_memory.py` | 无摘要、无 Token 估算 |
| API 重试 / 流式 | `backend/app/services/llm_service.py` | 无重试分类；`stream` 参数被忽略 |
| Agent 循环 / 工具 / 终止条件 | `backend/app/agents/orchestrator_agent.py` | 单次 LLM 调用，无循环、无工具、无终止判据 |
| 上下文管理三策略 | `backend/app/services/router_service.py` | 只有「截断」一种，缺摘要与检索 |
| Embedding / RAG / 向量检索 | `backend/app/services/material_service.py` | 占位（`"功能开发中"`） |
| 错误分类与重试 | `backend/app/services/llm_service.py` | 修复后：401 / 503 / 500 三类，见下 |
| 采样参数（temperature） | `backend/app/services/llm_service.py` | 修复前全局 `0.7`；修复后按模块路由 |

### 修复计划落地后，本仓库新增的对应关系

| 学习日 | 课文 | 本仓库落点 |
|---|---|---|
| Day 5 | `day05-shared-runtime.md` | `backend/app/agents/runtime.py` + `llm_service.TASK_TEMPERATURE` |
| Day 6 | `day06-profile-memory.md` | `backend/app/models/learning.py` + `api/profile.py` + prompt 注入档案 |
| Day 7 | `day07-plan-and-review.md` | `api/plan.py`、`api/review.py` + 两个 repository + 聊天注入 |
| Day 8 | `day08-eval-and-next.md` | `backend/tests/eval/golden_set.json`、`run_smoke.py`、`tests/test_prompt_service.py` |

---

## 二、对照题（3 题）

> 要求：答案必须**能指向具体文件与函数**，不接受「用 Prompt 管理上下文」这种抽象回答。

**题 1**　现在六份专项 Agent 的 `run()` 各抄了一份消息拼装逻辑。修复后，这段逻辑收敛到哪个新文件？
六份 `run()` 各自还剩几行？

**参考答案**：收敛到 `backend/app/agents/runtime.py` 的 `run_chat_agent(module, user_input, context)`。
六份 `run()` 各剩 2 行（`from app.agents.runtime import run_chat_agent` + `return run_chat_agent("<模块>", user_input, context)`）。
对照检查命令：

```bash
cd backend
grep -n "def run" app/agents/*.py
```

**题 2**　「行测解析」和「申论批改」现在共用同一个采样温度。修复后它们分别是多少？在哪一个文件里定义？

**参考答案**：行测 `0.2`、申论 `0.3`，定义在 `backend/app/services/llm_service.py` 的 `TASK_TEMPERATURE`；
调用方未显式传 `temperature` 时按 `module` 取值。

**题 3**　学习者档案（目标考试 / 薄弱模块）修复前后分别存在哪里？Prompt 是怎么「看到」它的？

**参考答案**：修复前不存在（`app/repositories/profile_repository.py` 是 `return None` 的骨架），
Prompt 里还写着「你需要逐步记住…当前版本暂未持久化记忆」这种自相矛盾的话。
修复后存档在 SQLite 表 `user_profiles`（模型 `backend/app/models/learning.py`），
由 `api/chat.py` 取 `user_id` → `router_service.route_chat` 读档案放进 `context["profile"]`
→ `prompt_service.build_system_prompt(module, stage, profile)` 渲染成 `【学习者档案】` 段，追加在 system prompt 末尾。
