# Day 6 · 档案持久化与 Prompt 注入

> 学习日 Day 6（`exam-agent-repair` track）。规则见 `docs/ai-learning/00-learning-contract.md`。

---

## 一、今天要修的问题

### 问题 1：档案是假的

`backend/app/repositories/profile_repository.py` 修复前长这样：

```python
def get_by_user_id(self, user_id: str) -> dict | None:
    """根据用户ID获取档案（待实现）。"""
    return None
```

`ProfileService` 同理，`get_profile()` 直接 `return {}`。也就是说：
**接口在、类名在、Prompt 里还写着「你需要逐步记住胡小冬的……」，但一条记录都存不下来。**

### 问题 2：Prompt 自相矛盾

`backend/app/prompts/common_prompt.py` 的 `COMMON_LONGTERM` 修复前是：

> 你需要逐步记住胡小冬的：目标考试 / 备考时间 / 薄弱模块 / 高频错因 / 已完成任务 / 常用学习节奏
> **当前版本暂未持久化记忆，建议后续接入本地学习档案。**

前半句要求模型"记住"，后半句承认"记不住"。模型只能靠表演来圆场 —— 这就是
「名为 Agent、实为 Chat」最直接的体现。

---

## 二、动手改动

| 文件 | 改动 |
|---|---|
| `backend/app/models/learning.py` | **新增**。`user_profiles` / `study_plans` / `wrong_questions` 三张表一次建齐 |
| `backend/app/models/__init__.py` | **新增**。导入即完成 metadata 注册 |
| `backend/app/core/database.py` | 新增 `create_tables()`（`create_all`，不做列迁移） |
| `backend/app/main.py` | `create_app()` 里建表；注册 `profile_router` |
| `backend/app/repositories/profile_repository.py` | 真读写：`get_by_user_id` / `save`（按 `user_id` 幂等 upsert） |
| `backend/app/services/profile_service.py` | 入参/出参用 `UserProfile`；新增 `get_profile_dict()` 供注入 |
| `backend/app/api/profile.py` | **新增**。`PUT /api/profile`、`GET /api/profile` |
| `backend/app/services/prompt_service.py` | `build_system_prompt(module, stage, profile, injected_notes)`；新增 `build_profile_block()` |
| `backend/app/prompts/common_prompt.py` | 重写 `COMMON_LONGTERM`：有档案用档案，无档案就明说不知道 |
| `backend/app/schemas/chat_schema.py` | `ChatRequest` 新增 `user_id` |
| `backend/app/api/chat.py` | 注入 `db` 与 `user_id`；`LLMError` → 401/503/500 |
| `backend/app/services/router_service.py` | 读档案放进 `context["profile"]` |

### 为什么档案段放在 system prompt 的最后

拼装顺序固定为：公共 prompt → 模块 prompt → 模块指令 → 阶段指令 → **【学习者档案】** → 注入笔记。

靠后的指令对模型影响更强。反例：学习计划模块的 prompt 说「信息不完整时只问最关键的一个问题」，
但档案里已经写着「省考 / 基础学习 / 每天 3 小时 / 数量关系薄弱」——此时模型**不该再问一遍**。
把档案放在模块 prompt 之后，才能覆盖掉那条通用话术。

### 架构红线（没变）

Agent **不碰数据库**。档案由 `router_service` 读出后放进 `context`，`runtime` 只负责把它交给
`build_system_prompt`。六份专项 Agent 一行数据库代码都没有。

---

## 三、验收命令

```bash
cd backend
python -c "from app.main import create_app; print(len(create_app().routes))"
```

期望输出：一个 ≥ 12 的整数（原 10 条路由 + profile 的 2 条）。

```bash
curl -X PUT http://127.0.0.1:8000/api/profile -H "Content-Type: application/json" -d "{\"name\":\"胡小冬\",\"target_exam\":\"省考\",\"current_stage\":\"基础学习\",\"daily_study_hours\":3,\"weak_modules\":[\"数量关系\"],\"exam_countdown_days\":90}"
curl http://127.0.0.1:8000/api/profile?user_id=default
```

期望：第二次请求返回刚写入的档案（不是 `null`）。检查 `backend/exam_agent.db` 里出现 `user_profiles` 表。

查表：

```bash
python -c "import sqlite3; c=sqlite3.connect('exam_agent.db'); print(c.execute('select user_id,target_exam,weak_modules_json from user_profiles').fetchall())"
```

---

## 四、小测（3 题）

1. `create_all()` 会不会给已存在的表补上新增的列？如果不会，本地开发怎么处理？
2. 档案段为什么要追加在模块 prompt **之后**，而不是放在 system prompt 最前面？
3. 没有档案时，`build_system_prompt` 会注入什么？为什么不能注入一份"默认档案"？

---

## 五、掌握门槛

**先 `PUT /api/profile` 写入「省考 / 基础学习 / 数量关系薄弱」，再 `POST /api/chat` 问「今天学什么」，
回复中必须出现"数量关系"或等价表述**（而不是空泛的"多练习"）。

实测（2026-09-10）：

```text
PUT  /api/profile            → 200，weak_modules=["数量关系"]
GET  /api/profile            → 200，返回同一条
POST /api/chat 「今天学什么？」 → 「今天先用 1.5 小时打**数量关系**基础：学"方程法与比例法"……」
```

达标后翻页：

```bash
python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/day06-attempt.md --repo-check-passed
```
