# 本地 PostgreSQL 运维

2026-10-11 本机 M1 迁移完成：Docker 官方 PostgreSQL **17.11**，20 张业务表、187 行、4 个账号导入并逐字段核对，18 个自增序列通过验证。应用使用受限账号，原 SQLite 保留。云部署及 M2 尚未实施。

| 项目 | 本机配置 |
|---|---|
| 数据库 | `exam_agent`，`127.0.0.1:5432`，UTF8 / UTC |
| 容器 / 数据卷 | `exam-agent-postgres` / `exam-agent-postgres17-data` |
| 应用账号 | `exam_agent_app`：业务表 DML、序列使用、版本表只读；无建库、建角色和 schema CREATE 权限 |
| 迁移管理员 | `exam_agent_migrator`，仅用于 Alembic 和数据库运维 |
| Schema HEAD | `20261012_0001`（含 `theater_run` / `theater_event`；已有库执行 `python -m alembic upgrade head`） |
| 应用 | 前端 `http://127.0.0.1:3000`，后端 `127.0.0.1:8000`，单 API / 单 worker |

## 配置与启动

`backend/.env` 已设置应用账号的 `DATABASE_URL` 和 `APP_ENV=production`；原认证密钥及模型配置保留。前端认证密钥与后端一致，本机 HTTP 使用 `SESSION_COOKIE_SECURE=false`。本地密钥文件均被 Git 忽略，禁止输出或提交完整连接串。

管理员及回归 bootstrap 配置位于根目录 `.env.postgresql-migration.local`；Docker 初始化配置位于 `.env.postgresql.local`。修改文件中的密码不会自动修改已初始化数据库的密码。

先运行 Docker Desktop，在仓库根目录执行：

```powershell
docker compose -f compose.postgresql.yml up -d --wait
docker compose -f compose.postgresql.yml ps
```

开发时可双击 `start.bat`，它先检查 PostgreSQL schema HEAD，再启动开发服务。正式单进程试运行在两个终端分别执行：

```powershell
# 仓库根目录
Set-Location backend
& '../.venv/Scripts/python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

```powershell
# 仓库根目录；已构建前端
Set-Location frontend
& 'D:/Workspace/nvm/nodejs/node.exe' ./node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000
```

此前已启动上述正式模式服务；2026-10-11 按用户要求关闭前后端，PostgreSQL 容器保留运行。重启前正常停止已有服务，避免端口冲突。Docker `stop` 或重建容器保留命名卷；禁止 `down -v` 或删除数据卷。手动停止容器后须手动启动。

## Schema 与质量门

PostgreSQL 结构变更使用 Alembic，由管理员执行 `upgrade head`；应用启动只校验版本，不自动 DDL、不 `stamp`。后端命令须从 `backend/` 执行，避免读取仓库根目录遗留配置。管理员 URL 从忽略文件加载到进程环境的 `DATABASE_URL`，不可使用应用角色执行 DDL。

```powershell
# 仓库根目录
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

本机质量门退出 0：编译、TypeScript、ESLint、7 个前端脚本、生产构建及 38 个后端脚本通过。数据库回归使用唯一临时 PostgreSQL 库和临时 DML 角色，测试数据为合成数据；bootstrap 只读取显式 `TEST_DATABASE_URL` 或上述忽略文件，不回落到应用库。额外 8 项夹具故障检查通过，清理失败必须非零退出。

`sync_schema`、`rebuild_chunk_table`、`migrate_default_user`、`import_user` 是旧 SQLite 工具，拒绝 PostgreSQL，不可用于当前应用库。历史 `verify_*.py` 不属于本次 PostgreSQL 质量门，不应直接对真实账号运行。

管理员升级命令（先停止 API、生成任务，备份后执行）：

```powershell
# 仓库根目录
Set-Location backend
@'
import os, subprocess, sys
from dotenv import dotenv_values
os.environ['DATABASE_URL'] = dotenv_values('../.env.postgresql-migration.local')['MIGRATION_TARGET_URL']
raise SystemExit(subprocess.call([sys.executable, '-m', 'alembic', 'upgrade', 'head']))
'@ | & '../.venv/Scripts/python.exe' -
```

升级失败不启动 API，保留日志并定位失败 revision，禁止 stamp。成功后在 backend 执行 `../.venv/Scripts/python.exe -m scripts.check_database`，再按上文单 worker 命令启动。

## 快照、备份与核对

凭据、快照、聚合报告和日志放在 Git 忽略目录：`backend/_backup/postgresql-cutover-20261011-183958/`。

- `cutover-snapshot.db`：只读一致快照，20 表 / 187 行 / 4 账号。
- `actual-import.json`、`actual-verify.json`：正式导入与全字段摘要核对。
- `post-smoke-verify.json`：临时登录和画像写入账号清理后，全库仍与快照一致；序列允许正常前进。
- `application-cutover.json`：登录 Cookie、401、属主 404、普通插入、服务就绪验证。
- `exam-agent-150dee8c729e40ca85a0e0f5148385c4.dump`：242734 字节逻辑备份，已在唯一临时库恢复并全字段核对，临时库随后清理。
- `backend-env-before-cutover.env.local`：切换前配置，仅本地保存。

原 `backend/exam_agent.db` SHA256 保持 `a3c5b497e348b7dc3008a7432eebfe222487635b4b6fec078d3193f04ccd4c9a`；一致快照 SHA256 为 `2faaef08abd3cf14a86b5d9d68e78fa324139b3ad6e777f9e2e3d0d121117e43`。

正式导入 1.172 秒、核对 0.766 秒、逻辑备份 0.266 秒、恢复 0.453 秒、恢复核对 0.812 秒，各退出 0；这是本机小库结果。新增业务数据后须重新备份，现有迁移备份只包含切换前数据。

导入 CLI 为 `scripts.migrate_sqlite_to_postgres`，参数为 `--source-env`、`--target-env`、`--report-env` 和 `--dry-run` 或 `--execute`；核对 CLI 为 `scripts.verify_postgres_migration`，另可传 `--baseline-report-env`。参数值是环境变量名称，不能传明文 URL。CLI 不自动加载应用配置：先在进程内加载 `.env.postgresql-migration.local` 和 `.env.migration-snapshot.local`，再从 backend 运行模块。对应变量为 `MIGRATION_SOURCE_SQLITE`、`MIGRATION_TARGET_URL`、`MIGRATION_VERIFY_REPORT_PATH`，基线变量为 `MIGRATION_REPORT_PATH`。导入报告必须另设新路径，不能覆盖核对基线。

导入只接受空的 HEAD 目标库，当前正式库不可重复导入，也不得清空它来重跑。已产生正常业务新写入后，与旧快照差异是预期结果，应对当前数据建立新基线。

只读核对命令（仓库根目录执行；新写入后旧快照比较会出现预期差异）：

```powershell
Set-Location backend
@'
import os, subprocess, sys
from dotenv import dotenv_values
for name in ('../.env.postgresql-migration.local', '../.env.migration-snapshot.local'):
    os.environ.update({k: v for k, v in dotenv_values(name).items() if v is not None})
raise SystemExit(subprocess.call([sys.executable, '-m', 'scripts.verify_postgres_migration',
    '--source-env', 'MIGRATION_SOURCE_SQLITE', '--target-env', 'MIGRATION_TARGET_URL',
    '--report-env', 'MIGRATION_VERIFY_REPORT_PATH', '--baseline-report-env', 'MIGRATION_REPORT_PATH']))
'@ | & '../.venv/Scripts/python.exe' -
```

日常备份、独立库恢复、全字段核对、应用权限恢复及清理的完整命令见 [备份恢复操作](postgresql-backup-restore.md)。

## 回退边界与后续

切换前保留了原 SQLite、配置和 PostgreSQL 备份。开始真实使用 PostgreSQL 后，直接恢复旧 SQLite 配置会丢失切换后的写入；回退前须停写、备份当前 PostgreSQL 并制定数据回迁方案。恢复演练使用独立临时库，避免覆盖业务库；`pg_restore --no-owner --no-privileges` 后须补齐应用角色权限。

M1 使用进程内后台任务及单 worker，生成结果有版本和执行标识保护，用量在短事务内幂等记账。硬额度预留、持久化任务、独立 Worker、多实例、云端高可用及容量承诺属于后续阶段。

完整验收见 [本机执行记录](plans/2026-10-11-postgresql-local-execution.md)；设计范围见 [迁移计划](plans/2026-10-11-postgresql-migration.md)。

另一台机器迁移请使用 [跨机器本地迁移操作](postgresql-migration-other-machine.md)。
