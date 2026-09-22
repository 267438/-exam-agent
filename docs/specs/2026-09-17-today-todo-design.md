# 首页「今日待办」：只读聚合 `GET /api/today`

> **目标：** 首页从「模块目录 + 4 个孤立数字」变成「今天该做什么」的行动清单——
> 复习到期知识卡 / 学平台课当前天 / 继续每门进行中自定义课程的当前讲。
>
> **文档日期：** 2026-09-17　|　**版本：** v1
> **前置：** `AGENTS.md` 第 7-11、15 条；CHG-030（首页仪表盘与「未做聚合接口」的旧决定）；
> CHG-035（生成异步化）；ADR D25 / D26

## 做 / 不做

**做：**

- 新增**只读** `GET /api/today`，一次返回 `as_of` / `platform` / `reviews` / `courses` / `todos`
- `todos` 是语义化 `kind`（`review_due` / `learn_day` / `course_lesson`）+ 结构化事实，**不含 `href`**
- 聚合逻辑独立成 `services/today_service.py`（跨域接缝，单向依赖两个既有 service）
- `custom_course_service` 新增只读 `get_lesson_status`；`custom_course_constants` 新增 `LESSON_NOT_GENERATED`
- 前端新增自包含组件 `components/TodayTodo.tsx`，挂在首页欢迎语与模块卡片之间
- BFF 白名单 `ALLOWED_PREFIXES` 追加 `today`

**不做（本期，均为 ADR D26）：**

- 勾选 / 打卡：不新增表、不新增任何写入（无状态一致性与时区成本，回滚只删一处挂载）
- 错题项：`wrong_questions.next_review_date` 只有写入没有读取，无到期判据
- 连续学习天数：`ai_learning_progress.study_date` 运行期刻意不写，与其它时间戳混用会有 8 小时日界错位
- `/ai-learning?day=N` 深链：改造需让 Server 页读 `searchParams`，新增「外部输入影响学习天」的路径
- 合并首页既有 4 个请求：`weak_points` 来自更重的 Jaccard 去重链路，合并会把重活搬进聚合接口
- 批量查询优化：每门 `active` 课一次讲义 SELECT，个人应用课程数为个位数

## 数据模型

**无变更。** 不新增表、不新增列、不新增索引，因此部署**不需要** `scripts/sync_schema`。

## API 契约

```http
GET /api/today
Authorization: Bearer <token>
```

```json
{
  "as_of": "2026-09-17",
  "platform": {
    "current_day": 5, "max_unlocked_day": 4, "total_days": 25,
    "completed": false, "generation_status": "pending_review"
  },
  "reviews": { "count": 3, "max_overdue_days": 2, "weak_count": 1 },
  "courses": [
    { "course_id": 7, "title": "Java 基础", "status": "active",
      "current_day": 3, "total_days": 10, "passed_days": 2,
      "completed": false, "lesson_status": "not_generated" }
  ],
  "todos": [
    { "kind": "review_due", "priority": 10, "count": 3, "max_overdue_days": 2, "weak_count": 1 },
    { "kind": "learn_day", "priority": 20, "day": 5, "total_days": 25, "status": "pending_review" },
    { "kind": "course_lesson", "priority": 30, "course_id": 7, "course_title": "Java 基础",
      "day": 3, "total_days": 10, "status": "not_generated" }
  ]
}
```

Schema 定义在 `backend/app/schemas/today_schema.py`。

### 为什么后端不返回 `href`

1. **业务规则必须单一出处**：「什么算待办」依赖跨域门控（`list_passed_quiz_days` 的满分判据、
   `derive_progress` 的 2/3 过关、到期判据 `due_date <= as_of` 且 chunk 可见）。
   下沉到前端就要复算这三套规则，必然漂移（同 `AGENTS.md` 第 11 条的同类风险）。
2. **`href` 属前端职责**：后端硬编码 `/courses/${id}` 会制造跨层耦合，且深链方案一变就要改后端。
3. **`kind` 稳定、文案易变**：拆开后改文案不动后端，改路由不动后端。

### 待办生成规则（唯一落点：`today_service._build_todos`）

| `kind` | 产生条件 | `priority` |
|---|---|---|
| `course_lesson` | `status == active` **且** `not completed` | 10 + 列表次序 |
| `review_due` | `reviews.count > 0` | 40 |
| `learn_day` | **不再默认产出**（平台课退出今日主清单，CHG-038） | — |

`draft` / `generating` / `failed` / `completed` 课程**不进待办**（属课程管理页职责）。
平台课当前天仍在响应的 `platform` 段里，用户从首页旁路卡进入，不进 `todos`。

## 分层与只读性

| 文件 | 动作 |
|---|---|
| `backend/app/schemas/today_schema.py` | 新增 |
| `backend/app/services/today_service.py` | 新增（`TodayService.get_today` + 全局单例 `today_service`） |
| `backend/app/api/today.py` | 新增（`APIRouter(prefix="/api/today")`） |
| `backend/app/main.py` | 注册 router |
| `backend/app/services/custom_course_service.py` | 新增只读 `get_lesson_status` |
| `backend/app/services/custom_course_constants.py` | 新增 `LESSON_NOT_GENERATED` |

聚合链路调用的每个函数均为 SELECT 或纯函数：

`get_current_user`（token 校验 + 用户 SELECT）、`list_due_reviews`、`list_passed_quiz_days`、
`get_generation_status` + `_day_has_content`、`custom_course_service.list_courses` +
`derive_progress`（纯函数）、`get_lesson_status` + `CustomCourseRepository.get_lesson`。
`TodayService.get_today` 自身不含 `db.add` / `db.commit`。

### 两条禁令（有测试定点保护）

1. **禁止挂 `ensure_seeded`**：`api/ai_learning.py:73-87` 的该依赖会为新用户播种 Day1 复习行，
   写 `ai_learning_progress` / `ai_learning_review` / `users.seeded_at`。端点用**裸 `get_current_user`**。
   不播种的后果可接受：新用户首访看到「开始学习 Day 1（可学习）」、到期复习 0 张——这正是正确答案
   （播种的复习卡到期日是明天）；且首页既有的 `/api/ai-learning/*` 请求仍会完成播种。
2. **禁止用 `custom_course_service.get_lesson` 取状态**：它在讲义 `ready` 时会调
   `_ensure_progress_row(..., studied=True)` 写 `studied_at`，把「看一眼首页」变成「标记已学」。
   改用只 SELECT、不写、不抛门控异常的 `get_lesson_status`。

### 边界判定

| 场景 | 判据 | 为什么不能想当然 |
|---|---|---|
| 平台课全完成 | `max_unlocked_day >= TOTAL_DAYS` | `current_day >= total_days` 不可靠：`derive_unlock` 在「已过 24 天、当前第 25 天待通过」时也给出 `current_day == 25` |
| 自定义课全完成 | `status == "completed" or (total_days > 0 and passed_days >= total_days)` | ① `current_day >= total_days` 在「total=5 只过 1~4」时同样成立；② `total_days == 0`（空大纲）时 `0 >= 0` 会误判完成 |
| 课程是否进待办 | `status == active` **且** `not completed` | 已通过的课程 `status` 仍是 `active`，只看 `status` 会给出指向已完成天数的假待办 |
| `weak_count` 口径 | 沿用 `list_due_reviews` 的 `chunk.is_weak` | 待办数字必须与用户点进去看到的复习列表一致，换成 `review.is_weak` 会让两处对不上 |

## 前端

| 文件 | 动作 |
|---|---|
| `frontend/types/today.ts` | 新增（字段沿用后端 snake_case，无转换层） |
| `frontend/services/todayService.ts` | 新增（`getToday()`） |
| `frontend/components/TodayTodo.tsx` | 新增（自包含客户端组件） |
| `frontend/components/HomeDashboard.tsx` | 挂载 `<TodayTodo />`（欢迎语与卡片之间） |
| `frontend/app/api/_lib/backend.ts` | `ALLOWED_PREFIXES` 追加 `today`（否则 404） |

- **既有 4 个请求一行不动**：待办块自包含，失败只影响自己；`weak_points` 等指标仍走原链路。
- **错误不静默**：待办是首页主行动面，失败渲染可重试的 danger 横幅（区别于卡片的静默降级）。
- **只跳转不打卡**：`review_due` / `learn_day` → `/ai-learning`；`course_lesson` → `/courses/{course_id}`。
- 状态徽标：`active`/`ready` 绿「可学习」；`generating` 蓝「生成中」；`pending_review`/`missing`/
  `not_generated` 琥珀「待审核/待生成」；`failed`/`rejected` 红。琥珀而非绿，避免诱导学习未生效内容。
- 只用既有设计 token 与 UI 原语（`Card` / `Badge` / `Banner` / `Button`），不引入新依赖。

## 深链限制（已知折损）

`/ai-learning` 不支持 `?day=N`：`AiLearningBoard` 的 `focusDay` 是内部 state，Server 页不接收 `searchParams`。

- 对 `learn_day` **实际无损**：待办的 `day` 正是 `derive_unlock` 的 `current_day`，看板默认落点一致。
- 唯一折损：`review_due` 落地后需手工切到复习面板，文案以「去处理 →」引导。
- **不改造**的理由：需让 Server 页读 `searchParams`、新增 `initialDay` 与钳制兜底，等于新增一条
  「外部输入影响学习天」的路径，紧邻教学节奏门控约定；收益（省一次点击）与风险不对称。

## 验证

```bash
cd backend
python tests/test_today_service.py        # 45 项，临时空库，含只读性定点断言
python tests/verify_today_api.py          # 22 项，数据库副本，含 401 / 隔离 / 行数快照
python tests/test_user_isolation.py       # 既有回归
python tests/test_custom_course_isolation.py
python tests/verify_generated_day_api.py
python -c "import app.main"

cd ../frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/next/dist/bin/next build
```

只读性证明用**关键表行数 + `users.seeded_at` 快照**，而非数据库文件 hash：
SQLite 打开时可能改写文件头/WAL，hash 会因非业务写入漂移，无法作为「未写库」的证据。

## 风险与回滚

| 风险 | 等级 | 缓解 |
|---|---|---|
| 误用 `get_lesson` 写 `studied_at` | 高（若发生） | 只读 `get_lesson_status` + 测试定点断言 |
| 误挂 `ensure_seeded` 播种 | 高（若发生） | 裸 `get_current_user` + 断言 `users.seeded_at` 不变 |
| 完成边界误判 | 中 | 契约含显式 `completed`；单测覆盖 25 天全通过 / `total_days=0` / 仅过 1~4 三例 |
| 首页 4 → 5 请求，到期数两处来源瞬时不一致 | 低 | 可接受；后续可加 `weak_points_count` 再合并 |
| N+1（每门 active 课一次 SELECT） | 低 | 数量级小，预留批量方法为后续项 |
| 讲义 `generating` 且已超时（崩溃残留）仍报「生成中」 | 低 | 本期未加「超时视为失败」规则以保持最小改动；属已知取舍 |

**回滚（完全可退，无数据残留）：**

1. 前端删 `<TodayTodo />` 挂载与 `todayService` 调用 → 首页回到 CHG-030 的 4 卡片形态
2. 后端从 `main.py` 移除 `include_router(today_router)` → 端点下线，删 3 个新文件
3. 无模型变更、无迁移；`get_lesson_status` 为纯新增方法，删留不影响既有调用

## 2026-09-22 修订（CHG-048）

上文「不再产出 `learn_day`」「错题不纳入」已被本修订替换。

| `kind` | 产生条件 | `priority` |
|---|---|---|
| `learn_day` | 该公开课已有进度行或播种标记，且未学完 | 10 起，与自建课按 `touched_at` 从新到旧 |
| `course_lesson` | `status == active` 且未完成 | 同上 |
| `wrong_due` | 学习模块错题，`next_review_date <= as_of`，`mastery_level < 2` | 30 |
| `review_due` | 到期知识卡 `count > 0` | 40 |

未打开过的公开课不产出 `learn_day`。`platform` 段仍表示 `agent-learning`。响应增加 `public_courses`（已开始的公开课，含已学完）。`GET /api/today` 仍然只读，不播种。历史错题日期为空的不回溯。

## 2026-09-22 修订（CHG-049）

自建课答对的小测题进入 `recall_due`，与错题、公开课知识卡分开。

| `kind` | 产生条件 | `priority` |
|---|---|---|
| `recall_due` | `custom_course_recall.status=pending` 且 `due_date <= as_of`，按课一条 | 35 |

`active` 与 `completed` 都产出。`GET /api/today` 只读计数，不改到期日。到期日只在交卷答对和 `POST /api/custom-courses/{id}/recalls/{recall_id}/complete` 时写入。
