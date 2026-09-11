# 用户登录与数据隔离实施方案（多用户化 / Multi-Tenant）

> **目标：** 为 Exam Agent 增加用户登录能力，并把现有「全局共享数据」改造为「按用户隔离数据」——
> 每个用户拥有**独立的 agent 学习数据**（学习进度、小测成绩、错题、间隔复习、用户私有资料），
> 互相不可见、不可越权写入。
>
> **架构决策（本方案的核心结论，详见第四节）：**
> 1. **平台课程共享 + 用户私有资料层**：`docs/ai-learning/` 解析出的 Day1-4 课程知识卡是**平台公共只读资产**
>    （`owner_user_id = '__public__'` 哨兵，见 §5.2），全站一份；用户态数据与用户自建资料按 `user_id` 严格隔离。
> 2. **Next.js BFF + httpOnly Cookie**：令牌只存在于 httpOnly Cookie 中，
>    由 Next.js Route Handler 代理转发为后端 Bearer 令牌。浏览器不再直连 FastAPI。
> 3. **用户身份 = 用户名（`String(50)`）**：`users.id` 即登录名，与既有五张表的 `user_id` 列宽一致，
>    **不引入 int 主键再到处 `str()` 映射**（见 §5.1）。
>
> **第三方依赖（新增）：0 个。** 密码哈希用标准库 `hashlib.pbkdf2_hmac`，令牌用标准库 `hmac` 自签 HS256，
> 前端验签用内置 WebCrypto / `node:crypto`，**不引入 `jose` / `server-only`**（见 §8.3）。
> 以延续 ADR「不引入重型框架 / 零第三方依赖」的既有取向（见 `CHANGELOG.md` 第 1.5 节原则 1、4）。
>
> **文档日期：** 2026-09-11　|　**版本：** v2（已按代码评审意见修订）　|　**前置阅读：** `AGENTS.md`、`CHANGELOG.md` 第 1.5 节与第四节
>
> **实施状态：** ⏳ 待评审。本文件是**方案**，尚未落地任何代码；
> 第十节给出了分阶段实施顺序与每阶段的验证命令，落地时须按第十三节回填实测结论。
>
> **v2 修订说明：** 初稿（v1）经逐行对照 `d:\fdd\exam-agent` 现码评审，修正了 3 处**按现稿落地会直接出错**的设计
> （公共卡 NULL 唯一约束、用户主键类型自相矛盾、错题本按 ID 越权未被覆盖）、2 处**会打坏现有流式功能**的改法
> （流式端点注入 `Depends(get_db)`）与 9 处事实/表述问题。逐条对照见 §14。

---

## 一、范围与前提

### 1.1 要解决的问题

当前系统的所有数据都是**单用户假设**：全库唯一的用户标识是字面量 `"default"`，
前端不发送任何身份信息，后端所有接口都解析出同一个用户。这带来两个问题：

| 问题 | 现状 |
|---|---|
| **无法多用户使用** | 两个人用同一套部署，会看到并覆盖彼此的学习进度、小测成绩、错题本 |
| **写入越权** | `user_id` 由**请求参数**决定（甚至完全不传），任何调用方可读写任意用户数据 |

> ⚠️ 越权面比初稿估计的更大：**错题本按数字主键的读写完全没有属主条件**（见 §3 的 L8），
> 且多用户后错题会**静默写入 `default` 用户**（见 L9）。

### 1.2 范围

**做：**
- 后端：用户表 + 注册/登录/登出/取当前用户接口；无第三方依赖的令牌签发与校验
- 后端：把 `user_id` 的来源从「请求参数默认值」改为「**已认证会话**」
- 后端：修复**检索层全局单例缓存**导致的跨用户资料泄漏（§3 的 L1）
- 后端：修复**错题本按 ID 越权**（L8/L9）——这是本轮最大的未覆盖越权面
- 后端：给知识卡增加所有权维度，支持用户私有资料；补齐 `ai_learning_review.is_weak` 的按用户语义
- 后端：`default` 历史数据的归属迁移脚本；`ingest --rebuild` 的多用户语义改造
- 后端：**新用户复习队列的播种**（否则 Due 列表长期为空，见 L12）
- 前端：登录/注册页、会话管理（DAL + `proxy.ts`）、BFF 代理层、统一同源请求
- 测试：多用户隔离回归测试（A 用户读不到、也改不动 B 用户的任何数据）

**不做（本轮）：**
- 不做 OAuth / 第三方登录、不做邮箱验证与找回密码（个人项目，用户名+密码足够）
- 不做 RBAC / 管理员后台（无角色区分，所有人平权，各自只看自己的数据）
- 不做刷新令牌（refresh token）与「多设备会话表」
- **不做滑动续期**（初稿的 §1.2 与 §8.3 自相矛盾，v2 已删除该承诺，见 §8.3）
- 不引入向量检索改造（仍走 BM25，见 `CHANGELOG.md` P4）
- 不改动 6 个考公模块的 prompt 语义与教学节奏门控约定

### 1.3 必须遵守的既有约束

1. **分层不越界**（`CHANGELOG.md` 1.5-2）：用户身份只能由 **API 层依赖注入**，向下经 service/repository 传递；
   Agent 不得自己去读 Cookie 或 Session。
2. **不引入重型 Agent 框架 / 控制依赖膨胀**（1.5-1、1.5-4）：本方案新增依赖为 0，
   令牌与密码哈希全部使用标准库，前端验签用内置 WebCrypto，且按既有习惯把替换位留清楚
   （`issue_token()` / `verify_token()`）。
3. **`docs/ai-learning/` 是只读数据源**（1.5-5）：本方案**不会**把课程笔记变成用户可写数据，
   用户私有资料是**新增数据**，不是对课程笔记的改写。
4. **无迁移工具的现实**（见 `AGENTS.md` 数据库注意）：本项目靠 `scripts/sync_schema.py` 幂等补列，
   而该脚本**自述「仅支持补列，约束变更需要手工处理」**——因此本方案的数据模型改动
   **必须同时**提供表重建脚本、历史数据归属脚本，以及相应的验证命令。
5. **前端是 Next.js 16.2.9，API 与训练数据不同**：认证相关实现须遵循
   `frontend/node_modules/next/dist/docs/01-app/02-guides/authentication.md` 与 `.../03-file-conventions/proxy.md`
   （注意 Next.js 16 用 **`proxy.ts`**，不是 `middleware.ts`）。
   ⚠️ 但**官方 docs 的示例代码不能照抄**：它依赖 `jose` + `server-only` 两个包，
   与本仓库「零新增依赖」冲突（见 §8.3）。

---

## 二、现状审计：哪些数据是全局的，哪些已经是按用户的

审计范围：`backend/app/models/`、`repositories/`、`services/`、`api/`、`schemas/`、`frontend/services/`。
**所有行号以 `d:\fdd\exam-agent` 为准。**

### 2.1 数据表现状

| 表 | 是否含 `user_id` | 当前实际取值 | 隔离判定 |
|---|---|---|---|
| `ai_learning_chunk` | ❌ **无** | —— | 🔴 **全站一份**，无所有权维度 |
| `ai_learning_progress` | ✅ 有（`uq(user_id, day)`） | 恒定 `"default"` | 🟡 结构已就绪，取值未分化 |
| `ai_learning_review` | ✅ 有（`uq(user_id, chunk_id)`） | 恒定 `"default"` | 🟡 同上 |
| `wrong_questions` | ✅ 有（无唯一约束） | 恒定 `"default"` | 🟡 同上 |
| `user_profiles` | ✅ 有（`unique`） | 恒定 `"default"` | 🟡 同上 |
| `study_plans` | ✅ 有 | 恒定 `"default"` | 🟡 同上 |

> **结论：五张表已经预留了 `user_id` 列**，这大大降低了改造量。
> 真正的结构性缺口只有 `ai_learning_chunk`（无所有权列）与检索层（全局缓存）。

### 2.2 `user_id` 的来源链路现状（越权根因）

后端没有任何认证。`user_id` 的三个来源全部不可信：

```python
# ① service 层硬编码常量——所有调用方都落到同一个用户
#    backend/app/services/ai_learning_service.py:37
USER_ID = "default"

# ② 函数签名默认值——调用方不传就是 default
#    services/plan_service.py:28、review_service.py:28、profile_service.py:43、material_service.py:13
def generate_plan(self, db, user_id: str = "default", ...)

# ③ FastAPI 查询参数——★ 客户端可任意指定他人 user_id
#    api/plan.py:68,81   api/profile.py:21,34
@router.get("/list")
async def list_plans(user_id: str = "default", db: Session = Depends(get_db)):
```

`③` 是明确的**水平越权（IDOR）**：`GET /api/plan/list?user_id=someone_else` 即可读取他人数据。

> ⚠️ **但 `user_id` 请求参数不是唯一的越权面，也不是最大的那个。**
> 经核对：`PlanGenerateRequest`（`schemas/plan_schema.py:20-27`）、`ProfileUpdate`（`profile_schema.py:10-22`）、
> `ChatRequest`（`chat_schema.py:34-40`）、`WrongQuestionCreate/Update`（`review_schema.py:10,26`）
> **都不含 `user_id` 字段**——初稿 §5.4 声称「请求体含 `user_id`」是**错误的**，v2 已更正。
> 真正更大的越权面在 **L8（错题本按主键）**，它连查询参数都不需要。

### 2.3 一个被忽略的断链：`/api/chat` 根本无法按用户检索

这是审计中发现的**既有设计缺口**，会直接阻塞多用户化：

```text
frontend chatService ──POST /api/chat──▶ backend app/api/chat.py
                                          └─ route_chat(module, stage, user_input, history)   ← 无 db、无 user_id
                                              └─ orchestrator.dispatch(module, input, context)
                                                  └─ AiLearningAgent._build_with_knowledge()
                                                      └─ db = context.get("db") or SessionLocal()
                                                      └─ build_knowledge_block(db=db, query=...)  ← 未传 user_id → 默认 USER_ID
```

- `route_chat()` / `route_chat_stream()` 签名里**没有 `db`**，`chat.py` 也没有 `Depends(get_db)`；
- `AiLearningAgent` 只能自己 `SessionLocal()` 开一个会话；
- `context` 里没有 `user_id`，于是 `build_knowledge_block` 退回到常量 `USER_ID = "default"`。

**后果：** 即使用户登录了，聊天模块的「大模型学习」问答仍会注入 `default` 用户的进度与薄弱点。
所以本方案必须打通 `chat.py → router_service → orchestrator → Agent` 的 `user_id` 透传链（见 §6.4）。

### 2.4 前端现状

| 项 | 现状 |
|---|---|
| 请求方式 | 浏览器**直连** `http://localhost:8000`（`NEXT_PUBLIC_API_URL`） |
| 凭证 | **不发送任何凭证**（无 `credentials`，无 Authorization 头） |
| 鉴权相关文件 | 不存在（无 `proxy.ts`、无 `app/api/`、无 session 模块） |
| CORS | 后端已放行 localhost/局域网 `:3000`（`app/main.py:25-39`） |
| 首页 | `app/page.tsx:4` 做 `redirect("/chat")` → **`/chat` 必须纳入鉴权范围** |
| 实际用到的流式端点 | **无**。`AskPanel` 走的是非流式的 `/api/ai-learning/ask`（`aiLearningService.ts:99`） |

---

## 三、数据泄漏与越权面清单（按严重度排序）

> 这一节是本方案的技术核心。多用户化失败通常不是「忘了加 `where user_id`」，
> 而是**共享缓存 / 全局单例 / 按主键直取 / 进程级状态**这类不显眼的地方。

### L1 🔴 检索索引是进程级全局单例 —— 最严重，且最容易漏

`backend/app/services/retriever.py:198-238` 的全局单例 `retriever` 把 BM25 索引缓存在进程内存里：

```python
class Retriever:
    def __init__(self) -> None:
        self._index: _BM25Index | None = None
        self._loaded_count = -1          # ← 唯一的失效依据：chunk 总行数

    def _ensure_loaded(self, db: Session) -> None:
        count = db.query(AiLearningChunk).count()     # ← 全表计数，与用户无关
        if self._index is not None and count == self._loaded_count:
            return                                    # ← 命中缓存，复用「上一次那个用户」的索引
        rows = db.query(AiLearningChunk).filter(...).all()   # ← 查询里没有 user 维度
```

**泄漏机理：** 一旦 `search()` 支持按用户过滤，但缓存键仍是「全表行数」，
则用户 A 请求构建索引后，用户 B 的请求会因 `count` 未变而**直接命中 A 的索引**。
B 检索出的段落来自 A 的私有资料，会被注入 B 的 prompt —— 这是真实的跨用户数据外发。

**修复要求（★ 注意不要拆成两套索引）：**

> ⚠️ 初稿曾写「公共桶 + 用户桶」，**这个做法是错的**：BM25 的 `idf` 是**相对于各自语料**计算的，
> 两个独立索引的分数不可比，按 raw BM25 混排会让公共卡与私有卡**系统性偏斜**。
>
> **正确做法：每个用户一份索引 = 公共卡 ∪ 该用户私有卡**，缓存键为 `user_id`，
> 签名为 `(public_sig, private_sig)` 二元组。内存换正确性；用户量小（个人/内网）时这是合理代价。

### L2 🟠 `ai_learning_chunk.is_weak` 是全局列，但承载了**两套不同语义**

初稿只识别出一套语义，实际有两套，必须分开处理：

| 来源 | 语义 | 证据 | 归属 |
|---|---|---|---|
| parser 对课程「复习块」（`### 复习 N`）一律置 `is_weak=True` | **课程结构属性**：这块内容是教练判定的高遗忘风险点 | `services/ai_learning_parser.py`（复习块处理） | 公共、与用户无关 |
| ingest 按进度记录的「薄弱点记录」打知识卡 | **用户态**：这个用户在哪块知识上薄弱 | `scripts/ingest_ai_learning.py:118` | 私有、必须按用户 |

**后果：** 用户 B 检索到的知识卡会带 A 的薄弱点标记；`ReviewDueList` 排序也会错。

**修复要求：** 拆成两个字段/两个来源，**不要笼统地"全改读 `review.is_weak`"**（那会让课程复习块丢失标记）：
- 课程复习块的 `is_weak` 保留在 `chunk` 上，视为**静态课程属性**（重命名语义为 `is_curated_review` 更清楚，可选）；
- **用户薄弱点**一律以 `ai_learning_review.is_weak`（按用户）为权威；
- 检索结果 `RetrievedChunk.is_weak` 取**两者的并集**，并分别标注来源，避免 Due 列表排序语义变化。

### L3 🟠 ingest 端点无鉴权，且可被用来污染全局课程数据

`POST /api/ai-learning/ingest`（`api/ai_learning.py:249`）无任何鉴权，
任何人可触发全量重建；且它内部硬编码 `upsert_progress(db, docs, "default")`（`:283,285`）。
**修复要求：** 该端点**下线**（日常入库用 CLI），避免扩大攻击面。

### L4 🟠 接口 `user_id` 入参可被伪造（IDOR）

见 §2.2 `③`。**修复要求：** 删除所有 `user_id` **查询参数**，
改由依赖注入的当前用户提供；service/repository 的 `user_id: str = "default"` 默认值**全部移除**，
使其变成**必填参数**——这样任何遗漏都会在调用点报错，而不是静默回落到共享用户。

### L5 🟡 `ai_learning_progress` 惰性缺失导致门控漂移

`save_quiz_result()`（`repositories/ai_learning_repository.py:254-270`）在找不到 `(user_id, day)` 的进度行时
**静默 `return None` 而不落库**。新用户没有进度行 ⇒ 小测成绩丢失。
**修复要求：** 改为 upsert（无行则创建），并由 §6.6 的播种流程保证首次即有行。

### L6 🟡 `complete_review` 的 API 层透传默认值

`AiLearningRepository.complete_review(chunk_id, user_id)` 已带 `user_id` 过滤（✅ 正确），
但 API 层 `POST /api/ai-learning/review/{chunk_id}/complete` 透传的是默认值。
修 L4 后收口，**但仍需在 API 层保持 `user_id` 必填透传**，勿再造默认值。

### L7 🟠 两个流式端点的 Session 生命周期处理不当（初稿机理有误，v2 重写）

> **v2 说明：** 初稿称「`async def` + 同步生成器会阻塞事件循环」，**该机理不准确**，已作废。
> 经查 `starlette/responses.py`（Starlette **1.3.0**，FastAPI **0.136.3**）：
> ```python
> if isinstance(content, AsyncIterable):
>     self.body_iterator = content
> else:
>     self.body_iterator = iterate_in_threadpool(content)   # ★ 同步迭代器一律进 threadpool
> ```
> 因此同步生成器的 `next()` 是在 threadpool 里跑的，**不会阻塞事件循环**。
> 结论不变（Session 不应跨越流式响应），但理由与修法完全不同。

**真正的问题是两个流式端点对 DB 的处理都不干净：**

| 端点 | 现状 | 问题 |
|---|---|---|
| `api/ai_learning.py:80-98` | 在端点内查库并**显式 `finally: db.close()`**，之后才返回 `StreamingResponse` | ✅ 现状**是安全的**；真正的风险是**修法方向错了就会破坏它**（见下） |
| `api/chat.py:42-76` | **不接收 db**；生成器**第一次迭代时**才进 `AiLearningAgent._build_with_knowledge`，那里 `SessionLocal()` 开库 | 🔴 查库发生在响应阶段，与端点生命周期脱节；且该生成器被 `iterate_in_threadpool` 包裹，**执行线程与端点线程不一定是同一个** |

**★ 关键陷阱：不要给流式端点注入 `Depends(get_db)`。**

初稿（§6.4、P1.6）要求「`ai_learning.py` 改用 `Depends(get_db)`」，**照此落地会把聊天流式打坏**：

- 对 `ai_learning.py`，`get_db` 的 Session 会一直活到流结束——本身可用，
  但它把「端点内查完即关」改成了「Session 跨整个响应期存活」，是**无收益的风险增加**；
- 对 `chat.py`，按初稿要「删掉 `SessionLocal()` 兜底、改从 `context["db"]` 取」，
  而 `context["db"]` 若来自 `Depends(get_db)`，则该 Session 会被**在 threadpool 中迭代的生成器**使用，
  却由**事件循环上的 `AsyncExitStack`** 创建与关闭——SQLAlchemy `Session` **不保证跨线程安全**，
  这属于「可能能跑但不受支持」的写法。

> （附：初稿担心的「`get_db` 在 `return` 时即关闭 → Session is closed」在**当前版本不成立**——
> FastAPI `routing.py` 明确注释 "The stack outlives the streaming response"，
> 依赖清理发生在流结束之后。所以这不是问题；但上述跨线程问题依然成立。）

**修复要求（统一为「查库在端点内完成，生成器只做 LLM 流式输出」）：**

```python
def chat_stream(request: ChatRequest, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> StreamingResponse:
    # ① 同步 def → Starlette 放入 threadpool 执行，不占事件循环
    # ② 所有查库在端点内同步完成，Session 随请求正常关闭
    knowledge_block, _chunks = ai_learning_service.build_knowledge_block(
        db=db, query=request.message, user_id=user.id,
    )
    messages = build_messages_sync(knowledge_block, request)

    def event_generator():            # ③ 生成器内【不再接触任何 DB 对象】
        for piece in llm_service.chat_completion_stream(messages):
            yield f"data: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(event_generator(), ...)
```

配套改动：`AiLearningAgent` 改为**接受已构建好的 messages/knowledge_block**
（或新增 `build_messages()` 供端点调用），不再自建 `SessionLocal()`、
也不从 `context` 取 db。这与 `ai_learning.py:80` 现有的正确模式一致。

> ⚠️ **`async def` → 同步 `def` 仍然要做**（收益是让端点本身不占事件循环、与 threadpool 语义一致），
> 但**必须与「生成器不碰 DB」配对**，单独做前者并不能解决任何问题。
>
> **优先级下调：** `AskPanel` 用的是非流式 `/ask`，**没有任何前端组件消费流式端点**
> （`AskPanel.tsx` 走 `/api/ai-learning/ask`）。因此 L7 的验收以 `/api/chat/stream` 为准，
> 不要在无消费者的 `/api/ai-learning/ask/stream` 上空耗时间。

### L8 🔴 错题本按数字主键读写，完全没有属主条件 —— 本轮最大的未覆盖越权面

**初稿完全漏了这条**，且它比 `?user_id=` 更危险（不需要知道他人用户名）。

`api/review.py` 的真实接口是 `/api/review/questions` 下的 RESTful CRUD（**不是**初稿写的 `/api/review/list`）：

| 接口 | 现状 | 越权后果 |
|---|---|---|
| `GET /api/review/questions`（`:27-48`） | `repo.get_list(module, mastery_level, page, page_size)` —— **没有把 `user_id` 传进去**，repository 于是用默认 `"default"`（`wrong_question_repository.py:24,43`） | 🔴 登录后**仍返回 `default` 用户的错题** |
| `GET /api/review/questions/{id}`（`:51-58`） | `repo.get_by_id(question_id)` —— **只按数字主键**（`wrong_question_repository.py:18-20`） | 🔴 可读任意用户的错题 |
| `PUT /api/review/questions/{id}`（`:72-85`） | `repo.update(question_id, ...)` → 内部 `get_by_id` | 🔴 **可改**任意用户的错题 |
| `DELETE /api/review/questions/{id}`（`:88-93`） | `repo.delete(question_id)` → 内部 `get_by_id` | 🔴 **可删**任意用户的错题 |
| `POST /api/review/analyze`（`:96-129`） | 未传 `user_id` 给 `review_service.analyze`（其默认 `"default"`，`review_service.py:28`） | 🔴 分析结果**写入 `default` 用户**（L9） |

**修复要求（只加 `Depends(get_current_user)` 远远不够）：**
1. `list_questions` 必须把 `user.id` 传进 `repo.get_list(user_id=...)`；
2. `get_by_id` / `update` / `delete` **必须加属主条件**：
   `filter(WrongQuestion.id == qid, WrongQuestion.user_id == user_id)`；
3. 他人资源一律返回 **404（不是 403）**，避免泄漏「该 ID 是否存在」；
4. `POST /api/review/analyze` 与 `POST /api/review/questions`（create）必须由服务端强制写入 `user_id`，
   请求体不接受该字段。

> 同类排查：`ai_learning_service._persist_wrong_answers`（`ai_learning_service.py:475-492`）已正确传 `user_id` ✅，
> 它此前是在往 `default` 写——修好鉴权后才会写对。

### L9 🟠 多用户后错题会静默写入 `default` 用户

承 L8 第 5 行。`review_service.analyze`（`review_service.py:28`）与
`ai_learning_service._persist_wrong_answers` 都以 `user_id` 默认值为准。
在 `default` 仍是唯一用户时「看起来正常」，一旦多用户化：
**A 的小测错题会写进 `default` 的错题本**——既是数据串味，也是隐私泄漏。
**修复要求：** 同 L4，去掉默认值 + 强制透传。

### L10 🟡 ingest `--rebuild` 在多用户下会清掉所有人的学习态

```326:330:backend/scripts/ingest_ai_learning.py
        if args.rebuild:
            for model in (AiLearningReview, AiLearningProgress, AiLearningChunk):
                db.query(model).delete()        # ← 无 where：删掉【所有用户】的 progress 与 review
            db.commit()
```

**后果：** 多用户化后，第一次课程更新执行 `--rebuild` 就会**抹掉全部用户的学习进度、小测成绩与复习调度**
（私有资料 chunk 也会被一并删除）。而初稿 §10.1 仍把 `--rebuild` 当作 P2 的标准步骤，属于**危险建议**。

**修复要求：**
- 只重建**公共课程 chunk**（`owner_user_id = '__public__'`）；
- **禁止**删除任何用户维度的 `progress` / `review` / 私有 chunk；
- 进度播种交给 §6.6 的 `_ensure_user_seeded`，**不再由 ingest 给「某一个用户」写进度**
  （即移除 `upsert_progress(db, docs, args.user_id)` 与 `seed_reviews(db, args.user_id)` 的默认用户语义）。

### L11 🟡 公共卡用 NULL 表示会导致 ingest 幂等失效（初稿 §5.2 的约束语义错误）

初稿用 `owner_user_id IS NULL` 表示公共卡，唯一约束写成 `(owner_user_id, day, anchor)`。
**在 SQLite 下这是错的**：UNIQUE 把 **NULL 视为互不相同**，
因此多行 `(NULL, 1, 'day01:knowledge:1')` **可以同时存在**——唯一约束对公共卡完全失效，
ingest 的幂等依据（`ingest_ai_learning.py:122-131` 按 `(day, anchor)` 查已存在行）会被绕过，公共课重复入库。

**修复要求：** 见 §5.2，改用**哨兵值 + 部分唯一索引**。

### L12 🟡 新用户的复习队列无人播种

ingest 目前给 `default` 建全套 `ai_learning_review`（`seed_reviews`）。
初稿的 `_ensure_user_seeded()` 只保证了 Day 1 的**进度行**，**没保证复习行**。
新用户因此可能：Due 列表长期为空，直到第一次小测才由 `_reschedule_after_quiz` 建出 review 行——
与 `CHANGELOG.md` 中「长期未复习立刻产出逾期项」的既有体验不一致。

**修复要求：** 明确「注册 / 首次访问时按**公共 `knowledge` + 课程 `review` 卡**为该作者播种 review 行」，
播种基准日期取该用户首条 progress 的 `study_date`（或注册日），逻辑与 `seed_reviews` 对齐但**以 user 为参数**。

### L13 🟡 `AUTH_SECRET_KEY` 写进 `config.py` 不会在启动时生效

初稿要求在 `config.py` 的 `validate_config()` 里加必填校验。
经核对：**`validate_config()` 只被根目录旧 Streamlit 的 `app.py` 调用**（`app.py:6,58`、`utils/config.py:24`），
`backend/app/main.py` 的 `create_app()` **从不调用它**。
按初稿改，后端仍会**无密钥启动**（或每次进程用不同隐式密钥，令牌全部失效且问题隐蔽）。

**修复要求：** 在 `app/main.py` 的 startup 阶段**显式校验并拒绝启动**（见 §6.2）。

---

## 四、设计总览

### 4.1 隔离分层模型（本方案的骨架）

```text
┌──────────────────────────────────────────────────────────────────────┐
│ L0 平台公共层（全站唯一一份，只读）                                    │
│   • docs/ai-learning/*.md  →  ai_learning_chunk.owner_user_id='__public__'
│   • 课程知识卡 / 小测题库 / 25 天路线表                                │
│   写入方式：仅 CLI ingest（幂等 upsert），用户无法通过 API 写           │
├──────────────────────────────────────────────────────────────────────┤
│ L1 用户私有资料层（按 user_id 隔离）                                   │
│   • ai_learning_chunk.owner_user_id = <username>                      │
├──────────────────────────────────────────────────────────────────────┤
│ L2 用户学习态（按 user_id 隔离，已有列）                               │
│   • ai_learning_progress（进度 / 小测成绩 / 薄弱点）                   │
│   • ai_learning_review（间隔复习 + is_weak 的权威来源）                │
│   • wrong_questions（错题本）                                         │
├──────────────────────────────────────────────────────────────────────┤
│ L3 用户身份与画像                                                     │
│   • users（新增：账号 / 密码哈希；id = username）                      │
│   • user_profiles / study_plans                                       │
└──────────────────────────────────────────────────────────────────────┘

检索可见性规则（贯穿全栈的唯一判据）：
    visible(user) = (owner_user_id = '__public__')  OR  (owner_user_id = user.id)
```

**为什么课程共享而不是每用户复制一份？**
- 课程是**只读公共资产**，复制 N 份只增加冗余与 ingest 复杂度，不增加任何隔离强度；
- 检索索引按用户建一份 = 公共 ∪ 私有（§3 L1），公共部分的内容是共享的，重复的只是索引内存；
- 真正需要隔离的是**用户态**（进度/成绩/错题/复习）与**用户自建内容**，这两者已按 `user_id` 隔离。

> 若将来需要「用户可以删改课程卡」，再升级为「复制课程到用户命名空间」模型；
> `owner_user_id` 列可平滑支持该升级。

### 4.2 认证时序（Next.js BFF + httpOnly Cookie）

```text
【登录】—— 单一签发路径：只有 Route Handler 会写 Cookie
 浏览器 ──POST /api/auth/login (同源, 用户名/密码)──▶ Next Route Handler
                                                      └─▶ POST backend /api/auth/login
                                                          └─ 校验密码 → 签发 HS256 令牌
                                                      ◀── { token, user }
    Route Handler 把 token 写入 httpOnly Cookie（JS 读不到）
    ◀── { ok: true }，前端 router.push('/ai-learning')

【业务请求（含 SSE）】
 浏览器 ──GET /api/proxy/ai-learning/progress──▶ Next Route Handler
        （Cookie 自动携带、JS 无法读取）          └─ 读 Cookie → 验签 → 附 Authorization: Bearer <token>
                                                  └─▶ FastAPI /api/ai-learning/progress
                                                  ◀── JSON / SSE 流原样透传
    ◀── 同源回包

【未登录】
 proxy.ts 读到无有效 Cookie → 302 /login（乐观检查；matcher 见 §8.4）
 同时后端每个接口仍独立鉴权（真实防线，不依赖 proxy）
```

### 4.3 设计原则：默认拒绝

```text
1. 所有 /api/ai-learning/*、/api/plan/*、/api/review/*、/api/profile/*、/api/chat
   一律 Depends(get_current_user)，无例外（除 /api/auth/{register,login}）。
2. service / repository 的 user_id 一律必填，无默认值 —— 遗漏在调用点立刻炸掉。
3. 【按主键取资源】必须带属主条件，他人资源返回 404 —— 见 L8。
4. 检索可见性只有一个判据函数，不允许各 repository 各写一套 where 条件。
5. 流式端点的生成器内【不接触 DB】—— 见 L7。
6. proxy.ts 只做乐观重定向，不做信任边界（Next 官方明确：Proxy 不能作为唯一防线）。
```

---

## 五、详细设计（一）：数据模型

### 5.1 新增表 `users`

`backend/app/models/user.py`（新增）：

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | **str(50)** | **PK** | ★ **即用户名**，与既有五张表 `user_id` 列宽/语义完全一致 |
| `display_name` | str(50) | default "" | 展示名（如「胡小冬」） |
| `password_hash` | str(255) | not null | `pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>` |
| `is_active` | bool | default True | 停用标记（不删账号，保数据完整） |
| `is_platform_admin` | bool | default False | 仅用于 ingest 等维护操作；本轮无 UI |
| `seeded_at` | datetime\|NULL | | 🟠 **非空表示已为该用户播种过学习基线**，保证幂等 |
| `last_login_at` | datetime\|NULL | | |
| `created_at` / `updated_at` | datetime | server_default=now | |

### ★ 决策 A：用户主键策略（必须拍板，否则 P2 不能开工）

> **初稿自相矛盾**：§5.1 写 `users.id` 是 int PK，§6.3 又写 `user.id` 是 `String(50)` 且要与业务表对齐，
> JWT 载荷是 `"sub": user_id`。不先定一种，迁移脚本、`owner_user_id`、token、
> `get_by_id(payload["sub"])` 会全部对不上。

| 方案 | 内容 | 优点 | 代价 |
|---|---|---|---|
| **A1（推荐）用户名即身份** | `users.id = username`（`String(50)` PK） | 与五张表 `user_id` 天然对齐；`sub` 直接用；**零映射层**；改造面最小 | **用户名不可改**（改名需级联更新五张表 + 私有 chunk + 已签发令牌） |
| A2 稳定内部 ID | `users.id = uuid4().hex`，`username` 另设 unique 列；业务表存内部 ID | 用户名可改 | 迁移脚本要重写五张表的值；排查时 ID 不可读；`owners` 与展示名需 join |

**本方案采用 A1。** 理由：这是个人/内网项目，用户名即身份的可读性（库中直接看到 `huxiaodong`）
远大于「允许改名」的收益；且与既有 `String(50) user_id` 列零摩擦。
**全篇统一：任何地方提到 `user_id` / `owner_user_id` / `sub` 都是这个 `String(50)` 用户名。**

> ⚠️ **禁止** int PK + 到处 `str(id)` 的混合模型——那会让「`'default'` 迁移到 `'1'`」
> 这类不可读状态进入数据库，且 `String(50)` 与 `Integer` 的比较在 SQLite 下是隐式类型转换，易出隐蔽 bug。
>
> A1 的约束落实：注册接口需校验用户名格式（`^[a-zA-Z0-9_-]{3,32}$`），
> 因为它是主键、会进 URL 与 Cookie，不能含空格/中文/特殊字符。

> **`seeded_at` 的作用：** 平台课程是共享的，但**进度与复习基线必须按用户建立**。
> 新用户首次访问学习模块时，惰性播种（§6.6）。用 `seeded_at` 而非「查 progress 是否为空」判断，
> 避免用户主动清空进度后被反复重置。

> ⚠️ **必须同步注册模型：** 新增 `app/models/user.py` 后，**必须**把它加进
> `backend/app/models/__init__.py` 的 import 与 `__all__`。
> 该文件是模型注册的唯一入口：`app/main.py:11`（`create_all`）、
> `scripts/sync_schema.py:30`、`scripts/ingest_ai_learning.py:35` 都靠 `import app.models` 才能看到 `users` 表。
> 漏了这一步的表现是：`users` 表根本不创建，且报错点离根因很远。

### 5.2 修改 `ai_learning_chunk`

| 改动 | 说明 |
|---|---|
| ➕ `owner_user_id: str(50)`, **NOT NULL**, index | `'__public__'` = 平台公共课程卡；其它值 = 该用户的私有资料 |
| ➕ `origin: str(20)`，default `"course"` | `course`（ingest 生成）/ `user`（用户自建） |
| 🔁 唯一约束改造 | 见下方「决策 B」 |
| ♻️ `is_weak` 双语义拆分 | 见 §3 L2 |

### ★ 决策 B：公共卡唯一约束策略（必须拍板，否则 P2 不能开工）

> **初稿用 NULL 表示公共卡是错的**：SQLite 的 UNIQUE **把 NULL 视为互不相同**，
> 多行 `(NULL, 1, 'day01:knowledge:1')` 可共存 → 公共课程卡唯一约束失效 → ingest 幂等被绕过 → 重复入库。
> 表重建流程写得再清楚也救不回错误的约束语义。

| 方案 | 内容 | 评价 |
|---|---|---|
| **B1（推荐）哨兵值 + 部分唯一索引** | `owner_user_id` **NOT NULL**，公共卡用 `'__public__'`；<br>再建部分唯一索引保证公共卡在 `(day, anchor)` 上唯一 | ★ 语义清晰、单列可 join/可 index、无需 NULL 特判；<br>需 2 个索引而非 1 个 |
| B2 两条部分唯一索引（保留 NULL 语义） | `... (day, anchor) WHERE owner_user_id IS NULL`<br>+ `... (owner_user_id, day, anchor) WHERE owner_user_id IS NOT NULL` | 保留 NULL；但**两套判据**，每个查询都要 `IS NULL OR = ?`，易漏 |
| B3 保留 `uq(day, anchor)` + 私有卡带 user 前缀 anchor | 改动最小，不动约束 | 公共与私有 anchor 规则不一致，`anchor` 语义被污染；检索/幂等逻辑要分叉 |

**本方案采用 B1**，唯一索引定义：

```sql
-- 公共课程卡：同一 (day, anchor) 只有一行
CREATE UNIQUE INDEX uq_chunk_public_day_anchor
    ON ai_learning_chunk (day, anchor) WHERE owner_user_id = '__public__';
-- 每个用户私有资料：同一 (owner, day, anchor) 只有一行
CREATE UNIQUE INDEX uq_chunk_owner_day_anchor
    ON ai_learning_chunk (owner_user_id, day, anchor) WHERE owner_user_id <> '__public__';
```

配套约定：
- `'__public__'` 定义为一个常量（如 `app/models/ai_learning.py: PUBLIC_OWNER = "__public__"`），
  **全项目只引用常量，不写字面量**；§5.1 的用户名规则（不允许下划线开头）保证不会与真实用户名冲突；
- 可见性判据简化为 `owner_user_id = '__public__' OR owner_user_id = :uid`（无 NULL 特判）；
- **存量数据迁移时**：`UPDATE ai_learning_chunk SET owner_user_id = '__public__'`（历史 chunk 都是课程卡）。

> ⚠️ **约束变更必须手工处理 —— 这是本方案最容易低估的一步。**
> `scripts/sync_schema.py` 的文档字符串已明确自我限定：
> 「限制：仅支持补列。列的删除、类型变更、**约束变更需要手工处理**或引入 Alembic。」
> 也就是说 **`sync_schema` 只会把 `owner_user_id` / `origin` 两列加进来，
> 不会创建上述部分唯一索引、更不会把 `uq(day, anchor)` 换掉**。
>
> **正确做法（SQLite 官方的表重建流程）：**
> ```sql
> PRAGMA foreign_keys=off;              -- ① 关外键（ai_learning_review.chunk_id 引用本表）
> BEGIN;
> ALTER TABLE ai_learning_chunk RENAME TO ai_learning_chunk_old;
> CREATE TABLE ai_learning_chunk (...新定义，owner_user_id NOT NULL...);   -- ② 按新 ORM 定义重建
> INSERT INTO ai_learning_chunk (id, day, ..., owner_user_id, origin)
>     SELECT id, day, ..., '__public__', 'course' FROM ai_learning_chunk_old;  -- ③ 存量均为课程卡
> DROP TABLE ai_learning_chunk_old;
> -- ④ 重建两条部分唯一索引（见上）
> COMMIT;
> PRAGMA foreign_keys=on;               -- ⑤ 校验：PRAGMA foreign_key_check;
> ```
> ⚠️ 上面显式保留了 `id`，因此 `ai_learning_review.chunk_id` 的引用关系不受影响。
> 但**仍必须先备份 `backend/exam_agent.db`**，并在重建后核对孤儿行数为 0（验证命令见 §10.1）。

### 5.3 修改 `ai_learning_review`

| 改动 | 说明 |
|---|---|
| ➕ `is_weak: bool`，default False | 把**用户薄弱点**从全局 chunk 挪到按用户的复习记录（§3 L2） |
| 写入时机 | §6.6 播种 + 小测判分（`_reschedule_after_quiz`）时按该用户的错题更新 |

### 5.4 需要移除的默认值（清单，逐条对应实现任务）

| 文件 | 现状 | 改为 |
|---|---|---|
| `services/ai_learning_service.py` | `USER_ID = "default"` 常量（`:37`）+ 14 处 `user_id: str = USER_ID` | 删除常量；`user_id` 全部**必填** |
| `services/plan_service.py:28,85,99` | `user_id: str = "default"` | 必填 |
| `services/review_service.py:28,100` | `user_id: str = "default"` | 必填 |
| `services/profile_service.py:43,57` | `user_id: str = "default"` | 必填 |
| `services/material_service.py:13` | `user_id: str = "default"` | 必填（模块是空壳，一并收口） |
| `repositories/ai_learning_repository.py` | 8 处 `user_id: str = "default"` | 必填 |
| `repositories/wrong_question_repository.py:24` | `user_id: str = "default"` | 必填 |
| `api/plan.py:68,81` | **查询参数** `user_id: str = "default"` | **删除该参数**，改用 `current_user.id` |
| `api/profile.py:21,34` | **查询参数** `user_id: str = "default"` | 同上 |
| `api/review.py:37-42` | `repo.get_list(...)` **根本没传 user_id** | 传 `user.id`（L8） |
| `api/review.py:55,82,92` | `get_by_id/update/delete` 仅按数字主键 | **加属主条件，他人资源 404**（L8） |
| `api/review.py:106-114` | `analyze` 未传 `user_id` | 传 `user.id`（L8/L9） |
| `api/ai_learning.py:283,285` | 硬编码 `"default"` | ingest 改造（L10）后不再有单用户语义 |

> ✅ **已核对无需改动的项（初稿写错了，v2 更正）：**
> `PlanGenerateRequest`（`plan_schema.py:20-27`）、`ProfileUpdate`（`profile_schema.py:10-22`）、
> `ChatRequest`（`chat_schema.py:34-40`）、`WrongQuestionCreate/Update`（`review_schema.py:10,26`）
> **都不含 `user_id`**；`user_id` 只出现在**响应**模型里（`StudyPlanResponse:47`、`ProfileResponse:28`），
> 响应用户自己的 `user_id` 回显是合理的，**不必移除**。

> ⚠️ **api 层的 `user_id` 查询参数必须删除而不是「加个鉴权再沿用」**：
> 只要该参数还存在，就存在被伪造的可能。

### 5.5 历史数据归属迁移（`default` → 真实账号）

现状库里所有业务行的 `user_id = "default"`，这是**唯一学习者**的真实历史数据，
不能丢弃、也不能让它变成人人可见的公共数据。

> **决策 A 让迁移变得极简**：因为用户名即身份，可以**保留 `user_id = 'default'` 不变**，
> 只创建一条 `id='default'` 的 users 记录；但 `'default'` 不符合 §5.1 的用户名规则，故推荐直接改名。

新增 `backend/scripts/migrate_default_user.py`：

```text
方案 β（推荐，可读性好）：改名为 'huxiaodong'
  1. 交互式创建账号 'huxiaodong'（或 --username/--password 传入），校验未被占用
  2. UPDATE 五张表 SET user_id='huxiaodong' WHERE user_id='default'
       ai_learning_progress / ai_learning_review / wrong_questions / user_profiles / study_plans
  3. UPDATE ai_learning_chunk SET owner_user_id='huxiaodong' WHERE owner_user_id='default'  # 若已有私有卡
  4. 把该用户既有 progress 的薄弱点回填到 ai_learning_review.is_weak（§3 L2 的数据面）
  5. 设置 users.seeded_at = now()，避免二次播种覆盖历史进度
  6. --dry-run 只打印将影响的行数；不自动回滚（见 §11.2）
```

**验证命令（落地时须回填实际输出）：**
```bash
cd backend
python -m scripts.migrate_default_user --dry-run     # 先看影响行数
python -m scripts.migrate_default_user --username huxiaodong
python -m scripts.sync_schema --dry-run               # 应显示 0 处列差异
python -c "from app.core.database import SessionLocal; from app.models.ai_learning import AiLearningProgress as P; d=SessionLocal(); print(sorted({r.user_id for r in d.query(P).all()}))"
# 期望：['huxiaodong']，不再出现 'default'
```

---

## 六、详细设计（二）：后端认证与鉴权

### 6.1 新增文件

| 文件 | 职责 |
|---|---|
| `backend/app/models/user.py` | `User` ORM（`id` = username） |
| `backend/app/repositories/user_repository.py` | 按 id 查询、创建、更新登录时间 |
| `backend/app/services/security.py` | 🟠 **无第三方依赖**的密码哈希 + HS256 令牌（见 §6.2） |
| `backend/app/services/auth_service.py` | 注册 / 登录 / 取用户；`AuthError` 语义化异常 |
| `backend/app/schemas/auth_schema.py` | `RegisterRequest` / `LoginRequest` / `TokenResponse` / `UserResponse` |
| `backend/app/core/deps.py` | `get_current_user`、`get_current_user_optional` |
| `backend/app/api/auth.py` | `/api/auth/*` 路由 |
| `backend/app/services/login_throttle.py` | 最简内存限流（见 §6.7） |

### 6.2 密码哈希与令牌（零依赖实现要点）

**密码哈希** —— PBKDF2-HMAC-SHA256：

```python
ITERATIONS = 600_000            # OWASP 对 PBKDF2-HMAC-SHA256 的推荐下限
salt = os.urandom(16)
dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
# 存储：pbkdf2_sha256$600000$<b64(salt)>$<b64(dk)>
```

- 用**标准库** `hashlib` / `hmac` / `base64` / `secrets`，不引入 `passlib` / `bcrypt`；
- 校验用 `hmac.compare_digest()` 做**常量时间比较**；
- 迭代数写进哈希串，将来提高迭代数时**旧哈希仍可验证**，登录成功后再原地升级。

**令牌** —— 自签 HS256 JWT：

```python
# 头部 {"alg":"HS256","typ":"JWT"}，载荷 {"sub":username,"iat":...,"exp":...,"jti":...}
signing_input = b64url(header) + "." + b64url(payload)
signature = hmac.new(secret, signing_input, hashlib.sha256).digest()
token = signing_input + "." + b64url(signature)
```

- 校验顺序：**先验签名（`compare_digest`）→ 再验 `exp`**，顺序不可颠倒；
- `alg` 必须**白名单硬校验**为 `HS256`，拒绝 `none`；
- 密钥 `AUTH_SECRET_KEY` 从 `.env` 读取。

> ★ **`AUTH_SECRET_KEY` 的启动校验必须写在 `app/main.py`（修正 L13）**：
> `config.py` 的 `validate_config()` **只被根目录旧 Streamlit 的 `app.py` 调用**
> （`app.py:6,58`），`backend/app/main.py` 的 `create_app()` **从不调用它**。
> 按初稿只改 `config.py`，后端仍会无密钥启动，或每次进程用不同隐式密钥。
>
> ```python
> # backend/app/main.py 的 startup 中
> @app.on_event("startup")
> async def on_startup():
>     missing = validate_config(settings)      # 含 AUTH_SECRET_KEY
>     if missing:
>         raise RuntimeError(f"缺少必需配置：{missing}，拒绝启动。见 backend/.env.example")
>     Base.metadata.create_all(bind=engine)
> ```
> 同时更新 `backend/.env.example` 增补 `AUTH_SECRET_KEY=`（占位符，不填真实值）。

### 6.3 鉴权依赖（唯一身份来源）

```python
# backend/app/core/deps.py
def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """从 Authorization: Bearer <token> 解析当前用户；失败一律 401。

    绝不允许回落到任何默认用户——这正是本次要根除的问题。
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "未登录", headers={"WWW-Authenticate": "Bearer"})
    payload = verify_token(authorization.split(" ", 1)[1].strip())   # 验签 + 验 exp + 校验 alg
    if not payload:
        raise HTTPException(401, "登录已失效，请重新登录", headers={"WWW-Authenticate": "Bearer"})
    user = UserRepository(db).get_by_id(payload["sub"])   # ★ sub 就是 username（决策 A1）
    if not user or not user.is_active:
        raise HTTPException(401, "账号不存在或已停用")
    return user
```

**关键约定：** 全项目**只有这一个函数**能决定「当前用户是谁」，`user.id` 是 `String(50)` 用户名。

### 6.4 打通 `/api/chat` 的身份透传链（修 §2.3 的断链）

| 文件 | 改动 |
|---|---|
| `api/chat.py` | 两个端点加 `user: User = Depends(get_current_user)`；流式端点按 §3 L7 的模式：**端点内查库 → 生成器只做 LLM** |
| `services/router_service.py` | `route_chat` / `route_chat_stream` 增加 `user_id: str` 参数并注入 `context` |
| `agents/orchestrator_agent.py` | ✅ **已核对，无需改动**：`dispatch`/`dispatch_stream`（`:34,49`）只做 `_AGENT_MAP` 查表后把 `context` **原样下传** |
| `agents/ai_learning_agent.py` | 改为接受**已构建好的 messages**（或提供 `build_messages()` 供端点调用）；**删除自建 `SessionLocal()` 兜底**，且**不再从 `context` 取 db**（避免跨线程 Session，见 L7） |

> 删除 `SessionLocal()` 兜底是刻意的：它让「没有 db」静默变成「用一个无身份的会话」，
> 正是 L4 那类越权得以长期潜伏的原因。但**替代方案不是「从 context 取 db」**——
> 而是「让查库发生在端点内」，理由见 §3 L7。

### 6.5 服务端会话记忆的说明

`app/memory/session_memory.py` 的 `trim_history()` 是**纯函数**，会话历史由**前端**持有并逐次上传，
后端不存储、不按用户区分。因此**本轮无需改动**——但需在文档中明确记录这一事实，
避免后来者误以为「后端有共享会话」。

### 6.6 新用户的播种（修 L5 / L12）

`_ensure_user_seeded(db, user)`：以 `users.seeded_at` 为幂等标记，**一次性建立两类基线**：

| 播种内容 | 规则 | 不做的后果 |
|---|---|---|
| `ai_learning_progress` Day 1 行 | `study_date=""`、`mastery_status="待评估"`、空薄弱点 | `save_quiz_result` 静默丢成绩（L5） |
| `ai_learning_review` 行 | 为该用户播种**公共 `knowledge` + 课程 `review`** 卡的 review 行；基准日期取该用户首条 progress 的 `study_date`（空则取注册日） | Due 列表长期为空（L12） |

- 逻辑与 `scripts/ingest_ai_learning.seed_reviews` 对齐，但**以 user 为参数**；
- **播种后不设置任何 `quiz_score`**——新用户必须从 Day 1 开始，不得继承原学习者的成绩；
- 播种完成后置 `seeded_at = now()`。

### 6.7 登录限流（修 Q3，建议本轮做）

PBKDF2 600k 迭代意味着**一次登录尝试就要几百毫秒 CPU**——
不限流时，开放注册 + 无限尝试既能把密码爆破掉，也能把进程打满（DoS）。

最简实现（进程内存，`services/login_throttle.py`）：
- 键：`(username, client_ip)`；窗口 60s 内失败 ≥ 5 次 → 锁定 60s，返回 429；
- 登录成功即清零计数；
- 明确记录局限：多 worker / 重启会重置（个人项目可接受，不引入 Redis）。

---

## 七、详细设计（三）：API 契约变更

### 7.1 新增 `/api/auth/*`

| 方法 | 路径 | 请求 | 响应 | 鉴权 |
|---|---|---|---|---|
| POST | `/api/auth/register` | `{username, password, display_name?}` | `{token, user}` | 否（受 `registration_open` 开关控制） |
| POST | `/api/auth/login` | `{username, password}` | `{token, user}` | 否（受限流约束） |
| GET | `/api/auth/me` | — | `UserResponse` | ✅ |
| POST | `/api/auth/logout` | — | `{ok: true}` | ✅（令牌无状态，登出删 Cookie） |

**注册开放策略（Q1）：** 默认 **A + `registration_open` 配置开关**（内网自用足够，可一键关闭）。
`username` 校验 `^[a-zA-Z0-9_-]{3,32}$`（§5.1，因为它同时是主键与 URL 片段）；
口令强度：长度 ≥ 8 且同时含字母与数字。

**错误信息统一为「用户名或密码错误」**，不区分「用户不存在」与「密码错误」（避免用户名枚举）。

### 7.2 改造既有接口：删除 `user_id` 查询参数

| 接口（真实路径） | 现状 | 改为 |
|---|---|---|
| `GET /api/plan/list` | `?user_id=default`（`plan.py:68`） | 删除参数；取当前用户 |
| `GET /api/plan/latest` | `?user_id=default`（`plan.py:81`） | 同上 |
| `GET /api/profile/` | `?user_id=default`（`profile.py:21`） | 同上 |
| **`PUT /api/profile/`** | `?user_id=default`（`profile.py:34`） | 同上（★ 初稿误写为 `POST /api/profile`） |
| `POST /api/plan/generate` | 无 user_id（用默认） | 取当前用户并落库归属 |
| **`GET /api/review/questions`** | **未传 user_id 给 repo**（L8） | 传 `user.id` |
| **`GET/PUT/DELETE /api/review/questions/{id}`** | **仅按数字主键**（L8） | 加属主条件，他人 **404** |
| **`POST /api/review/questions`** | body 无 user_id | 服务端强制写 `user.id` |
| `POST /api/review/analyze` | 未传 user_id（L9） | 传 `user.id` |
| `POST /api/chat`、`/api/chat/stream` | 无身份 | 加鉴权 + 透传 `user_id`（§6.4） |
| `/api/ai-learning/*`（**共 10 个**） | 无身份 | 加鉴权 + 透传 `user.id` |
| `POST /api/ai-learning/ingest` | 无鉴权 | **下线**（L3） |

> ★ **`/api/ai-learning/*` 实际有 10 个端点**（初稿写 8 个）：
> `ask`、`ask/stream`、`progress`、`outline`、`lesson`、`quiz`、`quiz/submit`、
> `review/due`、`review/{chunk_id}/complete`、`ingest`。
>
> ★ **鉴权范围不止 `ai-learning`**：还必须覆盖
> `/chat`、`/review`（错题本页）、`/api/material/*`，以及首页 `redirect("/chat")`（`app/page.tsx:4`）。

### 7.3 新增用户私有资料接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ai-learning/materials` | 列出**当前用户**的私有资料卡（`owner_user_id = user.id`） |
| POST | `/api/ai-learning/materials` | 新增一条私有资料卡（`origin="user"`，服务端赋 `anchor`） |

- 写入时 `owner_user_id` **由服务端强制赋值**，请求体不接受该字段（防越权写入他人空间）；
- 写入成功后调 `retriever.invalidate(user_key)` 使**该用户**索引失效（不得全量清空其他用户缓存）；
- 本轮**不做上传 UI**（对齐既有决策「不做笔记上传接口」），仅开通 API 与检索可见性。

---

## 八、详细设计（四）：前端（Next.js 16）

> ⚠️ **实现前必读**（`frontend/AGENTS.md` 强制要求）：
> `frontend/node_modules/next/dist/docs/01-app/02-guides/authentication.md`
> 与 `.../03-api-reference/03-file-conventions/proxy.md`。
> **但示例代码不要照抄**——见 §8.3 的依赖冲突说明。

### 8.1 Next.js 16 关键差异（已核对，勿照搬旧写法）

| 项 | 旧习惯（❌ 不要用） | Next.js 16 正确写法（✅） |
|---|---|---|
| 路由拦截文件 | `middleware.ts` | **`proxy.ts`**（本版已改名） |
| 导出函数名 | `export function middleware(req)` | **`export default async function proxy(req)`** |
| `cookies()` | 同步返回值 | **`await cookies()`**（异步） |
| 数据访问 | 页面里直接 `fetch` 后端 | **DAL（`app/lib/dal.ts`）+ React `cache()`** |
| 鉴权位置 | 在 `layout.tsx` 里检查 | **靠近数据源**（页面/叶子组件/DAL）——layout 在 Partial Rendering 下不会每次重渲染 |

### 8.2 新增/修改文件清单

| 文件 | 类型 | 职责 |
|---|---|---|
| `frontend/app/lib/session.ts` | 新增 | `verifySessionToken` / `createSession` / `deleteSession`；**不引 `server-only`**，用内置 WebCrypto 验签（§8.3） |
| `frontend/app/lib/dal.ts` | 新增 | `verifySession()`（`cache()` 包裹）、`getCurrentUser()`、`requireUser()` |
| `frontend/proxy.ts` | 新增 | 乐观检查 + **matcher 排除规则**（§8.4） |
| `frontend/app/login/page.tsx` | 新增 | 登录页（客户端表单 → `POST /api/auth/login`） |
| `frontend/app/register/page.tsx` | 新增 | 注册页 |
| `frontend/app/api/auth/{login,register,logout}/route.ts` | 新增 | ★ **唯一的 Cookie 写入点**：代理到后端 → 写/删 httpOnly Cookie |
| `frontend/app/api/proxy/[...path]/route.ts` | 新增 | **统一 BFF 代理**：读 Cookie → 验签 → 附 Bearer → 转发（含 SSE 透传，§8.5/§8.6） |
| `frontend/services/http.ts` | 新增 | 同源 `fetch` 封装：统一错误处理 |
| `frontend/services/{aiLearning,chat,review}Service.ts` | 改 | `API_BASE_URL` → 同源 `/api/proxy/...` |
| `frontend/app/layout.tsx` | 改 | 顶部导航加入「当前用户 / 退出登录」 |

### ★ 决策 C：单一签发路径（修初稿 §8.2 的重复设计）

> **初稿同时要 `app/actions/auth.ts`（Server Action）和 `app/api/auth/*/route.ts`（Route Handler）**，
> 两条路都会写 Cookie，Cookie 属性、错误格式、续期逻辑极易分叉。

**本方案只保留 Route Handler 一条路**：

```text
表单（客户端组件）── fetch POST /api/auth/login ──▶ app/api/auth/login/route.ts
                                                      └─ 转发后端 → 拿到 token
                                                      └─ 写 httpOnly Cookie（唯一写入点）
                                                      └─ 返回 { ok, user }
前端 router.push('/ai-learning')
```

- **删除 `app/actions/auth.ts`**（不使用 Server Action 写 Cookie）；
- 登录/注册页用客户端组件 + `useState` 处理错误（与项目既有页面模式一致，见 CHG-005「客户端数据获取沿用 useState 三元组」）；
- 业务请求全部走 BFF 代理，不经过 `app/api/auth/*`。

### 8.3 Cookie 与令牌约定（修初稿的模型混用）

> **初稿把两套模板揉在了一起**：既说 Cookie 里放后端 HS256 JWT、前端只验签不签发，
> 又照抄 Next 官方示例的 `encrypt`/`decrypt`（那是 **jose 另签一层 session** 的做法）；
> 还说「单令牌 + 滑动续期」，但 Cookie 只设了 7 天 `maxAge`、没有任何续期算法。
> 照抄官方示例会引入 **`jose` + `server-only` 两个新依赖**，与文首「新增依赖 0 个」冲突
> （`frontend/package.json` 目前只有 `next/react/react-dom`）。

**本方案统一为：**

```ts
// Cookie 里【就是后端签发的那个 JWT】，不再另包一层加密
cookieStore.set('session', backendToken, {
  httpOnly: true,                                   // ★ 防 XSS 窃取
  secure: process.env.NODE_ENV === 'production',    // 本地 http 开发需为 false
  sameSite: 'lax',
  path: '/',
  maxAge: 60 * 60 * 24 * 7,                         // 与后端 exp 对齐
});
```

| 关注点 | 约定 |
|---|---|
| Cookie 内容 | 后端 JWT 原文，**不套第二层 encrypt** |
| 前端验签 | 用**内置 WebCrypto**（`crypto.subtle.importKey('raw', ..., {name:'HMAC', hash:'SHA-256'}, ...)` + `verify`）或 `node:crypto` 的 `createHmac`——**均为标准运行时能力，不新增依赖** |
| 是否需要 `server-only` | **不需要**。用 `proxy.ts` / Route Handler / Server Component 的运行边界保证服务端执行即可（`proxy.ts` 本就只在服务端跑） |
| 谁能签发 | **只有后端**。前端只验签与转发，**不做签发** |
| 滑动续期 | **本轮不做**（初稿的矛盾承诺已删除）。令牌 7 天有效，过期即重新登录 |

> 若将来确实要滑动续期，由 BFF 在 `exp` 过半时调后端换发新令牌并 `Set-Cookie`——
> 那是一次独立的小改动，不混在本轮。

### 8.4 `proxy.ts` 的 matcher（修初稿缺失的排除规则）

> Next 16 文档明确：**不配 `matcher` 会拦所有请求**（含 `/login`、`/register`、`/api/auth/*`、静态资源）。
> 初稿只写了「无 Cookie → 302 `/login`」，**没写排除规则，会直接导致登录页重定向死循环**
> （访问 `/login` → 无 Cookie → 又 302 到 `/login`）。

```ts
// frontend/proxy.ts
export const config = {
  matcher: [
    // 只拦页面路由，排除：/login /register /api/* /_next/* 与带扩展名的静态文件
    '/((?!login|register|api|_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|svg|ico|css|js)$).*)',
  ],
};
```

- **`/api/proxy/*` 不在 proxy 里做 302**，让 BFF 自己回 **401**。
  否则 fetch/SSE 会收到 HTML 登录页（`<html>...`），前端解析 JSON 时报错难排查；
- `/api/auth/*` 同样排除（登录本身不能要求已登录）；
- 静态资源排除，避免每次请求图片都跑一遍验签。

### 8.5 BFF 转发路径映射（修初稿缺失，漏了会整批 404）

> 初稿只写了「转发到后端」，**没写 `/api` 前缀怎么拼**。漏掉会整批 404。

| 前端（同源） | 后端上游 |
|---|---|
| `/api/proxy/ai-learning/progress` | `http://localhost:8000/api/ai-learning/progress` |
| `/api/proxy/chat/stream` | `http://localhost:8000/api/chat/stream` |
| `/api/proxy/review/questions` | `http://localhost:8000/api/review/questions` |
| `/api/proxy/plan/list` | `http://localhost:8000/api/plan/list` |

```ts
// app/api/proxy/[...path]/route.ts
const upstream = `${BACKEND_URL}/api/${params.path.join('/')}`;   // ★ 必须补回 /api 前缀
```

其他要求：
- **只透传白名单前缀**（`ai-learning` / `chat` / `review` / `plan` / `profile`），
  **不得**放行任意路径（否则代理变成开放转发器，还能打通后端的 `/api/auth/*` 造成混乱）；
- 上游响应头只透传必要项；
- **绝不把 `Authorization` / Cookie 打进日志**（见 §10.6）。

### 8.6 SSE 流式透传注意点

> ⚠️ **前置依赖**：先修完 L7（P1.6）。否则后端生成器本身就不干净，
> 前端代理无论怎么写都测不出真流式，会浪费排查时间在错误的地方。

1. 直接把后端的 `ReadableStream` 作为 `Response` body 返回（**不要 `await res.text()`**，
   否则会等到流结束才回包，流式体验全失）；
2. 透传 `Content-Type: text/event-stream`、`Cache-Control: no-cache`、`X-Accel-Buffering: no`；
3. 声明 `export const dynamic = 'force-dynamic'`（代理路由不得被静态化/缓存）；
4. **落地时必须实测「首字节到达时间 < 总时长」**（§10.5），
   不能只靠「页面能出字」判断（可能整体缓冲后一次性吐出）。

> **验收范围收窄（修初稿）**：`AskPanel` 走的是**非流式** `/ask`，
> **当前没有任何前端组件消费流式端点**。因此 §10.5 的流式验收**以 `/api/chat/stream` 为准即可**，
> 不要在无消费者的 `/api/ai-learning/ask/stream` 上空耗。

---

## 九、分阶段实施计划

> 每阶段结束都应是**可运行、可验证**的状态。

### ★ 决策 D：阶段顺序与发布窗口（修初稿「每阶段可运行」不成立的问题）

初稿的阶段划分有 3 处会导致中间态不可运行，v2 修正如下：

| 初稿问题 | 修正 |
|---|---|
| P0 把 `AUTH_SECRET_KEY` 改成必填 → 现有部署立刻起不来 | 密钥**随 P0 一起写入 `.env` 与 `.env.example`**；startup 校验同批加，报错文案指向 `.env.example` |
| P1 全接口要登录、P4 才改前端 → 中间多天 UI 全 401 | **P1 与 P4 必须同一发布窗口交付**（后端鉴权 + BFF + 登录页 + 服务层同源改造一起上） |
| 既有测试更新放在 P5，但 P1 之后立刻会挂 | **测试改写并进 P1**（见下） |

> **测试影响面已核对（好消息）**：5 个测试里**只有 1 个走 HTTP**
> （`tests/verify_ai_learning_api.py:19-23` 用 `TestClient(app)`）；
> 其余 4 个（`test_ai_learning_parser` / `test_retriever` / `test_quiz_progression` / `test_lesson_service`）
> 直接调 service/repository，**不受鉴权影响**，只需跟着去掉 `user_id` 默认值补参数。
> 因此 P1 的测试改写成本可控，主要工作量在 `verify_ai_learning_api.py` 增加登录并带 Bearer 头。

### P0 — 后端鉴权地基

| 任务 | 产出 |
|---|---|
| 0.1 `User` 模型 + `users` 表 + 注册进 `models/__init__.py` | `models/user.py` |
| 0.2 `security.py`（PBKDF2 + HS256，纯标准库） | 单测：正确/错误密码、篡改签名、过期、`alg=none` 拒绝 |
| 0.3 `auth_service` + `user_repository` + `/api/auth/*` | 4 个端点可用 |
| 0.4 `get_current_user` 依赖 | `core/deps.py` |
| 0.5 **`app/main.py` startup 显式校验 `AUTH_SECRET_KEY`**（L13）+ 更新 `.env` / `.env.example` | 缺密钥拒绝启动 |
| 0.6 `services/login_throttle.py`（§6.7） | 连续失败锁定 |

**验收：** 注册→登录→`/api/auth/me` 全通；篡改令牌得 401；无 `AUTH_SECRET_KEY` 时启动失败并给出明确提示。

### P1 — 全接口鉴权、`user_id` 收口与越权修复（破坏性变更，与 P4 同窗口）

| 任务 | 产出 |
|---|---|
| 1.1 删除 §5.4 列出的**全部** `user_id` 默认值与查询参数 | 见 §5.4 |
| 1.2 所有业务路由挂 `Depends(get_current_user)` | 未登录一律 401 |
| 1.3 **L8：错题本 `/api/review/questions` 全套加属主条件**，他人资源 404 | ★ 本轮最关键的安全修复 |
| 1.4 **L9：`analyze`/`create` 强制写入 `user.id`** | 错题不再写进 `default` |
| 1.5 打通 `/api/chat` 的 `user_id` 透传链（§6.4，按 L7 模式） | 聊天模块身份正确 |
| 1.6 **L7：两个流式端点改为「端点内查库 → 生成器不碰 DB」**（§3 L7） | 流式安全且真流式 |
| 1.7 下线 `/api/ai-learning/ingest`（L3） | 攻击面收敛 |
| 1.8 `save_quiz_result` 改 upsert + `_ensure_user_seeded`（L5/L12） | 新用户成绩不丢、Due 列表非空 |
| 1.9 **改写 `tests/verify_ai_learning_api.py`**（登录 + Bearer）+ 4 个单测补参 | 回归保持绿 |

**验收：** 未登录访问受保护接口全部 401；A 用户拿不到**也改不动** B 用户数据（含按 ID）；
`python tests/verify_ai_learning_api.py` 通过。

### P2 — 检索与 chunk 所有权（本方案技术核心）

| 任务 | 产出 |
|---|---|
| 2.1 `ai_learning_chunk` 加 `owner_user_id`（NOT NULL，哨兵 `'__public__'`）/ `origin` + **两条部分唯一索引**（决策 B） | ⚠️ SQLite 需**重建表**（§5.2） |
| 2.2 `ai_learning_review` 加 `is_weak`；`is_weak` **双语义拆分**（L2） | 课程复习块标记不丢 |
| 2.3 **重写 `Retriever` 缓存为「每用户一份索引 = 公共 ∪ 私有」**（L1） | `_cache[user_id] = ((public_sig, private_sig), index)` |
| 2.4 检索查询加 `visible(user)` 过滤 | 统一判据函数 |
| 2.5 `invalidate(user_key)` 精确失效 | 不再整表清空 |
| 2.6 私有资料 API（§7.3） | 写入强制归属当前用户 |
| 2.7 **`ingest_ai_learning.py` 多用户语义改造**（L10）：`--rebuild` 只重建公共卡 | 不再抹掉用户数据 |

**验收：** ★ 多用户隔离回归测试（§10.4）全绿；A 的私有资料不出现在 B 的检索结果里。

### P3 — `default` 历史数据迁移

| 任务 | 产出 |
|---|---|
| 3.1 `scripts/migrate_default_user.py`（含 `--dry-run`） | 归属迁移（§5.5） |
| 3.2 薄弱点回填到 `ai_learning_review.is_weak` | L2 数据面修复 |
| 3.3 设置 `seeded_at`，防二次播种 | 历史进度不被覆盖 |

### P4 — 前端登录与会话（与 P1 同窗口）

| 任务 | 产出 |
|---|---|
| 4.1 `session.ts`（WebCrypto 验签，**不引 jose**）/ `dal.ts` / `proxy.ts`（含 matcher） | 会话地基 |
| 4.2 登录页 + 注册页（客户端表单 → `/api/auth/*`） | **单一签发路径**（决策 C） |
| 4.3 `app/api/proxy/[...path]/route.ts`（含 `/api` 前缀补全 + SSE 透传 + 白名单） | 统一同源入口 |
| 4.4 `services/*.ts` 改同源；`layout.tsx` 加用户信息与退出 | 前端收口 |

### P5 — 文档与全量回归

| 任务 | 产出 |
|---|---|
| 5.1 更新 `CHANGELOG.md`（**合并为 1 条 CHG + 分阶段小节**，Q4）+ 第二节当前状态 | 按 AGENTS.md 首要规则 |
| 5.2 更新 `AGENTS.md` 开发命令（迁移脚本、建号脚本） | |
| 5.3 全量回归既有测试 | 见 §10.2 |

**工作量估算：** P0≈2d，P1≈3d（含 L7/L8/L9 与测试改写），P2≈3.5d，P3≈1d，P4≈4d，P5≈1d，
**合计约 14.5 人日**（含余量 16–19 人日）。

---

## 十、验证方案

> 遵循 `AGENTS.md`：「不接受『应该没问题』」。

### 10.1 数据库重建与建表

```bash
cd backend
# ① 强制先备份（P2.1 的表重建不可逆）
copy exam_agent.db exam_agent.db.bak      # Windows；Linux/macOS 用 cp

python -m scripts.sync_schema --dry-run   # 期望：报告 ai_learning_chunk / ai_learning_review 的缺失列
python -m scripts.sync_schema             # 幂等补齐新增列（⚠️ 不处理唯一约束/索引，见 §5.2）
python scripts/rebuild_chunk_table.py     # P2.1 专用的表重建（按 §5.2 流程；落地时新增）

# 校验两条部分唯一索引已建（期望：含 uq_chunk_public_day_anchor 与 uq_chunk_owner_day_anchor）
python -c "import sqlite3;c=sqlite3.connect('exam_agent.db');print([r[0] for r in c.execute(\"select name from sqlite_master where type='index' and tbl_name='ai_learning_chunk'\")])"

# 校验存量 chunk 全部归属公共层（期望：owner_user_id 全部为 '__public__'，无 NULL）
python -c "import sqlite3;c=sqlite3.connect('exam_agent.db');print(c.execute('select owner_user_id, count(*) from ai_learning_chunk group by 1').fetchall())"

# 校验重建未产生孤儿复习行（期望：0）
python -c "import sqlite3;c=sqlite3.connect('exam_agent.db');print(c.execute('select count(*) from ai_learning_review r left join ai_learning_chunk k on k.id=r.chunk_id where k.id is null').fetchone()[0])"

# ★ 幂等性实测（L11 的直接验收）：连续 ingest 两次，公共卡数量必须不变
python -m scripts.ingest_ai_learning --check
python -m scripts.ingest_ai_learning --check
python -c "import sqlite3;c=sqlite3.connect('exam_agent.db');print(c.execute(\"select count(*) from ai_learning_chunk where owner_user_id='__public__'\").fetchone()[0])"
# 期望：两次数字相同（37 条 + route 块），不得翻倍

uvicorn app.main:app --reload
```

> ⚠️ **执行顺序约束（重要）**：`ingest --rebuild` 在修复 L10 之前会清空三张表，
> 因此**必须先完成 P2.7 的 ingest 改造，再执行任何重建**；
> 且 **P3 的归属迁移必须在重建与重新入库之后**（迁移的是用户数据，不重建）。
> **正确顺序：P2.1 重建 → P2.7 ingest 改造 → 重新 ingest → P3 迁移。**

### 10.2 既有测试全量回归（不得回归）

```bash
cd backend
python tests/test_ai_learning_parser.py
python tests/test_retriever.py
python tests/test_quiz_progression.py
python tests/test_lesson_service.py
python tests/verify_ai_learning_api.py   # ★ P1 已改写为带登录
```

### 10.3 鉴权接口验证

```bash
# 注册（期望 200 + token）
curl -s -X POST localhost:8000/api/auth/register -H "Content-Type: application/json" \
  -d '{"username":"u1","password":"pass1234"}'

# 未带令牌访问受保护接口（期望 401）
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/api/ai-learning/progress

# 篡改令牌（期望 401，不得放行）
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/api/auth/me \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.tampered.sig"

# 旧越权入口必须失效（期望 401 或 422，绝不能返回他人计划）
curl -s -o /dev/null -w "%{http_code}\n" "localhost:8000/api/plan/list?user_id=someone_else"

# ★ L8 验收：用 A 的令牌按 ID 读写 B 的错题，必须 404（不是 200/403）
curl -s -o /dev/null -w "GET:%{http_code}\n"  localhost:8000/api/review/questions/<B的ID> -H "Authorization: Bearer <A的token>"
curl -s -o /dev/null -w "PUT:%{http_code}\n"  -X PUT localhost:8000/api/review/questions/<B的ID> \
  -H "Authorization: Bearer <A的token>" -H "Content-Type: application/json" -d '{"module":"篡改"}'
curl -s -o /dev/null -w "DEL:%{http_code}\n"  -X DELETE localhost:8000/api/review/questions/<B的ID> \
  -H "Authorization: Bearer <A的token>"

# 登录限流（期望第 6 次起 429）
for i in $(seq 1 6); do curl -s -o /dev/null -w "%{http_code} " -X POST localhost:8000/api/auth/login \
  -H "Content-Type: application/json" -d '{"username":"u1","password":"wrong"}'; done; echo
```

### 10.4 ★ 多用户数据隔离回归测试（本方案的核心验收）

新增 `backend/tests/test_user_isolation.py`（沿用「可直接 `python` 运行、对数据库副本操作」的风格）：

```text
用例 1  A 的私有资料卡不出现在 B 的 search() 结果里                    ← 验 L1
用例 2  同一用户连续检索稳定；A/B 交替检索互不污染（索引缓存键正确）      ← 验 L1（每用户一份索引）
用例 3  A 的进度/小测成绩不被 B 的 build_progress_context 读到
用例 4  A 的错题不出现在 B 的错题列表
用例 5  ★ 用 B 的 question_id 调 get_by_id/update/delete 均不得命中    ← 验 L8
用例 6  A 完成复习不改变 B 的 review 间隔
用例 7  课程「复习块」的 is_weak 与用户薄弱点 is_weak 分别正确          ← 验 L2 双语义
用例 8  查询参数里塞 user_id 不影响归属（服务端强制覆盖）               ← 验 L4
用例 9  新用户首次访问后 review 行已播种（Due 列表口径可算）            ← 验 L12
用例 10 ingest --rebuild 后用户 progress/review 仍在                   ← 验 L10
```

**运行：** `python tests/test_user_isolation.py`（期望：全部 PASS，退出码 0）

### 10.5 前端验证

```bash
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/next/dist/bin/next build
node scripts/test-markdown-blocks.mjs     # npm run test:markdown 若触发 wsl 拦截则直接跑 .mjs
```

**SSE 真流式实测（以 `/api/chat/stream` 为准，见 §8.6）：**

```bash
# 后端直连：观察首字节是否远早于过程结束
curl -N -X POST localhost:8000/api/chat/stream -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"module":"大模型学习","message":"什么是 HNSW？"}'

# 经 BFF 代理：与上面输出节奏应当一致，不得变成「停顿后一次性吐出」
curl -N -X POST localhost:3000/api/proxy/chat/stream -H "Content-Type: application/json" \
  --cookie "session=<cookie>" \
  -d '{"module":"大模型学习","message":"什么是 HNSW？"}'
```

**判定标准：** 若 BFF 输出节奏与直连不一致（直连逐字、代理一次性），
问题在 `route.ts`（违反 §8.6 第 1 条）；若**两者都是一次性**，则 L7 未修好。

**手工验收清单：**
- [ ] 未登录访问 `/ai-learning` → 重定向 `/login`
- [ ] **`/login` 与 `/register` 可正常打开（不重定向循环）** ← 验 §8.4 matcher
- [ ] 注册新账号 → 看板显示**全新进度（Day 1，非原用户的 Day 4）**
- [ ] 新账号的到期复习列表**非空**（已播种）← 验 L12
- [ ] 退出登录 → 再访问受保护页面被拦；DevTools 中 `document.cookie` **读不到 session**
- [ ] 登录 A 与 B，交叉核对进度/错题/复习互不可见；**A 无法通过 `/review/{id}` 打开 B 的错题**
- [ ] 代理路径映射正确：`/api/proxy/ai-learning/progress` 有响应（非 404）← 验 §8.5

### 10.6 安全检查清单

- [ ] `AUTH_SECRET_KEY` 未硬编码、未提交、已进 `.env.example`（占位符）
- [ ] **无密钥时后端拒绝启动**（且报错文案指向 `.env.example`）← 验 L13
- [ ] 密码哈希串不含明文；日志不打印密码与令牌
- [ ] **BFF 代理层不把 `Authorization` / Cookie 写入日志** ← 新增
- [ ] BFF 代理只放行白名单前缀，不能转发任意路径
- [ ] `alg=none`、签名篡改、过期令牌三类伪造全部被拒
- [ ] 登录失败信息不区分「用户不存在/密码错」；连续失败触发限流（429）
- [ ] `grep -rn 'user_id="default"' backend/app` 与
      `grep -rn 'user_id: str = "default"' backend/app` **均 0 命中** ← 修正后的判据，见下

> ★ **关于「0 命中」的判据修正**：初稿要求 `grep '"default"' backend/app` 期望 0 命中，
> 但 ORM 列定义里本就有 `default="default"`（`models/ai_learning.py:112,171`、`wrong_question.py:62`、
> `study_plan.py:21`、`user_profile.py:21`），该判据**永远不可能通过**，且初稿并未要求改列默认值。
> **正确判据：只针对 API/service 的调用路径**，即上面两条 grep；
> ORM 列默认值保留作为建表兜底（写入路径已由必填参数保证），若决定连列默认一起删，
> 需同时改 5 个模型文件并重跑 `sync_schema`。
>
> 另外，多用户化后「默认用户」的概念本身应消失，建议把列默认值统一改为
> **无默认（`nullable=False` 且不设 default）**，由写入路径强制赋值——这是 P2 的可选项，需在 CHG 中说明取舍。

---

## 十一、风险、遗留与开放问题

### 11.1 技术风险

| 编号 | 风险 | 影响 | 缓解 |
|---|---|---|---|
| R1 | **检索缓存跨用户复用**（L1）未彻底修复 | 严重：跨用户资料外发 | 每用户一份索引（公共∪私有）+ §10.4 用例 1/2 |
| R2 | **错题本按 ID 越权**（L8）漏修 | 严重：可读改删他人错题 | §10.3 的 404 验收 + §10.4 用例 5 |
| R3 | 公共卡唯一约束语义错误（L11）导致重复入库 | 中：幂等失效 | 哨兵值 + 部分唯一索引 + §10.1 连续 ingest 幂等实测 |
| R4 | SQLite 唯一约束/索引变更需重建表 | 中 | 独立重建脚本 + 先备份 + 孤儿行校验 |
| R5 | `ingest --rebuild` 抹掉用户数据（L10） | 严重：数据丢失 | P2.7 改造 + §10.4 用例 10 |
| R6 | 流式端点 Session 生命周期处理不当（L7） | 中：跨线程 Session / 破坏现有流式 | 「端点内查库 → 生成器不碰 DB」+ 实测首字节时间 |
| R7 | Next.js 代理层缓冲 SSE | 中：流式退化 | 先修 L7 + §10.5 首字节测量 |
| R8 | 自研令牌实现细节漏洞（`alg` 混淆/时序） | 中：鉴权被绕过 | 白名单 + `compare_digest` + 专项单测 + 保留换库替换位 |
| R9 | 前端单点改造量大 | 中：易漏改导致 401 遍地 | 统一 `services/http.ts`，禁止页面直接 `fetch` |
| R10 | 内网 http 下 `secure: true` 会导致 Cookie 不生效 | 低：登录看似成功却未登录 | 按 `NODE_ENV` 切换，文档写明 |
| R11 | PBKDF2 600k × 无限尝试 = DoS | 中 | §6.7 内存限流 |
| R12 | 代理路径漏 `/api` 前缀 → 整批 404 | 低 | §8.5 映射表 + 验收项 |

### 11.2 遗留（本轮明确不做）

- **无令牌吊销**：JWT 无状态，登出只删 Cookie，**已泄露的 Bearer 在过期前仍可用**。
  个人项目可接受；若需补救，最小改动是加一个 `token_version` 列并在校验时比较（下一轮）。
- 无刷新令牌 / 无多设备会话管理
- 无密码找回、无邮箱验证
- 登录限流仅进程内存（多 worker 失效）
- 无管理员 UI；`is_platform_admin` 仅作数据位预留
- 私有资料仅有 API，无上传/编辑 UI

### 11.3 开放问题

| 编号 | 问题 | 建议 | 状态 |
|---|---|---|---|
| Q1 | 注册开放策略 | A（开放）+ `registration_open` 开关 | 建议采纳 |
| Q2 | `default` 历史数据归属账号名 | `huxiaodong`；★ **必须等于业务表 `user_id`，不要再映射一层 int** | 建议采纳 |
| Q3 | 是否加登录限流 | **本轮做**（§6.7）；600k PBKDF2 下不限流易打满进程 | 建议采纳 |
| Q4 | CHANGELOG 登记粒度 | **合并为 1 条 CHG + 分阶段小节**（初稿的 6 条过碎） | 建议采纳 |
| **Q5** | **用户主键策略（决策 A）** | **A1：`users.id` = username（`String(50)`）** | ⏳ **需拍板，否则 P2 不能写代码** |
| **Q6** | **公共卡唯一约束策略（决策 B）** | **B1：哨兵 `'__public__'` + 两条部分唯一索引** | ⏳ **需拍板，否则 P2 不能写代码** |

> **Q5 与 Q6 是 P2 的前置阻塞项**——两条都是数据模型层面的不可逆决定，
> 定了之后迁移脚本、`owner_user_id`、token `sub`、索引定义才能一次写对。

### 11.4 关于 CHANGELOG 的登记要求（承接 `AGENTS.md` 首要规则）

按 Q4 建议**合并为 1 条 CHG + 分阶段小节**，须覆盖以下变更类型：

| 变更类型 | 具体内容 |
|---|---|
| 新增文件 | 后端 9 个 + 前端 9 个（见 §6.1 / §8.2）+ 2 个脚本 + 2 个测试 |
| 数据模型变更 | 新增 `users` 表；`ai_learning_chunk` 加 2 列 + 改唯一约束为 2 条部分索引；`ai_learning_review` 加 1 列 |
| **API 契约变更（破坏性）** | 新增 `/api/auth/*`；所有业务接口需登录；删除 `user_id` 查询参数；**错题 CRUD 语义变更（他人资源 404）**；下线 `/api/ai-learning/ingest` |
| 第三方依赖变更 | **无新增**（含前端不引入 `jose`/`server-only`）——须写明这是刻意的设计选择 |
| 配置项变更 | 新增 `AUTH_SECRET_KEY`（**必填，缺失拒绝启动**）、`AUTH_TOKEN_TTL`、`registration_open`、限流阈值 |
| 架构决策（ADR） | ①平台课程共享 + 用户私有层；②BFF + httpOnly Cookie；③零依赖自研令牌（含前端 WebCrypto 验签）；④检索索引按用户分桶（非「公共桶+私有桶」）；⑤用户主键 = 用户名；⑥公共卡哨兵值 + 部分唯一索引 |
| 线上问题修复 | L1 跨用户检索泄漏、L2 `is_weak` 双语义、L3 无鉴权 ingest、L4 IDOR、L5 成绩静默丢失、**L7 流式 Session**、**L8 错题按 ID 越权**、**L9 错题写入 default**、**L10 ingest 抹用户数据**、**L11 NULL 唯一约束失效**、**L12 复习未播种**、**L13 密钥校验未生效** |

---

## 十二、交付物清单

```text
docs/plans/2026-09-11-user-auth-and-data-isolation-plan.md   ← 本文件

backend/
  app/models/user.py                                  [新增]
  app/models/__init__.py                              [改] ★ 注册 User，否则 users 表不建
  app/repositories/user_repository.py                 [新增]
  app/services/security.py                            [新增]
  app/services/auth_service.py                        [新增]
  app/services/login_throttle.py                       [新增]
  app/schemas/auth_schema.py                          [新增]
  app/core/deps.py                                    [新增]
  app/api/auth.py                                     [新增]
  app/models/ai_learning.py                           [改] +2 列 / 哨兵常量 / 约束
  app/repositories/ai_learning_repository.py          [改] 去默认值 / is_weak / upsert
  app/repositories/wrong_question_repository.py        [改] ★ get_by_id/update/delete 加属主条件
  app/services/retriever.py                           [改] ★ 每用户一份索引（公共∪私有）
  app/services/ai_learning_service.py                 [改] 去 USER_ID 常量 / 播种
  app/services/{plan,review,profile,material}_service.py  [改] 去默认值
  app/api/review.py                                   [改] ★ L8/L9 越权修复 + 鉴权
  app/api/{chat,plan,profile,ai_learning}.py          [改] 鉴权 + 透传
  app/api/chat.py                                     [改] ★ L7 端点内查库
  app/services/router_service.py                      [改] 透传 user_id
  app/agents/ai_learning_agent.py                     [改] 收 messages，删 SessionLocal 兜底
  app/core/config.py                                  [改] AUTH_SECRET_KEY 等
  app/main.py                                         [改] ★ startup 校验密钥 + 注册 auth 路由
  scripts/migrate_default_user.py                     [新增]
  scripts/rebuild_chunk_table.py                      [新增] ★ 部分唯一索引
  scripts/ingest_ai_learning.py                       [改] ★ L10 多用户语义
  tests/test_user_isolation.py                        [新增] ★ 核心验收（10 用例）
  tests/test_security.py                              [新增]
  tests/verify_ai_learning_api.py                     [改] ★ P1 内改写为带登录
  .env / .env.example                                 [改] AUTH_SECRET_KEY

frontend/
  app/lib/session.ts                                  [新增] WebCrypto 验签（不引 jose）
  app/lib/dal.ts                                      [新增]
  proxy.ts                                            [新增] ★ 含 matcher 排除规则
  app/login/page.tsx                                  [新增]
  app/register/page.tsx                               [新增]
  app/api/auth/{login,register,logout}/route.ts       [新增] ★ 唯一 Cookie 写入点
  app/api/proxy/[...path]/route.ts                    [新增] ★ /api 前缀 + 白名单 + SSE
  services/http.ts                                    [新增]
  services/{aiLearning,chat,review}Service.ts         [改] 同源
  app/layout.tsx                                      [改] 用户信息 + 退出
  （不再新增 app/actions/auth.ts —— 决策 C）

CHANGELOG.md                                          [改] 按 §11.4 合并登记为 1 条 CHG
AGENTS.md                                             [改] 新增脚本命令
```

---

## 十三、实施回填（落地后填写）

> 按既有惯例（参见 ai-learning 方案的第十四节），落地后把**方案与实测的偏差**写在这里。

| 项 | 方案预估 | 实测 | 偏差说明 |
|---|---|---|---|
| 受影响文件数 | 后端 22 / 前端 11 | | |
| PBKDF2 迭代数对登录耗时影响 | 600k 迭代，目标 < 300ms | | |
| 每用户索引的内存占用 | | | 若用户数增长明显需重新评估 |
| SSE 首字节 vs 总时长 | | | |
| 连续 ingest 两次的公共卡数量 | 不变（幂等） | | 验 L11 |
| 是否发现 L1–L13 之外的泄漏点 | 未预期 | | |

---

## 十四、v2 修订对照（评审意见逐条落实）

> 本节记录对初稿（v1）的修订来源，便于回溯「为什么是现在这样」。
> 「核实结论」列均以 `d:\fdd\exam-agent` 现码为准。

### 必须先改（会直接出错或漏真实越权面）

| # | 评审意见 | 核实结论 | v2 落实 |
|---|---|---|---|
| 1 | `UNIQUE(owner_user_id, day, anchor)` 在 SQLite 下因 NULL 互不相同而保不住公共卡 | ✅ **成立**。SQLite UNIQUE 视 NULL 互异，`(NULL,1,anchor)` 可重复 → 唯一约束失效、ingest 幂等被绕过 | 新增**决策 B**（§5.2），改用哨兵 `'__public__'` + 两条部分唯一索引；并加「连续 ingest 两次公共卡数量不变」的幂等实测（§10.1） |
| 2 | 用户主键类型自相矛盾（§5.1 int PK vs §6.3 `String(50)`） | ✅ **成立**，初稿确为自相矛盾 | 新增**决策 A**（§5.1），采用 **A1 用户名即身份**（`users.id = username`），全篇统一；补注册名字符集校验 |
| 3 | 错题本才是最大 IDOR 漏网：`/api/review/questions` 全套 | ✅ **成立且比描述更严重**。`list_questions` 未传 `user_id`；`get_by_id/update/delete` 仅按数字主键，无属主条件 | 新增 **L8**（§3）与 **L9**；§5.4 补 4 行；§7.2 修正为真实路径；§10.3 加 404 验收；§10.4 加用例 5 |
| 4 | `ingest --rebuild` 会清掉所有人的数据 | ✅ **成立**。`ingest_ai_learning.py:326-330` 无 where 删除三张表；且 `upsert_progress`/`seed_reviews` 面向单一 `--user_id` | 新增 **L10**；§9 P2.7 改造；§10.1 修正执行顺序；§10.4 加用例 10 |
| 5 | L7 初稿修法会打坏聊天流式；机理不准 | ⚠️ **结论成立，机理需修正**（见下） | **L7 整节重写**（§3），改为「端点内查库 → 生成器不碰 DB」，并明确**禁止**给流式端点注入 `Depends(get_db)` 后从 `context` 取 db |

> **关于第 5 条的机理核实（重要）**：评审提出的两点机制在本项目的依赖版本下**均不成立**，
> 但**结论（不要让 Session 跨越流式响应）依然正确**，故采纳结论、修正理由：
> - **「Session is closed」**：FastAPI **0.136.3** 的 `routing.py` 明确注释
>   *"The stack outlives the streaming response"* —— 依赖清理发生在**流结束之后**，
>   因此 `Depends(get_db)` 不会在 `return` 时关闭。真正的问题是**跨线程**：
>   生成器被 `iterate_in_threadpool` 包裹，其执行线程与端点/事件循环不一致，
>   而 SQLAlchemy `Session` **不保证跨线程安全**。
> - **「async 端点一定堵死事件循环」**：`starlette/responses.py`（**1.3.0**）对**同步**迭代器
>   一律 `self.body_iterator = iterate_in_threadpool(content)`，`next()` 在 threadpool 中执行，
>   故不会阻塞事件循环。初稿的该论断已作废。
>
> 附带确认：**`ai_learning.py:80-98` 现状本身是安全的**（端点内查库 + `finally: db.close()`
> 后才返回流），初稿的改法反而会把它改坏——这条已写入 §3 L7 的风险表。

### 重要

| # | 评审意见 | 核实结论 | v2 落实 |
|---|---|---|---|
| 6 | `AUTH_SECRET_KEY` 写进 `validate_config()` 不会在 FastAPI 启动生效 | ✅ **成立**。`validate_config()` 仅被根目录旧 Streamlit `app.py:6,58` 调用；`backend/app/main.py` 从不调用 | 新增 **L13**；§6.2 明确改在 `app/main.py` startup 显式校验并拒绝启动；§9 P0.5 |
| 7 | 阶段顺序保证不了「每阶段可运行」 | ✅ **成立** | 新增**决策 D**（§9）：密钥随 P0 同批进 `.env`；**P1 与 P4 同一发布窗口**；**测试改写并进 P1**。并核实测试影响面（5 个测试仅 1 个走 HTTP） |
| 8 | 「公共桶 + 用户桶」两套 BM25 不能直接比分 | ✅ **成立**。`idf` 相对各自语料，raw 分数不可比 | §3 L1 明确**作废**「公共桶+用户桶」，改为**每用户一份索引 = 公共 ∪ 私有**，签名为二元组 |
| 9 | 前端会话模型是两套模板揉在一起 | ✅ **成立**（初稿确同时写了「滑动续期」与固定 `maxAge`，又要 `encrypt/decrypt`） | §8.3 重写：Cookie **只存后端 JWT**、前端用**内置 WebCrypto 验签**、**不引 `jose`/`server-only`**、**本轮不做滑动续期**、**只有后端能签发** |
| 10 | `proxy.ts` 没有 matcher，登录页会重定向死循环 | ✅ **成立**，且 Next 16 文档明确不配 matcher 会拦所有请求 | 新增 **§8.4**，给出 matcher 排除规则；并明确 **`/api/proxy/*` 不在 proxy 里 302，回 401** |
| 11 | 登录入口重复（Server Action + Route Handler） | ✅ **成立** | 新增**决策 C**（§8.2）：**只保留 Route Handler** 一条签发路径，删除 `app/actions/auth.ts` |
| 12 | 审计清单有几处对错接口 | ✅ **部分成立**：`POST /api/profile` → 实为 **`PUT /api/profile/`**（`profile.py:31`）；`/api/review/list` 不存在 → 实为 **`/api/review/questions`**；ai-learning 实为 **10 个**端点（非 8）。<br>❌ **「§5.4 请求体含 `user_id`」这一条反了**——经核对 `PlanGenerateRequest`/`ProfileUpdate`/`ChatRequest`/`WrongQuestionCreate` **都不含** `user_id`（初稿是我写错了，评审正指出这点） | §7.2 全表按真实路径改写；§5.4 更正并补「已核对无需改动」小节；§7.2 补鉴权范围（`/chat`、`/review`、首页 redirect） |
| 13 | 新用户复习队列谁播种没说清 | ✅ **成立**（初稿 `_ensure_user_seeded` 只保证进度行） | 新增 **L12**；新增 **§6.6** 播种规则表；§9 P1.8 |
| 14 | 文首「依赖 0」会被前端实现打破 | ✅ **成立** | §8.3 明确不引 `jose`/`server-only`；文首依赖声明保持一致 |

### 次要

| # | 评审意见 | 核实结论 | v2 落实 |
|---|---|---|---|
| 15 | §10.6 的 `grep '"default"'` 判据与 ORM 列默认值冲突 | ✅ **成立**，初稿判据永不可能通过 | §10.6 改为**两条精确 grep**（调用路径），并给出「是否连列默认一起删」的取舍说明 |
| 16 | `chunk.is_weak` 有两套语义，全改读 `review.is_weak` 会让 Due 排序变化 | ✅ **成立**（parser 标课程复习块 + ingest 标用户薄弱点） | **L2 重写**：双语义拆分，检索 `is_weak` 取并集并标来源；§10.4 加用例 7 |
| 17 | 登出只删 Cookie，BFF 不应把 token 打进日志 | ✅ 成立 | §8.5 加「不 log Authorization/Cookie」；§10.6 加检查项；§11.2 补「无令牌吊销」及其补救方向 |
| 18 | 开放注册 + 无限尝试 + 600k PBKDF2 = 可爆破/DoS | ✅ **成立** | 新增 **§6.7 登录限流**；Q3 定为「本轮做」；§10.3 加 429 验收；R11 |
| 19 | BFF 转发规则没写，漏 `/api` 前缀会整批 404 | ✅ **成立** | 新增 **§8.5** 映射表 + 代码示例 + 白名单限制；§10.5 加验收项 |
| 20 | `AskPanel` 走非流式，流式验收以 `/chat/stream` 为准 | ✅ **成立**（`aiLearningService.ts:99` 用 `/ask`；无组件消费流式） | §3 L7 下调优先级；§8.6 收窄验收范围；§10.5 明确 |

### 开放问题

| 项 | 评审建议 | v2 落实 |
|---|---|---|
| Q1 注册策略 | A + 开关 | 采纳（§7.1） |
| Q2 历史账号名 | `huxiaodong`，且必须等于业务表 `user_id`，不再映射 int | 采纳（§5.5、§11.3） |
| Q3 登录限流 | 本轮做 | 采纳（§6.7） |
| Q4 CHANGELOG | 合并 1 条 CHG + 分阶段小节 | 采纳（§11.4） |
| **新增需拍板：用户主键策略** | —— | **新增 Q5**（决策 A，§5.1） |
| **新增需拍板：公共卡唯一约束策略** | —— | **新增 Q6**（决策 B，§5.2） |
