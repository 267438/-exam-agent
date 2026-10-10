# 仓库质量门：Python 编译 + 全部 backend/tests/test_*.py + 前端 check。
# 任一命令非 0 立即停止。不含 verify_*.py（需要运行中的服务或特定配置）。
#
# 本机 npm/npx 可能触发被封禁的 wsl.exe，因此前端一律直接调 node_modules 二进制。

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $RepoRoot "backend"
$Frontend = Join-Path $RepoRoot "frontend"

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

Invoke-Step "python compileall" $Backend "python" @("-m", "compileall", "-q", "app", "scripts", "tests")

$tests = Get-ChildItem -Path (Join-Path $Backend "tests") -Filter "test_*.py" | Sort-Object Name
foreach ($test in $tests) {
    Invoke-Step $test.Name $Backend "python" @($test.FullName)
}

Invoke-Step "tsc --noEmit" $Frontend "node" @("./node_modules/typescript/bin/tsc", "--noEmit")
Invoke-Step "eslint" $Frontend "node" @("./node_modules/eslint/bin/eslint.js", ".")
Invoke-Step "test-markdown-blocks" $Frontend "node" @("scripts/test-markdown-blocks.mjs")
Invoke-Step "test-material-refs" $Frontend "node" @("scripts/test-material-refs.mjs")
Invoke-Step "test-material-validation" $Frontend "node" @("scripts/test-material-validation.mjs")
Invoke-Step "test-reading-gate" $Frontend "node" @("scripts/test-reading-gate.mjs")
Invoke-Step "test-exam-drafts" $Frontend "node" @("scripts/test-exam-drafts.mjs")
Invoke-Step "next build" $Frontend "node" @("./node_modules/next/dist/bin/next", "build")

Write-Host ""
Write-Host "verify.ps1: all steps exit 0"
exit 0
