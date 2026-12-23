# 一键打包：图标 → 版本资源 → 扩展身份 → 目录版 exe
# 用法：powershell -ExecutionPolicy Bypass -File build\build.ps1
#      只想要完整发行包（exe + payload.zip + 安装器）就跑 python build\make_release.py
$ErrorActionPreference = 'Stop'
$py = 'C:\Users\13069\AppData\Local\Programs\Python\Python312\python.exe'
$root = Split-Path -Parent $PSScriptRoot

Set-Location $root
& $py (Join-Path $root 'build\make_icon.py')
& $py (Join-Path $root 'build\make_version_info.py')
& $py (Join-Path $root 'build\make_extension.py')
& $py -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $root 'dist') `
    --workpath (Join-Path $root 'buildwork') `
    (Join-Path $root 'build\pwmvault.spec')

$exe = Join-Path $root 'dist\PwmVault\PwmVault.exe'
if (-not (Test-Path $exe)) { throw "打包失败：没看到 $exe" }
$size = (Get-ChildItem (Join-Path $root 'dist\PwmVault') -Recurse |
         Measure-Object Length -Sum).Sum / 1MB
Write-Host ("OK  {0}  ({1:N1} MB)" -f $exe, $size)
