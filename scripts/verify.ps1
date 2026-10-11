# 仓库质量门：Python 编译 + 全部 backend/tests/test_*.py + 前端 check。
# 任一命令非 0 立即停止。不含 verify_*.py（需要运行中的服务或特定配置）。
#
# 本机 npm/npx 可能触发被封禁的 wsl.exe，因此前端一律直接调 node_modules 二进制。

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $RepoRoot "backend"
$Frontend = Join-Path $RepoRoot "frontend"
$Python = Join-Path $RepoRoot ".venv/Scripts/python.exe"
$Node = "D:/Workspace/nvm/nodejs/node.exe"
if (-not (Test-Path -LiteralPath $Python)) { throw "Repository .venv Python is required: $Python" }
if (-not (Test-Path -LiteralPath $Node)) { throw "Direct Node binary is required: $Node" }

function Invoke-Step([string]$Name, [string]$WorkingDirectory, [string]$FilePath, [string[]]$ArgumentList) {
    Write-Host ""
    Write-Host "==> $Name"
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            Write-Host "FAILED: $Name (exit $LASTEXITCODE)"
            exit $LASTEXITCODE
        }
    } finally {
        Pop-Location
    }
}

Invoke-Step "python compileall" $Backend $Python @("-m", "compileall", "-q", "app", "scripts", "tests")
Invoke-Step "tsc --noEmit" $Frontend $Node @("./node_modules/typescript/bin/tsc", "--noEmit")
Invoke-Step "eslint" $Frontend $Node @("./node_modules/eslint/bin/eslint.js", ".")
foreach ($script in @("markdown-blocks", "material-refs", "material-validation", "reading-gate", "exam-drafts", "showcase-items", "bff-redirects")) {
    Invoke-Step "test-$script" $Frontend $Node @("--experimental-strip-types", "scripts/test-$script.mjs")
}
# The isolated BFF regression starts Next production mode and requires BUILD_ID.
Invoke-Step "next build" $Frontend $Node @("./node_modules/next/dist/bin/next", "build")
Invoke-Step "PostgreSQL backend regressions" $Backend $Python @("tests/run_postgresql_regressions.py")

Write-Host ""
Write-Host "verify.ps1: all steps exit 0"
exit 0
