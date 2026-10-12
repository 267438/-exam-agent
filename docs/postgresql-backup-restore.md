# 本机 PostgreSQL 备份与恢复演练

以下流程用于当前 Docker PostgreSQL。本次补充文档未重新执行变更操作；已完成的切换备份恢复证据见 [执行记录](plans/2026-10-11-postgresql-local-execution.md)。

先停止接收新生成请求，等待正在运行的生成任务结束，再正常停止 API 和发布 CLI，确认没有业务写入，保留数据库容器运行。结果未知的付费任务须先记录和处置，不自动重复调用模型。核对函数会拒绝残留 `generating` 行，不可跳过该检查。这样可把恢复库与当前业务库全字段比较；有新增数据时不能拿最初 SQLite 快照验证日常备份。

在仓库根目录执行以下**完整代码块**。恢复使用 UUID 新库，绝不覆盖 `exam_agent`；不要修改自动生成的恢复库名。容器内管理员使用已配置的 Unix socket 认证，命令行不含密码。任一步失败不切换业务配置。

```powershell
$Container = 'exam-agent-postgres'
$RestoreDb = 'exam_agent_restore_' + [guid]::NewGuid().ToString('N')
if ($RestoreDb -notmatch '^exam_agent_restore_[0-9a-f]{32}$') { throw 'Invalid restore database' }
$RemoteDump = '/tmp/' + $RestoreDb + '.dump'
$BackupDirectory = Join-Path (Get-Location) 'backend/_backup/postgresql-maintenance'
New-Item -ItemType Directory -Path $BackupDirectory -Force | Out-Null
$LocalDump = Join-Path $BackupDirectory ($RestoreDb + '.dump')
$RestoreCreated = $false

function Invoke-LocalDocker([string[]]$DockerArgs) {
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) { throw 'Docker database operation failed' }
}

try {
    Invoke-LocalDocker @('exec', $Container, 'pg_dump', '-U', 'exam_agent_migrator', '-d', 'exam_agent', '-Fc', '-f', $RemoteDump)
    Invoke-LocalDocker @('cp', "${Container}:${RemoteDump}", $LocalDump)
    Get-FileHash -LiteralPath $LocalDump -Algorithm SHA256
    Invoke-LocalDocker @('exec', $Container, 'createdb', '-U', 'exam_agent_migrator', '-T', 'template0', $RestoreDb)
    $RestoreCreated = $true
    Invoke-LocalDocker @('exec', $Container, 'pg_restore', '-U', 'exam_agent_migrator', '-d', $RestoreDb, '--exit-on-error', '--no-owner', '--no-privileges', $RemoteDump)

    # 全字段摘要、HEAD、关系及序列只读检查；只输出聚合结论。
    $env:RESTORE_DATABASE_NAME = $RestoreDb
    Push-Location backend
    try {
        @'
import os, re
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from scripts import postgresql_migration as migration
name = os.environ['RESTORE_DATABASE_NAME']
assert re.fullmatch(r'exam_agent_restore_[0-9a-f]{32}', name)
url = make_url(dotenv_values('../.env.postgresql-migration.local')['MIGRATION_TARGET_URL'])
assert url.database == 'exam_agent' and url.host == '127.0.0.1'
def audit(database):
    engine = create_engine(url.set(database=database), poolclass=NullPool, hide_parameters=True,
        connect_args={'connect_timeout': 10, 'options': '-c timezone=UTC'})
    try:
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as connection:
            with connection.begin():
                connection.execute(text('SET TRANSACTION READ ONLY'))
                migration.validate_target(connection, require_empty=False)
                rows = migration._target_rows(connection)
                migration._validate_relations(rows)
                migration._validate_sequence_readiness(connection, rows)
                return migration.summarize(rows)
    finally:
        engine.dispose()
assert audit('exam_agent') == audit(name), 'RESTORE_DIGEST_MISMATCH'
print('restore_verify: full-field digests / relations / sequences OK')
'@ | & '../.venv/Scripts/python.exe' -
        if ($LASTEXITCODE -ne 0) { throw 'Restore verification failed' }
    } finally {
        Pop-Location
        Remove-Item Env:RESTORE_DATABASE_NAME -ErrorAction SilentlyContinue
    }

    # 权限只作用于恢复库；不会修改应用账号口令和管理员能力。
    $PermissionSql = "GRANT CONNECT ON DATABASE `"$RestoreDb`" TO exam_agent_app;" + @'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM exam_agent_app;
GRANT USAGE ON SCHEMA public TO exam_agent_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO exam_agent_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO exam_agent_app;
REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM exam_agent_app;
GRANT SELECT ON alembic_version TO exam_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE exam_agent_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO exam_agent_app;
ALTER DEFAULT PRIVILEGES FOR ROLE exam_agent_migrator IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO exam_agent_app;
SELECT version_num FROM alembic_version;
SELECT has_schema_privilege('exam_agent_app','public','USAGE') AS schema_usage,
       has_schema_privilege('exam_agent_app','public','CREATE') AS schema_create,
       has_table_privilege('exam_agent_app','alembic_version','SELECT') AS version_read,
       has_table_privilege('exam_agent_app','alembic_version','UPDATE') AS version_write;
'@
    $PermissionSql | docker exec -i $Container psql -U exam_agent_migrator -d $RestoreDb -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw 'Restore privileges failed' }
    # 预期 HEAD=20261011_0002；权限依次 true / false / true / false。
} finally {
    try {
        if ($RestoreCreated) {
            Invoke-LocalDocker @('exec', $Container, 'dropdb', '-U', 'exam_agent_migrator', $RestoreDb)
        }
    } finally {
        Invoke-LocalDocker @('exec', $Container, 'rm', '-f', $RemoteDump)
    }
}
```

记录本地 dump 的 SHA、各步骤退出码和结论。清理仅删除本次 UUID 恢复库及容器临时文件，本地 dump 保留在 Git 忽略目录。终端中断时，核对本次 `$RestoreDb` 名称后补做清理；不要匹配名称批量删除数据库。清理失败须处理，不能视为验收通过。

如果全字段核对失败，先确认业务是否又开始写入；不要修改数据或基线使检查通过。恢复本身的错误保留日志定位，不自动重建业务库。API 停止期间可按 [运维说明](postgresql-local.md) 升级 schema；HEAD 正常后再单 worker 启动。

从已保存 dump 演练恢复时，同样生成 UUID 新库及容器路径，以 `docker cp <本地dump> <容器>:<UUID路径>` 替换 pg_dump 和导出步骤，其余恢复与权限恢复步骤相同。旧备份与当前业务库可能不同，须用该备份产生时的摘要基线验证；上述实时比较不能直接用于旧备份。

连接失败先检查 Docker 健康和本机 5432，不回落 SQLite。正式灾难恢复是另一个运维动作：先停写、保全当前数据、验证备份与权限，再明确切换目标；本演练不修改业务配置。
