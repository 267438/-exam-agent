# 生成等待异步化（方案 B）

> **目标：** 新建自定义课程出大纲、自定义课首次讲义、平台课 Day N+1 首次生成，
> HTTP 都立刻返回「生成中」，LLM 进 `BackgroundTasks`，前端轮询。
> 真正生成耗时不变，用户不再被同步请求堵死。
>
> **文档日期：** 2026-09-17　|　**版本：** v1
> **前置：** `AGENTS.md` 第 15/16 条、CHG-015 / CHG-023 / CHG-030

## 做 / 不做

**做：**

- 创建课程先落 `status=generating` 行，再后台填大纲 → `draft` / `failed`
- 重新生成大纲同样先占位再后台跑
- `GET /custom-courses/{id}/lessons/{day}` **只读**；新增 `POST .../generate`
- 确认开课后台预生成 Day 1（复用 CHG-030 `pregen_next_lesson`）
- `POST /ai-learning/day-content/{day}/generate` 占位后立刻返回 `generating`，LLM 后台跑
- 自定义课 `GENERATING_TIMEOUT_SECONDS` 120 → 300（与平台课对齐，异步后必须大于一次 LLM 上界）

**不做（本期）：**

- 缩短讲义 / 关掉思考模式（方案 A）
- 审查、按意见修订仍同步（点击即等待结果；修订失败保留旧稿的语义更简单）
- SSE 流式吐 JSON

## 状态

自定义课程主表 `status`：`generating` → `draft` | `failed` → `active` → `completed`。
新增列：`error_message`、`generating_started_at`（超时接管，同讲义行）。

## 付费入口（更新后的第 15 条）

GET 一律不调 LLM。付费只发生在：

1. `POST /custom-courses`（占位）+ 后台填大纲
2. `POST /custom-courses/{id}/regenerate-outline`
3. `POST /custom-courses/{id}/lessons/{day}/generate`
4. `POST /ai-learning/day-content/{day}/generate`（含 `/revise` 仍同步）
5. 小测通过后预生成下一课；确认开课后预生成 Day 1
