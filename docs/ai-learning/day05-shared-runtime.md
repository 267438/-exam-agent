# Day 5 · 共用 Agent 运行时与温度路由

> 学习日 Day 5（`exam-agent-repair` track）。规则见 `docs/ai-learning/00-learning-contract.md`。
> **本日的产出是仓库里的代码改动，不是概念长文。**

---

## 一、今天要修的问题

### 问题 1：六份 `run()` 各抄了一份同样的代码

修复前 `backend/app/agents/` 下的 `general/practice/essay/planning/review/material` 六个文件，
每个都有一份**逐字相同**的拼装逻辑（只有模块名不同）：

```python
def run(self, user_input: str, context: dict) -> str:
    stage = context.get("stage")
    history = context.get("history", [])

    system_prompt = build_system_prompt(module="行测", stage=stage)
    messages = llm_service.build_messages(system_prompt, history)
    messages.append({"role": "user", "content": user_input})

    return llm_service.chat_completion(messages)
```

复制粘贴的代价在**加功能时暴露**：今天要注入档案、明天要注入最近错因，
就得改六遍；漏掉一份就是「同一个功能只有五个模块生效」这种最难查的 bug。

### 问题 2：全局温度 0.7

`chat_completion(..., temperature: float = 0.7)` —— 行测解析、错题归因这类
「要稳定、要可复现」的任务被随机性污染；而 0.7 对开放对话又偏低。

---

## 二、动手改动

| 文件 | 改动 |
|---|---|
| `backend/app/agents/runtime.py` | **新增**。`run_chat_agent(module, user_input, context)`：唯一的消息构建 + LLM 调用路径 |
| `backend/app/agents/*_agent.py`（6 个） | `run()` 由 10 行压到 1 行，改成 `return run_chat_agent(MODULE_NAME, user_input, context)` |
| `backend/app/services/llm_service.py` | 新增 `TASK_TEMPERATURE` / `resolve_temperature()`；新增 `LLMError` / `LLMAuthError` / `LLMUnavailableError` 三级错误 |
| `backend/app/api/chat.py` | 把 `LLMError` 映射成 401 / 503 / 500，不再把 SDK 内部异常拼进 `detail` |

### 温度路由表（`TASK_TEMPERATURE`）

| 模块 | 温度 | 理由 |
|---|---|---|
| 资料总结 | 0.1 | 提炼要点要忠实干原文 |
| 行测 | 0.2 | 解析过程要可复现，不能"这次算对了下次算错" |
| 学习计划 | 0.2 | 结构化输出，格式约束优先 |
| 错题复盘 | 0.2 | 归因要稳定，不能同样错因每次换个说法 |
| 申论 | 0.3 | 需要在规范表达上有一点灵活性 |
| 通用 | 0.4 | 开放对话，保留适度发散 |
| （未登记模块） | 0.4 | 兜底 |

调用方显式传 `temperature=` 时以显式值为准 —— 这条优先级写在 `resolve_temperature()` 里。

### 错误分类表

| 触发 | 异常 | HTTP | 返回给用户的话 |
|---|---|---|---|
| key 无效/缺失 | `LLMAuthError` | 401 | 模型认证失败，请检查后端 `LLM_API_KEY` |
| 限流 / 超时 / 上游 5xx | `LLMUnavailableError` | 503 | 模型服务暂时不可用，请稍后重试 |
| 其它 | `LLMError` | 500 | 模型调用失败，请查看后端日志 |

本日**不做**指数退避重试循环 —— 只把错误分成可预期的三类，重试留给以后。

---

## 三、验收命令

```bash
cd backend
python -c "from app.agents.orchestrator_agent import orchestrator; print('ok')"
```

期望输出：`ok`

再加一步真实回环（不是必须，但强烈建议）：

```bash
python -c "from app.services.llm_service import resolve_temperature as r; print(r('行测', None), r('资料总结', None), r('行测', 0.9))"
```

期望输出：`0.2 0.1 0.9`

### 顺手的自查（掌握门槛的一半）

```bash
cd backend
grep -n "def run" app/agents/*.py
```

修改后每个专项 Agent 的 `run()` 都只有 1 行有效代码（模块名常量 + 委托调用）。

---

## 四、小测（3 题）

1. 六份 `run()` 的重复逻辑现在收敛到哪个文件、哪个函数？新增一个「常识判断」Agent 需要改几处？
2. `TASK_TEMPERATURE` 里行测和申论的取值分别是多少？调用方显式传 `temperature=0.9` 时谁生效？为什么？
3. 上游返回 429 时，前端拿到的 HTTP 状态码是多少？为什么不是 500？

---

## 五、掌握门槛

**能指出修改前六份 `run()` 的重复行，并说明温度路由表为什么这样分档** ——
即：能说出「解析类压到 0.1–0.3 是为了可复现，通用对话 0.4 是为了保留表达灵活性」，
而不是背数字。

达标后翻页：

```bash
python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/day05-attempt.md --repo-check-passed
```
