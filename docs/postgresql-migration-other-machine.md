# 另一台 Windows 机器的本地 PostgreSQL 迁移操作

适用于本项目的本机 M1：Next.js + FastAPI + SQLAlchemy + PostgreSQL 17 + Alembic。编写日期：2026-10-11。本文包含操作顺序、SQL 权限和可复制命令；不用手工改写 SQLite SQL dump，也不使用 `sync_schema` 维护 PostgreSQL。

## 先选择数据来源

| 你要搬什么 | 使用流程 |
|---|---|
| 另一台机器自己的 `backend/exam_agent.db`，或某份指定 SQLite 快照 | 按本文 A 流程，SQLite → PostgreSQL |
| 这台机器迁移后继续使用的最新数据 | 按本文 B 流程，PostgreSQL dump → 另一台 PostgreSQL |

**不能用这台机器保留的旧 SQLite 搬运迁移后的新增数据。** 不合并两台机器的账号库，不覆盖已有 PostgreSQL。目标不是空库时停止，另行设计合并；导入器会拒绝非空目标。

本次实际完成结果为 20 张业务表、187 行、4 个账号、18 个自增序列，HEAD `20261011_0002`。这是本机基线，另一台机器的行数和账号数应以自己的源库盘点为准。

## 0. 搬源码和准备环境

1. 把包含本次迁移改动的**完整项目源码**搬到另一台机器。当前改动尚未提交，单纯从旧远端 `git clone` 可能没有迁移代码。至少核对存在 `backend/alembic/`、`backend/scripts/migrate_sqlite_to_postgres.py`、`backend/scripts/verify_postgres_migration.py`、`backend/tests/postgresql_fixture.py`、`compose.postgresql.yml` 和本文件。
2. 保留 `docs/ai-learning/`、`docs/public-courses/` 等运行时教学资产。不要复制 `.venv`、`node_modules`、`.next`；在目标机重新安装。数据库/备份/认证与模型配置通过受控文件复制单独搬运，不放入 Git。
3. 准备 Docker Desktop（Linux containers）、Python 3.12、Node.js 22；本次实测 Python 3.12.14 / Node 22.17.0。启动 Docker Desktop。检查本机 5432、8000、3000 无冲突。
4. 所有下文标为“根目录”的命令在目标项目根目录执行，路径不依赖 `D:\fdd\Git\1`。后端模块命令始终在 `backend/` 执行，避免误读根目录遗留 `.env`。

```powershell
# 目标项目根目录
py -3.12 -m venv .venv
& '.venv/Scripts/python.exe' -m pip install -r backend/requirements.txt
& '.venv/Scripts/python.exe' -m pip check
docker version
$Node = (Get-Command node.exe -ErrorAction Stop).Source
& $Node --version
```

每条命令退出码必须为 0。若 `py` 不存在，用目标机 Python 3.12 的绝对路径创建虚拟环境。

## A1. 停止 SQLite 写入并制作一致快照

在持有 SQLite 的机器上停止接受新生成请求，等待正在执行的任务结束，正常关闭 API、后台生成和发布 CLI。结果未知的付费任务先记录和处置，不自动重复调用模型。不要只复制运行中的 `.db` 主文件而遗漏 WAL。

若源库就在目标机器，下面在其项目根目录执行；若源库在别的机器，在源机制作快照后，只复制 `source-snapshot.db` 到目标项目的同名目录。`backend/.env` 暂时保持原数据库配置，尚不切换应用。

```powershell
@'
import hashlib, sqlite3, stat
from pathlib import Path
source = Path('backend/exam_agent.db').resolve()
folder = Path('backend/_backup/postgresql-transfer').resolve()
folder.mkdir(parents=True, exist_ok=True)
snapshot = folder / 'source-snapshot.db'
assert source.is_file() and not snapshot.exists(), 'SOURCE_MISSING_OR_SNAPSHOT_EXISTS'
before = hashlib.sha256(source.read_bytes()).hexdigest()
with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as reader:
    with sqlite3.connect(snapshot) as writer:
        reader.backup(writer)
with sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True) as check:
    assert check.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not check.execute('PRAGMA foreign_key_check').fetchall()
assert hashlib.sha256(source.read_bytes()).hexdigest() == before, 'SOURCE_CHANGED'
snapshot.chmod(stat.S_IREAD)
print('source_sha256:', before)
print('snapshot_sha256:', hashlib.sha256(snapshot.read_bytes()).hexdigest())
'@ | & '.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Migration step failed; stop here' }
```

记录两个 SHA256，复制后再次用 `Get-FileHash` 检查快照 SHA。原库与原后端配置保留，快照不覆盖重做；有新一轮迁移需求时使用新目录。

## A2. 初始化全新的本地 PostgreSQL

下面只适用于**新目标机**。若已经存在同名容器/卷、密钥文件或业务数据，先确认用途，不执行删除或 `down -v`。修改密码文件不会自动改变已有卷中的密码。

根目录执行以下代码，随机密码只写入 Git 忽略文件，不输出：

```powershell
@'
import secrets
from pathlib import Path
from sqlalchemy.engine import URL
admin_file = Path('.env.postgresql.local')
settings_file = Path('.env.postgresql-migration.local')
assert not admin_file.exists() and not settings_file.exists(), 'CONFIG_ALREADY_EXISTS'
admin_password, app_password = secrets.token_urlsafe(36), secrets.token_urlsafe(36)
def url(user, password, database):
    return URL.create('postgresql+psycopg', username=user, password=password,
        host='127.0.0.1', port=5432, database=database).render_as_string(hide_password=False)
admin_file.write_text('POSTGRES_DB=exam_agent\nPOSTGRES_USER=exam_agent_migrator\nPOSTGRES_PASSWORD=' + admin_password + '\n', encoding='utf-8')
values = {
    'MIGRATION_TARGET_URL': url('exam_agent_migrator', admin_password, 'exam_agent'),
    'MIGRATION_REHEARSAL_URL': url('exam_agent_migrator', admin_password, 'exam_agent_rehearsal'),
    'TEST_DATABASE_URL': url('exam_agent_migrator', admin_password, 'postgres'),
    'APP_DATABASE_URL': url('exam_agent_app', app_password, 'exam_agent'),
    'APP_DATABASE_PASSWORD': app_password,
}
settings_file.write_text(''.join(k + '=' + v + '\n' for k, v in values.items()), encoding='utf-8')
print('Private local configuration created')
'@ | & '.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Migration step failed; stop here' }
docker compose -f compose.postgresql.yml up -d --wait
if ($LASTEXITCODE -ne 0) { throw 'Docker startup failed' }
docker compose -f compose.postgresql.yml ps
git check-ignore .env.postgresql.local .env.postgresql-migration.local
```

容器为 `exam-agent-postgres`，数据卷 `exam-agent-postgres17-data`，端口只绑定 `127.0.0.1:5432`。如果必须更换端口，Compose 和全部连接配置须一起改。密码不填在命令参数中。

## A3. 演练库及正式库建结构

先建立独立演练库，再由管理员升级两个库。命令非零时停止，不 `stamp`，不清空已有库来重试。

```powershell
# 根目录；如果演练库已存在，本命令失败，先检查状态。
docker exec exam-agent-postgres createdb -U exam_agent_migrator -T template0 exam_agent_rehearsal
if ($LASTEXITCODE -ne 0) { throw 'Rehearsal database creation failed' }
Set-Location backend
@'
import os, subprocess, sys
from dotenv import dotenv_values
values = dotenv_values('../.env.postgresql-migration.local')
for key in ('MIGRATION_REHEARSAL_URL', 'MIGRATION_TARGET_URL'):
    os.environ['DATABASE_URL'] = values[key]
    for _ in range(2):
        result = subprocess.call([sys.executable, '-m', 'alembic', 'upgrade', 'head'])
        if result != 0:
            raise SystemExit(result)
'@ | & '../.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Migration step failed; stop here' }
Set-Location ..
```

预期 HEAD `20261011_0002`，包含 20 张业务表和 Alembic 版本表。`create_all()`、SQLite 补列或原始 SQLite `.dump` 不能替代这一过程。

## A4. 干跑、导入、核对：先演练，后正式

目标必须业务表为空且结构完整。导入器只读源快照，严格检查类型、JSON、NULL、字符串、逻辑属主、外键、重复键和生成状态；异常会中止，不能截断或删历史数据绕过。

本次已盘点规则仅归一化旧审查字段/备用题的明确 SQL NULL，并为新增版本/执行标识/调用标识补默认值；另一台源库出现未解释异常时停止处理。导入在同一事务内保留主键、按依赖插入、核对摘要并校准序列。

把以下**同一段**先以 `$MigrationStage = 'rehearsal'` 执行。报告通过后，把该值改成 `'actual'` 再执行一次。程序会拒绝覆盖同名报告，因此重复执行前须检查上次结果，不删除数据重跑。

```powershell
# 根目录
$MigrationStage = 'rehearsal' # 演练成功后改为 actual
$env:LOCAL_MIGRATION_STAGE = $MigrationStage
Set-Location backend
@'
import os, subprocess, sys
from pathlib import Path
from dotenv import dotenv_values
stage = os.environ['LOCAL_MIGRATION_STAGE']
assert stage in ('rehearsal', 'actual')
values = dotenv_values('../.env.postgresql-migration.local')
folder = Path('_backup/postgresql-transfer').resolve()
source = folder / 'source-snapshot.db'
assert source.is_file()
paths = [folder / (stage + '-' + name + '.json') for name in ('dry-run', 'import', 'verify')]
assert not any(path.exists() for path in paths), 'REPORTS_ALREADY_EXIST'
os.environ['MIGRATION_SOURCE_SQLITE'] = str(source)
os.environ['MIGRATION_TARGET_URL'] = values['MIGRATION_REHEARSAL_URL' if stage == 'rehearsal' else 'MIGRATION_TARGET_URL']
base = ['--source-env', 'MIGRATION_SOURCE_SQLITE', '--target-env', 'MIGRATION_TARGET_URL']
for action, path in zip(('--dry-run', '--execute'), paths[:2]):
    os.environ['MIGRATION_REPORT_PATH'] = str(path)
    command = [sys.executable, '-m', 'scripts.migrate_sqlite_to_postgres', *base,
        '--report-env', 'MIGRATION_REPORT_PATH', action]
    result = subprocess.call(command)
    if result != 0: raise SystemExit(result)
os.environ['MIGRATION_REPORT_PATH'] = str(paths[1])
os.environ['MIGRATION_VERIFY_REPORT_PATH'] = str(paths[2])
raise SystemExit(subprocess.call([sys.executable, '-m', 'scripts.verify_postgres_migration', *base,
    '--report-env', 'MIGRATION_VERIFY_REPORT_PATH', '--baseline-report-env', 'MIGRATION_REPORT_PATH']))
'@ | & '../.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Migration step failed; stop here' }
Set-Location ..
Remove-Item Env:LOCAL_MIGRATION_STAGE
```

三个命令均应退出 0。查看报告里的 `status`、`schema_head`、每表 `row_count` / `sha256` / `fields_sha256`、转换数量和 `checks`：孤立引用、重复键、生成中任务为 0，核对序列数为 18。保存快照 SHA 与所有报告，不把个人正文/账号哈希粘贴到普通日志。

如果只完成干跑，目标仍为空；若导入已经成功而核对失败，保持应用关闭，使用核对工具调查，**不再次导入**。单个命令失败时 PowerShell 未必自动停止，所以还须检查 `$LASTEXITCODE`，不能继续后续步骤。

## A5. 创建应用角色并授予 SQL 权限

正式导入和核对通过后，从根目录执行。只在不存在 `exam_agent_app` 的新目标上创建；如果角色已存在，先核实身份，不重设口令。

```powershell
@'
import psycopg
from psycopg import sql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url
values = dotenv_values('.env.postgresql-migration.local')
url = make_url(values['MIGRATION_TARGET_URL'])
assert url.host == '127.0.0.1' and url.database == 'exam_agent'
try:
    with psycopg.connect(host=url.host, port=url.port, dbname=url.database,
            user=url.username, password=url.password, connect_timeout=10) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = 'exam_agent_app'")
            assert cursor.fetchone() is None, 'APP_ROLE_ALREADY_EXISTS'
            cursor.execute(sql.SQL('CREATE ROLE exam_agent_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}').format(sql.Literal(values['APP_DATABASE_PASSWORD'])))
            cursor.execute('''
GRANT CONNECT ON DATABASE exam_agent TO exam_agent_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM exam_agent_app;
GRANT USAGE ON SCHEMA public TO exam_agent_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO exam_agent_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO exam_agent_app;
REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM exam_agent_app;
GRANT SELECT ON alembic_version TO exam_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE exam_agent_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO exam_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE exam_agent_migrator IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO exam_agent_app;
''')
    print('Application role and permissions ready')
except Exception as error:
    print('Role setup failed:', type(error).__name__)
    raise SystemExit(1) from None
'@ | & '.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Migration step failed; stop here' }
```

Web 仅使用应用账号；管理员仅用于 Alembic、备份和恢复。角色权限与创建在同一事务，失败会回滚。

## A6. 备份、切换配置、构建与启动

先按 [备份恢复文档](postgresql-backup-restore.md) 完成 PostgreSQL 逻辑备份及 UUID 临时库恢复核对；此时 API 尚未启动。保存 dump SHA、退出码和结果，再切换。

若后端/前端配置不存在，复制各自 `.env.example` 后配置真实模型密钥；若已存在，保留原认证和模型设置。`AUTH_SECRET_KEY` 后端与前端必须相同且不是模板占位符。改变签名密钥会使旧会话失效，但不会改变迁移后的密码哈希，用户重新登录即可。

```powershell
# 根目录；先准备好 backend/.env 和 frontend/.env.local 的真实认证、模型配置
@'
import shutil
from pathlib import Path
from dotenv import dotenv_values, set_key
backend = Path('backend/.env')
frontend = Path('frontend/.env.local')
values = dotenv_values('.env.postgresql-migration.local')
before, front = dotenv_values(backend), dotenv_values(frontend)
assert before.get('AUTH_SECRET_KEY') and before['AUTH_SECRET_KEY'] == front.get('AUTH_SECRET_KEY')
assert not before['AUTH_SECRET_KEY'].startswith('change-me')
assert before.get('LLM_API_KEY') and before['LLM_API_KEY'] != 'your-api-key-here'
folder = Path('backend/_backup/postgresql-transfer')
for source, name in ((backend, 'backend-before-cutover.env.local'), (frontend, 'frontend-before-cutover.env.local')):
    target = folder / name
    assert not target.exists(), 'CONFIG_BACKUP_ALREADY_EXISTS'
    shutil.copyfile(source, target)
set_key(str(backend), 'DATABASE_URL', values['APP_DATABASE_URL'])
set_key(str(backend), 'APP_ENV', 'production')
set_key(str(frontend), 'BACKEND_URL', 'http://127.0.0.1:8000')
set_key(str(frontend), 'SESSION_COOKIE_SECURE', 'false')
print('Local application configuration switched; credentials not displayed')
'@ | & '.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Migration step failed; stop here' }
Set-Location backend
& '../.venv/Scripts/python.exe' -m scripts.check_database
if ($LASTEXITCODE -ne 0) { throw 'Schema check failed' }
Set-Location ../frontend
$Node = (Get-Command node.exe -ErrorAction Stop).Source
$NpmCli = Join-Path (Split-Path $Node) 'node_modules/npm/bin/npm-cli.js'
& $Node $NpmCli ci
if ($LASTEXITCODE -ne 0) { throw 'Frontend dependencies failed' }
& $Node ./node_modules/next/dist/bin/next build
if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
Set-Location ..
```

如果本机 npm shim 会触发被禁止的 WSL，使用上述 Node 直接执行 npm CLI；若该文件路径不存在，用实际安装位置替换，不复制旧机器的 node_modules。统一质量门 `scripts/verify.ps1` 当前含原机器 Node 绝对路径，先把其 `$Node` 改为目标机 `node.exe` 路径再执行；bootstrap 读取 A2 生成的本机测试配置，回归只创建合成临时库。

两个终端分别运行（不要增加 workers，不在本步使用多实例）：

```powershell
# 根目录 -> backend
Set-Location backend
& '../.venv/Scripts/python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

```powershell
# 根目录 -> frontend
Set-Location frontend
$Node = (Get-Command node.exe -ErrorAction Stop).Source
& $Node ./node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000
```

在 `http://127.0.0.1:3000` 用原账号登录：检查首页、本人历史课程/成绩/错题/复习记录；未登录接口 401，他人资源 404。用专用账号验证普通新增和修改，不拿历史记录做删除测试。模型调用有真实费用，日常数据迁移验收不要求调用真实模型。原账号口令仍用原口令，不输出或手工修改密码哈希。

记录验收结果后开放日常使用。M1 单 API / 单 worker、进程内后台任务；硬额度预留、持久化 Worker 和多实例属于 M2，不能因为数据库迁移成功就扩大该范围。

## B. 把本机最新 PostgreSQL 搬到另一台机器

1. 源机停止接受新生成请求，等待任务结束，停 API/后台/发布写入，按 [备份恢复文档](postgresql-backup-restore.md) 制作**新的** `pg_dump -Fc`；记录 SHA 和当时全字段摘要。不要直接用 2026-10-11 迁移当天的旧备份代表最新数据。
2. 把 dump、摘要基线、匹配的完整源码通过受控渠道搬到目标机，检查 SHA；目标机做第0节、A2的环境及新Docker准备。源机密码不需要成为目标机的数据库密码。
3. **不执行 A3 / A4**：dump 自带结构、数据、序列与 Alembic 版本。全新目标 `exam_agent` 里应无用户业务表；有数据时停止，不能覆盖。先执行下面检查，预期 `business_tables=0`，不是 0 就停止：

```powershell
$RestoreTargetTableCount = docker exec exam-agent-postgres psql -U exam_agent_migrator -d exam_agent -v ON_ERROR_STOP=1 -At -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
if ($LASTEXITCODE -ne 0 -or (($RestoreTargetTableCount -join '').Trim()) -ne '0') { throw 'Restore target is not empty or cannot be checked' }
```
4. 将 dump 放在目标 `backend/_backup/postgresql-transfer/incoming.dump`，基线放在 `incoming-digest.json`。正式恢复之前，目标根目录先做 UUID 独立库演练：

```powershell
$RestoreDb = 'exam_agent_restore_' + [guid]::NewGuid().ToString('N')
docker cp backend/_backup/postgresql-transfer/incoming.dump exam-agent-postgres:/tmp/exam-agent-incoming.dump
if ($LASTEXITCODE -ne 0) { throw 'Dump copy failed' }
docker exec exam-agent-postgres createdb -U exam_agent_migrator -T template0 $RestoreDb
if ($LASTEXITCODE -ne 0) { throw 'Rehearsal create failed' }
docker exec exam-agent-postgres pg_restore -U exam_agent_migrator -d $RestoreDb --exit-on-error --no-owner --no-privileges /tmp/exam-agent-incoming.dump
if ($LASTEXITCODE -ne 0) { throw 'Rehearsal restore failed; preserve evidence' }
# 接下来执行 B 摘要代码：DigestMode=verify，DigestDatabase=$RestoreDb。
# 核对成功后只清理本次 UUID 库，不能使用 exam_agent。
```

核对通过后在同一终端执行：

```powershell
if ($RestoreDb -notmatch '^exam_agent_restore_[0-9a-f]{32}$') { throw 'Invalid restore database' }
docker exec exam-agent-postgres dropdb -U exam_agent_migrator $RestoreDb
if ($LASTEXITCODE -ne 0) { throw 'Rehearsal cleanup failed' }
```

临时库恢复或核对失败时，保留错误报告，修复原因后按该 UUID 清理；不得继续正式恢复。演练通过后，再检查正式库仍为空，然后执行正式恢复：

```powershell
New-Item -ItemType Directory -Path backend/_backup/postgresql-transfer -Force | Out-Null
$RestoreTargetTableCount = docker exec exam-agent-postgres psql -U exam_agent_migrator -d exam_agent -v ON_ERROR_STOP=1 -At -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
if ($LASTEXITCODE -ne 0 -or (($RestoreTargetTableCount -join '').Trim()) -ne '0') { throw 'Restore target is not empty or cannot be checked' }
docker cp backend/_backup/postgresql-transfer/incoming.dump exam-agent-postgres:/tmp/exam-agent-incoming.dump
if ($LASTEXITCODE -ne 0) { throw 'Dump copy failed' }
docker exec exam-agent-postgres pg_restore -U exam_agent_migrator -d exam_agent --exit-on-error --no-owner --no-privileges /tmp/exam-agent-incoming.dump
if ($LASTEXITCODE -ne 0) { throw 'Restore failed; keep API stopped' }
# 上一条退出0后才清理容器临时文件；本地dump保留
docker exec exam-agent-postgres rm -f /tmp/exam-agent-incoming.dump
```

5. 检查恢复的 HEAD 与源码一致，并与**这份新 dump 的摘要基线**逐字段核对，使用下节代码（`DigestDatabase='exam_agent'`）。正式库恢复报错时保持停服，不能在部分恢复上盲目重复 `pg_restore`。
6. 执行 A5 在目标机创建本机应用账号并恢复权限，再执行 A6。`--no-owner --no-privileges` 意味着源机账号/权限不会自动搬来，不能省略权限恢复。

本流程不是跨机器双写/账号合并；切换后以所选的新 PostgreSQL 为唯一写入位置，避免两份库继续各自产生无法自动合并的进度。

### B流程的摘要基线导出与目标核对

源机停止写入后、制作新 dump 时，把 `$DigestMode` 设为 `export`，在源项目根目录执行下面代码；导出 `backend/_backup/postgresql-transfer/current-digest.json`。源机保持停止写入直至 dump 完成，这样基线和 dump 属于同一份稳定数据。将此 JSON 复制到目标同目录并改名为 `incoming-digest.json`；目标恢复之后、启动 API 之前，把 `$DigestMode` 改为 `verify` 再执行相同代码。原机已有 PostgreSQL 连接配置，目标连接配置来自 A2。

```powershell
# 源机 export；目标机 verify。两端均从项目根目录运行。
$DigestMode = 'export'
$DigestDatabase = 'exam_agent' # 目标临时库演练时改为 $RestoreDb
$env:LOCAL_DIGEST_MODE = $DigestMode
$env:LOCAL_DIGEST_DATABASE = $DigestDatabase
Set-Location backend
@'
import json, os, re
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from scripts import postgresql_migration as migration
engine = None
try:
    mode = os.environ['LOCAL_DIGEST_MODE']
    assert mode in ('export', 'verify')
    url = make_url(dotenv_values('../.env.postgresql-migration.local')['MIGRATION_TARGET_URL'])
    assert url.host == '127.0.0.1' and url.database == 'exam_agent'
    database = os.environ['LOCAL_DIGEST_DATABASE']
    assert database == 'exam_agent' or re.fullmatch(r'exam_agent_restore_[0-9a-f]{32}', database)
    assert mode == 'verify' or database == 'exam_agent'
    url = url.set(database=database)
    engine = create_engine(url, poolclass=NullPool, hide_parameters=True,
        connect_args={'connect_timeout': 10, 'options': '-c timezone=UTC'})
    with engine.connect().execution_options(isolation_level='REPEATABLE READ') as connection:
        with connection.begin():
            connection.execute(text('SET TRANSACTION READ ONLY'))
            migration.validate_target(connection, require_empty=False)
            rows = migration._target_rows(connection)
            migration._validate_relations(rows)
            migration._validate_sequence_readiness(connection, rows)
            result = {'schema_head': migration.HEAD, 'tables': migration.summarize(rows)}
    folder = Path('_backup/postgresql-transfer')
    folder.mkdir(parents=True, exist_ok=True)
    if mode == 'export':
        with (folder / 'current-digest.json').open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2, sort_keys=True)
    else:
        baseline = json.loads((folder / 'incoming-digest.json').read_text(encoding='utf-8'))
        assert result == baseline, 'FULL_FIELD_DIGEST_MISMATCH'
    print('PostgreSQL digest operation OK:', mode)
except Exception as error:
    print('PostgreSQL digest operation failed:', type(error).__name__)
    raise SystemExit(1) from None
finally:
    if engine is not None: engine.dispose()
'@ | & '../.venv/Scripts/python.exe' -
if ($LASTEXITCODE -ne 0) { throw 'Digest operation failed; keep API stopped' }
Set-Location ..
Remove-Item Env:LOCAL_DIGEST_MODE
Remove-Item Env:LOCAL_DIGEST_DATABASE
```

导出文件已存在时不覆盖；为新的备份轮次保留上一份基线后使用新目录。上述检查只读数据库，摘要文件不包含个人正文和密码哈希原值；核对不一致就停止，不修改基线使其通过。

## 故障与回退

| 问题 | 处理 |
|---|---|
| Docker启动或5432连接失败 | 先查容器健康、端口冲突和本机配置，不改回SQLite掩盖问题 |
| `TARGET_NOT_EMPTY` / 已有报告或角色 | 核对上次阶段结果；不要删正式数据、重置口令或覆盖基线 |
| JSON、NULL、长度、属主、生成状态预检失败 | 保存脱敏报告，解释异常后再决定转换规则，不截断、不删历史行 |
| schema HEAD不匹配 | 管理员独立执行Alembic，失败停服；不stamp、不用sync_schema |
| 登录成功又未登录 | 核对前后端AUTH密钥一致，本机HTTP设SESSION_COOKIE_SECURE=false |
| 已切换且产生新增业务数据 | 停写并备份当前PG；不能直接恢复旧SQLite配置，否则丢新增数据 |

切换前保留源SQLite、只读快照、原配置、导入/核对报告及PG dump。没有新PG写入时可以停服务并恢复原配置；已有新写入时优先修复或恢复PG，反向迁回SQLite须另行设计和核对。

## 交付检查清单

- [ ] 使用了包含本次迁移改动的源码，目标机依赖重新安装。
- [ ] 数据来源选对，原库/快照/新dump的SHA已记录且转移后匹配。
- [ ] 新Docker仅监听本机；管理员与应用账号分离，密钥文件被Git忽略。
- [ ] A流程：演练、正式干跑/导入/全字段核对均退出0；B流程：新dump恢复和对应基线核对通过。
- [ ] 18序列、HEAD、外键/属主、唯一约束正常，转换无未解释差异。
- [ ] 逻辑备份与UUID独立库恢复通过，临时资源清理，dump保留。
- [ ] 前后端真实配置一致，单worker启动、原账号登录与专用账号读写通过。
- [ ] 切换后停止向旧库写入，后续日常备份以新PG为准。

相关文档：[迁移设计计划](plans/2026-10-11-postgresql-migration.md)、[本机实际执行记录](plans/2026-10-11-postgresql-local-execution.md)、[本地运维](postgresql-local.md)。
