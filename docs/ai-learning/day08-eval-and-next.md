# Day 8 · 黄金集与课程收口

> 学习日 Day 8（`exam-agent-repair` track）。规则见 `docs/ai-learning/00-learning-contract.md`。

---

## 一、本路线已完成项

| 完成标准 | 落点 | 证据 |
|---|---|---|
| 学习契约与旧课降级 | `00-learning-contract.md`、`bridge-day01-04.md` | 旧 Day 1–4 标注「概念参考，作业以本仓库为准」 |
| 进度状态机与学完即翻页 | `progress.json` + `README.md` + `scripts/advance_learning_day.py` | `backend/tests/test_learning_progress.py` 6/6 |
| 档案可保存且被 Prompt 使用 | `models/learning.py` + `api/profile.py` + `build_system_prompt(profile=...)` | PUT/GET profile 回环；问「今天学什么」回复含「数量关系」 |
| 计划 / 错题闭环 | `api/plan.py`、`api/review.py` + 两个 repository | `backend/tests/test_plan_review_api.py` 6/6 |
| 六个 Agent 共用执行路径 | `agents/runtime.py` | 每份 `run()` 只剩 1 行委托 |
| 按任务类型采样温度 + 错误分类 | `llm_service.TASK_TEMPERATURE` / `LLMError` 三级 | 行测 0.2、资料总结 0.1；401/503/500 |
| 黄金集与冒烟 | `tests/eval/golden_set.json`、`run_smoke.py` | 8 条用例「请求 → 非空回复」 |
| Prompt 组装单测 | `tests/test_prompt_service.py` | 8/8（不调模型） |

---

## 二、冻结清单（Day 9 之前不做）

以下能力**明确冻结**，不要因为"顺手"就加进来：

- **MCP 协议**：工具生态还没到需要它的规模。先用函数 + 显式注册。
- **多 Agent 辩论 / 角色互评**：个人备考场景下，收益远低于延迟与成本。
- **LangGraph / 重型编排框架**：当前链路是「一次 LLM 调用」，引入状态机框架是过度设计。
- **向量检索 / pgvector / ES**：语料是几万字笔记，关键词 + 结构先验够用。
- **登录体系**：`user_id` 固定字符串，等多用户真出现再说。

---

## 三、下一期候选（按需开启，不预写 25 天）

| 候选 | 触发条件 | 备注 |
|---|---|---|
| 工具调用（保存错题 / 读取计划） | 想让模型边聊边落库时 | 从 `runtime.py` 加一层工具注册，不引框架 |
| 资料切块检索（RAG 第一期） | `material_service` 仍是占位 | SQLite 存原文 + 可选本地向量，先做切块与关键词 |
| 流式 SSE | 体感延迟成为问题时 | `chat_completion(stream=True)` 目前是空实现，会打警告 |
| 间隔重复调度 | 错题积累到几十条时 | 现在只有 `error_type` 与时间戳，够做最简 SM-2 |
| 列迁移（Alembic 或手写 ALTER） | 表结构第二次变更时 | 现在靠 `create_all()` 只建表，加列必须手工迁移 |

---

## 四、掌握门槛

```bash
cd backend
python tests/test_prompt_service.py tests/test_plan_review_api.py
python tests/eval/run_smoke.py
```

- 两个单测脚本全通过；
- 黄金集冒烟 **8/8 非空**（需要真实 `LLM_API_KEY`；脚本在没有 key 时以退出码 2 直接退出，不假装通过）。

> 注：本机环境没有安装 `pytest`，因此测试脚本都写成「既能 `python tests/xxx.py` 独立运行、
> 又兼容 pytest 收集」的形式。装了 pytest 的环境可以直接用 `python -m pytest`。

达标后翻页：

```bash
python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/day08-attempt.md --repo-check-passed
```

翻页后 `progress.json` 的 `status` 变为 `completed`，`README.md` 显示「全部学习日已完成」。
