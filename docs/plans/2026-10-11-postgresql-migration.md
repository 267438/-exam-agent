# SQLite → PostgreSQL 迁移实施计划（本机 M1 已完成）

> **状态：本机 M1 已完成。** 用户于 2026-10-11 明确授权按本计划在本机开始数据迁移。当前目标为 Docker PostgreSQL 17.11；实际进度与验收见 [本机执行记录](2026-10-11-postgresql-local-execution.md)。托管云资源选购与 M2 仍待另行安排，本文不表示这些阶段已完成。
>
> **目标：** 将课程、用户、学习记录与用量数据完整迁移到国内托管 PostgreSQL，分阶段补齐正式多人使用所需的并发与任务可靠性。

**架构：** 沿用 Next.js BFF → FastAPI → service/repository，PostgreSQL 作为统一业务数据库。先完成数据库适配和单实例试运行，再引入持久化生成任务与独立 Worker，通过验收后扩大开放和增加应用实例。

**技术栈：** 托管 PostgreSQL、SQLAlchemy 2.x、psycopg 3、Alembic；沿用 FastAPI、Next.js、自研 BM25。

**编制日期 / 本机启动日期：** 2026-10-11。**任务进度：** 本机 M1 已完成，逐项验收记录在上述执行记录中。

---

## 1. 已确认条件与数据库选型

- 用户主要位于中国大陆，后端也部署在国内。
- 预算未定，按合理配置选型；本计划不包含购买动作。
- 首选与后端同云、同地域、同 VPC 的托管 PostgreSQL。
- 尚未选择服务器时，优先评估阿里云 ECS + RDS PostgreSQL；已有腾讯云服务器时，优先腾讯云 PostgreSQL。
- 最终厂商、地域、规格、报价、备份套餐和维护窗口，在执行准备阶段确定。

| 选项 | 判断 |
|---|---|
| 阿里云 RDS PostgreSQL / 腾讯云 PostgreSQL | 生产首选，便于国内私网部署、托管备份和高可用 |
| Supabase / Neon | 海外部署备选；需评估区域、网络、连接方式与恢复套餐；接数据库不要求替换已有鉴权和 API |
| 云服务器自建 PostgreSQL | 适合开发测试；正式环境需自行承担备份、恢复、升级和故障处理，当前不优先 |
| MySQL / MongoDB | 当前没有足以抵消迁移成本的新增需求，优先选择与现有关系模型契合的 PostgreSQL |

**规格起点：** PostgreSQL 17，使用厂商支持的最新稳定小版本；2 核、4GB 内存、20–50GB 存储。正式环境选主备高可用，优先评估跨可用区；购买页无该组合时选相近规格。以上是压测起点，不是容量承诺或报价。

费用按实例、磁盘、超额备份、网络和续费合计核算；服务器与模型调用另计。执行时重新核实版本支持周期、区域库存、价格和套餐，不按本文件编制时的信息直接下单。

## 2. 范围和业务约束

迁移覆盖全部业务表；本次检查 ORM 为 20 张表，执行时以最新模型和源库盘点为准。保留用户 ID、密码哈希、课程 ID、卡 ID、锚点、成绩、错题、复习调度、审核轨迹和用量流水。

- 身份只来自 `get_current_user`；service/repository 用户标识必填，按主键访问必须带属主条件，他人资源返回 404。
- 公共/私有可见性和 `__public__` 哨兵保持有效；不能给哨兵错误地添加指向真实用户的外键。
- 公开课满分、自建课 2/3 的过关规则、教学上限过滤保持原契约。
- GET 取课、取题、今日待办保持只读；不增加隐式付费入口。
- 待审公开课生成物继续独立存表，人工批准后物化；AI 审查不充当门控。
- Agent 不接触数据库会话，SSE 生成器不携带 ORM 对象。
- `docs/ai-learning/`、`docs/public-courses/` 和教学契约仍是只读部署资产，不能因迁库删除。
- 初期保留 Text 正文、JSON 结构数据和现有日期表示；JSONB、日期全面改型、向量检索、分库分表、认证替换不并入第一阶段。

生产最终以 PostgreSQL 为唯一业务数据库，开发和数据库集成测试也以 PostgreSQL 为主。SQLite 保留为迁移源和明确标注的历史兼容测试，不维护长期双写。

## 3. 计划编制时确认的源码问题

此表保留迁移前基线；本机 M1 修正结果见执行记录，不代表当前仍有这些缺陷。

| 事实 | 代码位置 | 改造方向 |
|---|---|---|
| 数据库地址可配置，连接层已区分 SQLite 线程参数 | `backend/app/core/config.py`、`backend/app/core/database.py` | 增加 PostgreSQL 驱动、连接池和生产配置校验 |
| 依赖未声明 PostgreSQL 驱动和迁移工具 | `backend/requirements.txt` | 添加 psycopg 3、Alembic，固定验证过的依赖版本 |
| 启动结构对齐直接查询 sqlite_master；重建包含 PRAGMA、AUTOINCREMENT | `backend/app/main.py`、`backend/app/services/public_course_schema.py` | 版本化迁移替代生产启动 DDL |
| 公共卡部分唯一索引由额外脚本创建，未完整声明在 ORM | `backend/app/models/ai_learning.py` | ORM 和 Alembic 显式维护索引 |
| 考公计划条件索引只声明 sqlite_where | `backend/app/models/exam_learning.py` | 增加 PostgreSQL 谓词，保证仅 active 计划唯一 |
| 补列脚本生成 DEFAULT 0/1 布尔默认值 | `backend/scripts/sync_schema.py` | 限制旧工具为 SQLite，PostgreSQL 走 Alembic |
| 公开课 rebuild 删除公共卡，复习表引用其 ID | `backend/scripts/ingest_ai_learning.py` | 保留 ID 更新，核对外键，不通过删除学习记录绕过约束 |
| 启动时清理全部 generating 行，假定单进程 | `backend/app/services/generation_orphan.py` | 第一阶段限制单实例，第二阶段改任务租约 |
| 月用量采用先读再累加 | `backend/app/services/usage_service.py` | 修复丢更新，流水和计数同事务提交 |
| BM25 缓存保存在进程内 | `backend/app/services/retriever.py`、`backend/app/services/custom_course_retriever.py` | 多实例阶段增加持久化版本失效机制 |

**已有验证边界：** 2026-10-11 使用 SQLAlchemy PostgreSQL 方言离线编译 20 张表和 43 个 ORM 索引，退出码 0；未连接真实 PostgreSQL。考公计划索引编译结果缺少 WHERE，说明只切地址会改变唯一性语义。该验证不代表迁移、业务或并发测试通过。

## 4. 实施里程碑

| 里程碑 | 交付 | 部署限制 |
|---|---|---|
| M1：数据库迁移 | 适配、Alembic、可核对导入工具、原子写入修正、真实 PostgreSQL 回归 | 单 API 实例/单 worker，小范围试运行；接受并明确记录进程内任务中断限制 |
| M2：正式多人版 | 持久化任务、独立 Worker、额度预占、跨进程缓存、共享限流、恢复演练 | 通过并发验收后再增加 API 实例和扩大开放 |

多人访问和多个服务进程不同：M1 可供小范围多人访问，但不能直接增加 worker 绕过 M2。两个里程碑可分别安排执行。

## 5. M1 任务清单

任务 2–7 已完成本机验收；任务 1 的云厂商、预算、私网 TLS 条目保留待办，本次以本机端口隔离替代云部署。正式规格仍须在真实负载与云环境确定。

### 任务 1：执行准备和只读盘点

**查看：** `AGENTS.md`、`CHANGELOG.md` 第二节和第四节、`backend/app/models/`、`backend/scripts/`、`backend/tests/`。

- [x] 重读最新约束，记录代码版本、工作区状态与迁移基线，不覆盖用户改动。
- [ ] 确定厂商、地域、规格、预算、测试库、生产库和维护窗口。
- [x] 应用账号与迁移账号分开：应用仅必要业务 DML/序列权限，迁移账号负责 DDL；凭据经环境变量或密钥服务提供，日志脱敏。
- [ ] 后端与数据库走私网，限制访问来源，按厂商配置启用 TLS 和证书校验；开发、测试、生产使用独立库与凭据。
- [x] 只读盘点表、列、索引、行数、外键、JSON、空值、字符串长度和日期，输出异常清单；不先对真实源库执行补列。

**验收：** 有结构差异与数据异常报告，源库不变；普通日志不含私有正文、密码哈希或连接密钥。

### 任务 2：连接管理与 Alembic

**修改：** `backend/requirements.txt`、`backend/app/core/config.py`、`backend/app/core/database.py`、`backend/app/main.py`、`backend/.env.example`、`start.bat`。

**新增：** `backend/alembic.ini`、`backend/alembic/env.py`、`backend/alembic/versions/`、`backend/tests/test_postgresql_schema.py`。

- [x] 使用 `postgresql+psycopg`；生产缺少 PostgreSQL 地址或误用 SQLite 时拒绝启动，避免静默回退本地库。
- [x] 初始配置：`DB_POOL_SIZE=5`、`DB_MAX_OVERFLOW=5`、`DB_POOL_TIMEOUT_SECONDS=10`、`DB_CONNECT_TIMEOUT_SECONDS=10`，启用 `pool_pre_ping`。总连接预算包含全部 API/Worker 进程和运维余量。
- [x] 建立全量模型基线，覆盖普通索引、部分唯一索引、外键、默认值；Alembic 只加载模型，不导入应用启动流程。
- [x] 生产启动仅校验 schema 版本与数据库可达性，不自动建表/补列/历史回填。部署先单独运行迁移，失败则阻止上线。
- [x] PostgreSQL 启动路径不调用旧 `sync_schema`；历史 SQLite 工具在任何写操作前检查方言。
- [x] M1 暂保留单实例生成清理契约；多 worker 支持归 M2，不因迁库自动开启。

连接构造核心形态（用于 PostgreSQL 分支，TLS 参数按厂商补充）：

```python
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout_seconds,
    connect_args={"connect_timeout": settings.db_connect_timeout_seconds},
)
```

**验证：** 在隔离 PostgreSQL 连续两次执行 `python -m alembic upgrade head` 均退出 0；新增 `python tests/test_postgresql_schema.py` 验证版本、索引谓词和真实插入约束。未核对存量库不能直接 stamp 为最新版本。

### 任务 3：约束、字段和课程发布

**修改：** `backend/app/models/ai_learning.py`、`backend/app/models/exam_learning.py`、`backend/app/services/public_course_schema.py`、`backend/scripts/ingest_ai_learning.py`、`backend/scripts/rebuild_chunk_table.py`、`backend/scripts/sync_schema.py`、`backend/app/services/custom_course_validate.py`。

- [x] ORM 与迁移显式维护公开卡 `(course_slug, day, anchor)`、私有卡 `(owner_user_id, course_slug, day, anchor)` 的条件唯一索引。
- [x] 考公计划添加 `postgresql_where=text("status = 'active'")`；同用户允许多个历史计划，禁止两个 active。
- [x] 核对外键和删除顺序；公开卡按稳定身份更新并保留 ID。被学习记录引用的旧卡不能直接删除；无法保留关联的发布变更应拒绝并报告。
- [x] 调整 `--rebuild`，避免删除引用中的公共卡后重建；不删除用户历史来让外键校验通过。
- [x] 扫描字符串长度、布尔、JSON 和日期；已知历史空值按逐字段规则转换，未知异常中止，不静默截断或丢行。
- [x] 模型生成的受限字符串在校验层明确报错，不依赖 SQLite 原本宽松的长度行为。
- [x] 数据库会话 UTC；现有无时区 UTC 时间保持语义；业务日/月统一 Asia/Shanghai。Date/TIMESTAMPTZ 全面改型另行规划。

**验收：** 连续两次发布无重复卡，卡 ID 与用户复习关联不变；删课满足外键且不影响其他用户；日期边界和历史 NULL 有定点回归。

### 任务 4：并发写入与短事务

**修改：** `backend/app/services/usage_service.py`、`backend/app/models/llm_usage_event.py`、`backend/app/core/usage_context.py`、`backend/app/services/llm_service.py`、两类课程 repository/service、`backend/app/services/pre_generation.py`。

**具体课程文件：** `backend/app/repositories/ai_learning_repository.py`、`backend/app/repositories/custom_course_repository.py`、`backend/app/services/ai_learning_service.py`、`backend/app/services/custom_course_service.py`。

**新增：** `backend/tests/test_postgresql_concurrency.py`。

- [x] 月切、用量累计与流水同事务，通过短事务行锁或原子 UPDATE 防止丢更新。每次模型调用有唯一记账标识，重试记账去重；历史无标识流水保持独立。
- [x] 新生成占位依靠唯一约束；失败重试和超时接管使用带预期状态/版本的条件 UPDATE，按影响行数确认生成权。
- [x] 完成写入携带执行版本，旧结果不能覆盖新稿；人工批准和物化在同一事务内验证状态并提交。
- [x] 交卷、复习、确认开课用真实 PostgreSQL 多连接验证并发幂等。
- [x] 生成过程使用“短事务读取纯数据 → 关闭会话 → LLM → 新短事务落库”，模型等待期间不持有数据库事务或行锁。
- [x] 数据库错误返回明确失败，正确回滚并归还连接；不回退 SQLite，不因数据库重试自动重发付费模型请求。

**验收：** 并发累计等于流水之和；同目标只有一个有效生成批次；长模型调用无长期事务/锁；M1 尚无硬额度预占，试运行说明必须标明该边界。

### 任务 5：迁移与核对工具

**新增：** `backend/scripts/migrate_sqlite_to_postgres.py`、`backend/scripts/verify_postgres_migration.py`、`backend/tests/test_postgresql_migration.py`。

- [x] 使用 SQLAlchemy Core/显式字段映射，禁止调用会触发播种、生成、标记已学或额度月切的业务服务。
- [x] 源必须为明确指定的一致 SQLite 快照，使用只读连接；目标必须为 PostgreSQL 且业务表为空。
- [x] 全量预检查后按依赖顺序导入并保留主键。当前规模优先单事务，失败回滚；实际规模需要分批时，先补齐批次恢复设计。
- [x] 逐字段列出历史缺列/NULL 转换规则，区分 SQL NULL、JSON null、空对象和空数组，并记录转换数量。
- [x] 导入后校准自增序列，包括空表，验证下一次普通插入不撞主键。
- [x] 报告包括源快照哈希、代码/schema 版本、每表行数、规范化字段摘要、转换数量、孤立引用和重复键检查。摘要按主键排序，JSON 按语义规范化。
- [x] 核对工具两端只读，出现未解释差异则退出非零；普通报告不输出私有正文或认证材料。
- [x] `--dry-run` 严格不写入，不执行 create_all、DDL、回填或任何 DML；目标结构不完整则报告并退出。

以下 CLI 已实现并通过隔离库验收；正式库已经导入，不得再次执行导入。环境变量分别提供源快照路径、目标地址、导入报告路径和核对报告路径，密码不放在命令参数中。

```powershell
python -m scripts.migrate_sqlite_to_postgres --source-env MIGRATION_SOURCE_SQLITE --target-env MIGRATION_TARGET_URL --report-env MIGRATION_REPORT_PATH --dry-run
python -m scripts.migrate_sqlite_to_postgres --source-env MIGRATION_SOURCE_SQLITE --target-env MIGRATION_TARGET_URL --report-env MIGRATION_REPORT_PATH --execute
python -m scripts.verify_postgres_migration --source-env MIGRATION_SOURCE_SQLITE --target-env MIGRATION_TARGET_URL --report-env MIGRATION_VERIFY_REPORT_PATH
```

**验收：** 临时源库导入临时 PostgreSQL、核对均退出 0；非空目标、非法 JSON、孤立外键、超长值、重复键明确失败；源不变，失败无部分业务导入，重复执行不追加重复数据。

### 任务 6：真实 PostgreSQL 回归

**新增：** `backend/tests/postgresql_fixture.py`、`backend/tests/run_postgresql_regressions.py`。

**修改：** `scripts/verify.ps1` 及下列数据库测试：

- `backend/tests/test_public_course_slug.py`
- `backend/tests/test_user_isolation.py`
- `backend/tests/test_generated_day_isolation.py`
- `backend/tests/test_generated_day_flow.py`
- `backend/tests/test_custom_course_isolation.py`
- `backend/tests/test_custom_course_recall.py`
- `backend/tests/test_usage_service.py`
- `backend/tests/test_today_service.py`
- `backend/tests/test_async_generation.py`
- `backend/tests/test_exam_learning.py`

- [x] 集成测试统一读取 `TEST_DATABASE_URL`，fixture 创建隔离测试库；生产地址不得作为默认值，清理只作用于本次创建的测试资源。
- [x] 改造强制 SQLite、复制真实数据库文件或依赖 SQLite 语法的测试入口；执行时补齐其它受影响的数据库回归。
- [x] 并发测试使用独立连接和启动屏障，覆盖约束冲突、回滚、月切、生成抢占、交卷与复习。
- [x] 保留 GET 只读、用户隔离、公共稿优先、未审不可学等定点断言。
- [x] HTTP/BFF 冒烟使用隔离服务和测试库，LLM 打桩；SQLite 测试通过不能替代 PostgreSQL 验收。

统一入口在完成脚本后执行：

```powershell
# 工作目录 backend，TEST_DATABASE_URL 指向专用测试 PostgreSQL。
python tests/run_postgresql_regressions.py
```

**验收：** runner 覆盖结构、迁移、并发和业务回归，退出 0；模拟模型延迟时无连接池耗尽，记录吞吐、P95、错误率、连接峰值和锁等待，确定正式规格。

### 任务 7：演练与正式切换

- [x] 在测试环境演练全流程，记录快照、导入、核对、冒烟耗时，再确定维护窗口。
- [x] 正式维护时停止旧 API、后台任务和发布 CLI；运行中的付费任务明确标为成功、失败或结果未知，避免迁移后自动重复计费。
- [x] 用 SQLite backup API 获取一致快照，或确认所有写进程关闭后复制；不能只复制正在写入的 db 主文件而遗漏 WAL。
- [x] 原库保留只读备份；空生产 PostgreSQL 建结构、导入并核对，未通过不开放访问。
- [x] 先做读取冒烟，再用专用账号验证写入并记录；通过后开放业务，观察错误率、连接池、任务和用量。
- [x] M1 保持单实例；M2 未完成前不启用多 worker 或多实例滚动发布。

**回退边界：** 目标尚无需要保留的新写入时，可以停止新服务并恢复旧应用/原 SQLite；已产生真实新写入后，禁止直接切回旧 SQLite。应停止写入、保全两端数据，优先修复或恢复 PostgreSQL；如必须退回 SQLite，另行设计并核对增量反向迁移。

**验收：** 全表核对、登录、历史课程/成绩/复习与专用账号写入通过；保存演练和切换记录，不删除原库。

## 6. M2 正式多人能力

M2 是独立里程碑，执行时结合 M1 实测细化表结构和接口，再开始实现。

### 任务 8：持久化生成任务

**拟新增：** `backend/app/models/generation_job.py`、`backend/app/repositories/generation_job_repository.py`、`backend/app/services/generation_job_service.py`、`backend/scripts/run_generation_worker.py`、`backend/tests/test_generation_jobs.py`。

**修改：** `backend/app/services/pre_generation.py`、`backend/app/services/generation_orphan.py`、`backend/app/api/custom_courses.py`、`backend/app/api/ai_learning.py`、`backend/app/main.py`、模型注册及 Alembic 版本。

- [ ] 任务记录包含用户、目标资源、类型、输入版本、幂等键、状态、领取者、执行批次、心跳、租约、时间和错误；引用资源及不可变输入版本，不携带会话。
- [ ] 课程占位与入队同事务，同资源/操作最多一个 queued/running；内部状态映射到现有 generating 展示，GET 仍只读。
- [ ] Worker 用 `FOR UPDATE SKIP LOCKED` 在短事务中领取并提交，调用模型不持锁；结果按执行批次条件写入。
- [ ] 移除启动即清理全部生成中任务，改心跳和租约识别失联。租约覆盖最坏调用耗时，同步复核现有 300 秒生成约束、审查四时钟及前端超时。
- [ ] 上游是否完成/计费未知时标为异常待明确重试，不自动重发已开始的付费请求，不承诺外部调用 exactly-once。
- [ ] 初始并发目标每用户 1 个、全局 3 个生成任务，数据库统一协调，按压测和厂商限额调整。

**验收：** API 重启不丢排队任务；Worker 中断、旧结果迟到、重复请求、资源删除、输入过期均有确定结果；用户只能查看本人任务，测试不真实计费。

### 任务 9：额度预占与共享限流

**拟新增：** `backend/app/models/llm_usage_reservation.py`、`backend/app/repositories/usage_repository.py`、`backend/tests/test_usage_reservation.py`。

**修改：** `backend/app/services/usage_service.py`、`backend/app/core/usage_context.py`、`backend/app/services/llm_service.py`、`backend/app/services/generation_review_service.py` 及 Alembic 版本。

- [ ] 请求唯一标识贯穿预占、结算、释放和结果未知记录，实际流水可幂等核对。
- [ ] 短事务原子校验已用量和有效预占后分配预算；按输入估计、输出上限和允许调用次数计算，不能用 UI 的每讲约 1.5 万 token 作为硬上界。
- [ ] 覆盖生成、修订、审查、判分、流式问答等所有付费入口；管理员不限量仍记账。明确跨月归属，不遗失未完成预占。
- [ ] 成功按真实 usage 结算；确定未调用则释放；缺 usage/结果未知保留待核对，不默认为零消费。
- [ ] 登录和付费入口限流使用共享状态；客户端地址只信任受控代理提供的信息。

**验收：** 多入口并发不重复占额度；重试不重复扣账；月切、流式中断、审查降级和缺 usage 有明确处理。

### 任务 10：缓存与多实例一致性

**修改：** `backend/app/services/retriever.py`、`backend/app/services/custom_course_retriever.py`、两类课程 repository、课程发布 CLI。

**新增：** `backend/tests/test_retriever_multi_instance.py` 及所需 Alembic 版本。

- [ ] 持久化内容版本覆盖新增/更新/删除，内容与版本同事务更新，不只依赖行数、最大 ID 或创建时间。
- [ ] 各实例读版本决定重建桶，继续按用户/课程隔离，公共与本人私有在同一语料计算 BM25。
- [ ] 读缓存不写学习状态；实例 A/CLI 更新后，实例 B 下一次检索能识别新版本。
- [ ] 双实例隔离、共享限流、任务领取和连接预算验证通过后再扩大实例数。

**验收：** 不跨用户泄漏、不返回更新前旧稿，滚动重启不误杀任务。

### 任务 11：备份、恢复与观察

**拟新增：** `docs/operations/postgresql-runbook.md`。

- [ ] 开启每日备份和日志备份/时间点恢复，初期评估保留 7–14 天；独立逻辑备份验证可恢复，费用按实际套餐核算。
- [ ] 恢复目标暂定 RPO ≤ 5 分钟、RTO ≤ 1 小时，由厂商能力和实测证明；高可用不能替代备份。
- [ ] 在隔离实例恢复备份，核对账号、课程、进度与摘要，记录恢复耗时和可恢复范围。
- [ ] 监控连接/池等待、慢查询、锁等待、磁盘、API 错误、任务积压/时长、未知用量和累计/流水差异，并配置负责人可接收的告警。
- [ ] 对读课、交卷、复习和生成轮询混合压测；模型打桩，数据库使用真实 PostgreSQL，据此确定容量和扩容阈值。

**验收：** 恢复演练完成、连接有余量、错误和积压可观测、多实例回归通过，才能宣布正式多人版就绪。

## 7. 执行记录与完成标准

- 本机 M1 已按用户授权执行并切换，当前事实已更新至 CHANGELOG；云部署和 M2 仍是待执行计划。
- M1/M2 实施时分别按当时编号记录 CHG，覆盖实际数据模型、依赖、配置与任务架构变化；第二节写当前事实，第四节补实际采纳的 ADR。
- 每个里程碑记录可复现命令、退出码和一行结论，并注明 PostgreSQL 版本、测试隔离方式及模型桩。
- 本次本机切换已获授权并完成；创建提交、购买云资源、云端生产切换和扩大开放须由用户另行启动，本次不自动触发。

完成标准：数据核对无未解释差异，用户隔离和关键业务回归通过，并发任务/额度行为确定，备份恢复可复现，运维手册包含部署、升级、恢复和故障处理步骤。

## 8. 参考资料（执行前复核）

- [PostgreSQL 版本支持](https://www.postgresql.org/support/versioning/)
- [阿里云 RDS PostgreSQL 高可用](https://help.aliyun.com/zh/rds/apsaradb-rds-for-postgresql/rds-high-availability-edition)
- [阿里云连接与网络](https://help.aliyun.com/zh/rds/apsaradb-rds-for-postgresql/how-do-i-connect-to-an-apsaradb-rds-instance)
- [阿里云备份](https://help.aliyun.com/zh/rds/apsaradb-rds-for-postgresql/back-up-an-apsaradb-rds-for-postgresql-instance)
- [腾讯云购买与版本](https://cloud.tencent.com/document/product/409/7550)
- [腾讯云恢复](https://cloud.tencent.com/document/product/409/11642)
- [SQLAlchemy PostgreSQL 方言](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html)
- [SQLAlchemy 连接池](https://docs.sqlalchemy.org/en/20/core/pooling.html)
- [Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
- [Supabase 价格](https://supabase.com/pricing)
- [Neon 计算与休眠](https://neon.com/docs/manage/endpoints/)
