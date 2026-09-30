# 离线教学样例检查。只在临时目录写 class，不调用 API。
param([string]$JdkHome)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$courseRoot = Join-Path (Split-Path -Parent $PSScriptRoot) "docs/examples/agent-learning"
if (-not $JdkHome) {
    if (Test-Path "D:/JDK/jdk21/bin/javac.exe") { $JdkHome = "D:/JDK/jdk21" }
    elseif ($env:JAVA_HOME) { $JdkHome = $env:JAVA_HOME }
    else { throw "请传入 -JdkHome <JDK21目录>" }
}
$compiler = Join-Path $JdkHome "bin/javac.exe"
$runtime = Join-Path $JdkHome "bin/java.exe"
$courseClasses = Join-Path $env:TEMP ("agent-learning-check-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $courseClasses | Out-Null
& $compiler -encoding UTF-8 --release 21 -d $courseClasses (Join-Path $courseRoot "LearningWorkbench.java") (Join-Path $courseRoot "HttpLlmDemo.java") (Join-Path $courseRoot "PracticeLab.java")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$courseBlocks = [System.Collections.Generic.List[string]]::new()
foreach ($courseDay in 5..25) {
    $lessonPath = Join-Path (Split-Path -Parent $courseRoot) ("../ai-learning/ai-learning-day{0:D2}.md" -f $courseDay)
    $lessonSource = Get-Content -LiteralPath $lessonPath -Raw -Encoding UTF8
    $codeBlocks = [regex]::Matches($lessonSource, '```java\s*\r?\n([\s\S]*?)```')
    if ($codeBlocks.Count -ne 1) { throw "Day $courseDay 应包含一组 Java 接口草图" }
    $courseBlocks.Add($codeBlocks[0].Groups[1].Value)
}
$sketchPath = Join-Path $courseClasses "AgentCourseSketch.java"
$sketchSource = "public class AgentCourseSketch {`n" + ($courseBlocks -join "`n") + "`n}"
[System.IO.File]::WriteAllText($sketchPath, $sketchSource, [System.Text.UTF8Encoding]::new($false))
& $compiler -encoding UTF-8 --release 21 -d $courseClasses $sketchPath
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Day 5-25: 21 Java interface sketches compiled (implementation required)."
& $runtime "-Dstdout.encoding=UTF-8" -cp $courseClasses LearningWorkbench
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $runtime "-Dstdout.encoding=UTF-8" -cp $courseClasses PracticeLab all
exit $LASTEXITCODE
