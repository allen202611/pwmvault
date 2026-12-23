#Requires -Version 5.1
<#
  一键跑全部界面断言测试。

  用法：
      .\scripts\run-tests.ps1                  # 全跑
      .\scripts\run-tests.ps1 -Filter "test_fav*.py"   # 只跑匹配的

  不需要设 PYTHONPATH：每个测试脚本按 __file__ 自己定位仓库根。
  无显示器环境会自动切离屏；Windows 下自动指定系统字体目录，
  否则 Qt 离屏渲染拿不到中文字体。
#>
param(
    [string]$Filter = 'test_*.py'
)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$testDir = Join-Path $root 'tests_ui'

if (-not (Test-Path $testDir)) {
    Write-Error "找不到测试目录：$testDir"
    exit 2
}

$env:QT_QPA_PLATFORM = 'offscreen'
if (-not $env:QT_QPA_FONTDIR -and (Test-Path 'C:\Windows\Fonts')) {
    $env:QT_QPA_FONTDIR = 'C:\Windows\Fonts'
}

$scripts = Get-ChildItem $testDir -Filter $Filter -File | Sort-Object Name
if (-not $scripts) {
    Write-Error "没有匹配 $Filter 的测试"
    exit 2
}

$fail = @()
foreach ($s in $scripts) {
    Write-Host ("== " + $s.Name) -ForegroundColor Cyan
    & python $s.FullName
    if ($LASTEXITCODE -ne 0) {
        $fail += $s.Name
        Write-Host ("   FAILED (exit " + $LASTEXITCODE + ")") -ForegroundColor Red
    }
}

Write-Host ""
Write-Host ("total=" + $scripts.Count + "  failed=" + $fail.Count)
if ($fail.Count -gt 0) {
    Write-Host ("failed: " + ($fail -join ', ')) -ForegroundColor Red
    exit 1
}
Write-Host "all green" -ForegroundColor Green
exit 0
