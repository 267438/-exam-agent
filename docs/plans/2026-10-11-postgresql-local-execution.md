# 本机 PostgreSQL M1 执行记录

用户于 2026-10-11 授权按迁移计划在本机开始迁移。范围为 M1，目标为现有 Docker PostgreSQL 17.11；不购买云资源、不执行 M2、不提交 Git。

基线：`5077067c296a457898a65ff5c7c10979dbbeafbc`，分支 `codex/local-postgresql-migration`。
已有未提交的数据库安装配置、迁移计划和 `.cursor/` 保留。
当前工具无 TodoWrite，按此检查清单持续记录任务状态。

- [x] 1. 只读盘点源库、确认账号/测试库隔离与备份位置。
- [x] 2. psycopg / 连接池 / Alembic / 启动校验。
- [x] 3. 部分唯一约束、字段、课程发布和旧 SQLite 工具边界。
- [x] 4. 并发用量/生成写入与短事务。
- [x] 5. 只读预检、单事务导入、摘要核对与序列校准。
- [x] 6. 真实 PostgreSQL 结构/迁移/并发/业务回归及独立审查。
- [x] 7. 一致快照、正式导入、核对、备份、切换及本机冒烟。

本机切换已完成；云资源和 M2 不在本次范围。Task7 规格与最终质量独立审查均 PASS。

## 源库盘点

20 张业务表、187 行、4 个账号。`PRAGMA integrity_check` 为 `ok`，外键违规 0，三类生成中的任务均为 0。
列与现有 ORM 齐全；未发现超长字符串、非法 JSON、非法布尔值或无效时间戳。
旧补列留下 4 个 SQL NULL：大纲审查 1、讲义审查 1、讲义备用题 2；后续仅按这三个明确字段分别转换为空对象/空数组，报告数量。
一致快照 SHA256：`2faaef08abd3cf14a86b5d9d68e78fa324139b3ad6e777f9e2e3d0d121117e43`。
快照、盘点明细及原后端配置保存在 Git 忽略的本地路径；不公开正文或认证材料。
实际目标为 `exam_agent`，演练库为 `exam_agent_rehearsal`；回归将创建唯一临时库。
应用账号 `exam_agent_app` 仅 DML/序列权限，迁移使用本地初始化管理员。

## 阶段验收

Task2/3 已经规格与代码质量两阶段独立审查，无未解决问题。
在 `backend` 执行 `../.venv/Scripts/python.exe tests/test_postgresql_schema.py`，退出 0：真实 PostgreSQL 7 项结构、权限、发布与删除验证通过。
执行 `../.venv/Scripts/python.exe tests/test_generated_string_fields.py`，退出 0：5 项模型字段边界与 502/422 映射验证通过。
`start.bat` 仍为 GBK、无 BOM、全 CRLF；未对源库执行补列。
前端分项质量门退出 0：TypeScript、ESLint、5 个脚本和 Next.js production build 通过。
本机 Node 22.17 执行直接导入 TypeScript 的脚本需要 `node --experimental-strip-types`；统一质量门将在回归阶段兼容该运行时。

Task4 已经规格与代码质量两阶段独立审查，无未解决的 P1/P2。
在 `backend` 执行 `../.venv/Scripts/python.exe tests/test_postgresql_concurrency.py`，退出 0：33 项真实 PostgreSQL 并发、版本、记账和 HTTP 后台事务验证通过。
执行 `../.venv/Scripts/python.exe tests/test_postgresql_request_transactions.py`，退出 0：8 项模型等待连接释放与安全失败验证通过。
相关 13 个历史回归脚本退出 0；小测测试在临时副本显式构造 Day5 和 Day1 复习，不依赖真实学习进度。
新 schema HEAD 为 `20261011_0002`；历史缺列仅补三生成表的版本 0 / SQL NULL 执行标识，以及用量流水的 SQL NULL 调用标识。
规格审查发现的服务入口抢占问题已修复：固定最初读取的预期状态/版本；失败重试、超时接管和同步修订屏障回归均只有一个赢家，版本只增加一次。独立复现与 44 项 PostgreSQL 检查退出 0。
质量审查发现的确认/重新生成状态覆盖、复习/交卷间隔丢更新均已修复；4 项真实 PostgreSQL 混合交错回归独立退出 0。

Task5 实现验收：`../.venv/Scripts/python.exe tests/test_postgresql_migration.py` 退出 0，22 项真实 PostgreSQL 测试覆盖四种 JSON/NULL 语义、严格预检、插入/序列中途失败回滚、18 个整数主键的普通插入及只读序列检查、安全 CLI 与报告保护。
`../.venv/Scripts/python.exe tests/test_postgresql_migrated_http.py` 退出 0，3 项合成旧账号导入后的 HTTP 登录、密码哈希保留、DML 应用角色启动、GET 今日待办只读、属主 404、普通序列写入与隔离通过。
真实快照在唯一临时 HEAD 库上只读 `preflight` 退出 0：20 表 187 行，13 个新增字段默认值单元格与 4 个历史 SQL NULL 按盘点规则转换，孤立引用、重复键、生成中的任务均为 0。
独立规格与质量两阶段审查通过，无未解决的 P1/P2；默认值漂移已纳入结构预检。质量审查发现的默认表达式求值与 JSON 小数精度损失已修复：默认值只静态比较，未知表达式拒绝；无法准确写回的 JSON 小数拒绝，不静默舍入。独立复验 22 项迁移与 3 项 HTTP 测试均退出 0。尚未对演练库或正式库导入。

Task6 实现验收：根目录 `powershell -ExecutionPolicy Bypass -File scripts/verify.ps1` 退出 0（247.1 秒）：Python 编译、TypeScript、ESLint、7 个前端脚本、生产构建与 38 个后端测试脚本通过。所有业务数据库回归默认用唯一 PostgreSQL 临时库、Alembic HEAD 和临时 DML 角色；历史 SQLite CLI 仅在显式合成兼容夹具验证，不读取真实源库。
真实 Next.js → FastAPI → PostgreSQL 使用迁移后的合成账号与本地假模型：Cookie 登录、401/404、GET 今日只读、普通序列写入、SSE 首段实时到达及重复用量尾部只记一次均通过。12 并发、模型收到全部请求后再等待 1 秒放行：接受 42.7 请求/秒，响应 P95 281ms，完成 P95 1750ms，错误率 0，应用连接峰值 10/容量 10，短事务锁等待峰值 7；模型等待阶段 idle transaction 与锁等待均为 0。上述仅为本机合成负载验证，不能据此承诺生产容量。
独立规格审查 PASS：再次运行 38 脚本退出 0（202.6 秒），模型等待事务与锁等待为 0，测试后临时库及临时账号均为 0。
独立质量审查发现的清理失败仍退出 0 问题已修复：释放引擎失败仍继续关闭其余资源，清理异常统一脱敏并强制非零退出；调用方捕获初始化错误也不能隐藏清理失败。8 项无数据库 bootstrap/子进程故障测试、代表 PostgreSQL 状态机/今日待办/教学质量回归均退出 0；规格与质量作者分别独立复审 8 项均退出 0。Task6 双阶段审查 PASS，无未解决 P1/P2；Task7 开始演练与导入。

## Task7 正式切换

2026-10-11 新一致快照与初始快照摘要相同，原 SQLite 哈希保持不变。演练和正式库均升级到 HEAD 两次；正式导入 1.172 秒 / 核对 0.766 秒，20 表 / 187 行 / 4 账号、18 序列、孤立引用 0、重复键 0、生成中任务 0，命令均退出 0。

演练 BFF 校验 4 个账号的只读聚合、本人课程及跨用户 404，全库未变。受限应用角色无管理员及 CREATE 权限，业务 DML / 序列及版本表只读权限通过检查。

逻辑备份 242734 字节；备份 0.266 秒 / 临时库恢复 0.453 秒 / 恢复核对 0.812 秒，各退出 0。恢复临时库和角色已清理，备份及源快照保留。

Root 应用切换操作退出 0，专用探针冒烟耗时 10.609 秒：Cookie 登录、401、跨用户 404、画像普通插入 id=1、登出通过；仅删除探针用户及画像后再次全字段核对通过。backend/.env 改为 DML 角色 PostgreSQL 和 production，原认证及模型设置保留。前端 3000、后端 8000 持续监听本机，正式服务无 reload、workers=1。

首次操作从根目录导入 Settings 误读旧根 .env 中的 app_page_icon，报脱敏 ValidationError；调查确认 backend 工作目录导入正常。操作脚本改为从 backend 导入，保留第一次切换前配置备份，校验其他配置未改后继续成功。该修复仅限忽略的操作脚本，未放宽应用配置验证。

证据在忽略目录 `backend/_backup/postgresql-cutover-20261011-183958/`：actual-import / actual-verify / restore-verify / post-smoke-verify / application-cutover JSON 及逻辑备份。数据库报告的未切换字段记录数据库阶段结束时事实，后续切换结果以 application-cutover.json 为准。

M1 完成后真实新增写入以 PostgreSQL 为准；迁移快照与备份不能代替后续日常备份。硬额度预留、持久化任务、独立 Worker、云部署和多实例仍属 M2 / 后续验收。

Task7 独立规格审查 PASS：再次只读全字段核对、18序列、HEAD/UTC/受限角色、源/快照SHA与服务就绪均通过，无P1/P2。审查指出的计划第7节旧状态措辞已修正。Root通过 Win32_Process 确认单 worker、无 reload、Next生产启动；正式监听 backend PID 为Python虚拟环境启动器的子进程，不是第二个worker。最终质量审查 PASS，无未解决 P1/P2。

最终质量审查指出运维步骤不可直接复现的 P2 已修复：补充管理员升级命令及 docs/postgresql-backup-restore.md 的日常备份、UUID 独立库恢复、全字段只读核对、应用权限恢复和安全清理流程。PowerShell AST 与嵌入 Python 语法校验退出 0；文档补充未再次执行真实库变更，独立质量复审 PASS。最终 git diff --check（core.whitespace=cr-at-eol）退出 0；凭据/配置/备份报告全部在忽略路径。

2026-10-11 用户要求停止前后端并保留数据库容器。已核对并停止本任务的 Python/Node 服务，8000/3000 无监听，PostgreSQL 容器 running / healthy。此后仅编写另一台机器迁移文档，不继续执行数据库迁移或切换操作。
