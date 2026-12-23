# 给发行物签自签名证书（内部版本用，不需要买代码签名证书）
#
# 作用：签完之后 exe 上有数字签名，属性里能看到「数字签名」页；
#      但证书不是公共 CA 签的，别人第一次运行仍会看到「未知发布者」，
#      只是提示从「无签名」变成「签名证书不受信任」。要彻底消掉提示只能买证书。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File build\sign_release.ps1
#   powershell -ExecutionPolicy Bypass -File build\sign_release.ps1 -Version 0.4.0
param(
    [string]$Version = "",
    [switch]$SkipCertificate
)

$ErrorActionPreference = 'Stop'
# 有些环境里 Cert: 盘没自动挂上，先显式拉一下安全模块
Import-Module Microsoft.PowerShell.Security -ErrorAction SilentlyContinue
$root = Split-Path -Parent $PSScriptRoot

if (-not $Version) {
    $verPy = Join-Path $root 'app\version.py'
    $line = Select-String -Path $verPy -Pattern '^VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($line) { $Version = $line.Matches[0].Groups[1].Value }
}
if (-not $Version) { throw "拿不到版本号，用 -Version 指定" }

$subject = "CN=PwmVault, O=PwmVault, C=CN"
$cert = $null

if (-not $SkipCertificate) {
    $cert = Get-ChildItem Cert:\CurrentUser\My |
        Where-Object { $_.Subject -eq $subject -and $_.NotAfter -gt (Get-Date) } |
        Sort-Object NotAfter -Descending | Select-Object -First 1

    if (-not $cert) {
        Write-Host "没有可用证书，新签一张（5 年，只签代码）…"
        $cert = New-SelfSignedCertificate `
            -Type CodeSigningCert `
            -Subject $subject `
            -KeyAlgorithm RSA `
            -KeyLength 2048 `
            -Provider "Microsoft Software Key Storage Provider" `
            -KeyUsage DigitalSignature `
            -KeyExportPolicy Exportable `
            -CertStoreLocation Cert:\CurrentUser\My `
            -NotAfter (Get-Date).AddYears(5) `
            -FriendlyName "PwmVault 自签代码签名"
        $cerPath = Join-Path $root 'build\PwmVault-codesign.cer'
        Export-Certificate -Cert $cert -FilePath $cerPath -Type CERT | Out-Null
        Write-Host "公钥已导出：$cerPath（分发给用户装进「受信任的根」就不再提示）"
    }
    Write-Host ("用证书：{0}  指纹 {1}  到期 {2:yyyy-MM-dd}" -f $cert.Subject, $cert.Thumbprint, $cert.NotAfter)
}

$targets = @()
$distExe = Join-Path $root 'dist\PwmVault\PwmVault.exe'
if (Test-Path $distExe) { $targets += $distExe }
$rel = Join-Path $root ("release\" + $Version)
if (Test-Path $rel) {
    $targets += (Get-ChildItem $rel -Filter '*.exe' | ForEach-Object { $_.FullName })
}
if (-not $targets) { throw "没有可签的文件（先跑 build\make_release.py）" }

foreach ($f in $targets) {
    try {
        # 不连公共时间戳服务器：断网/墙内会把签名卡死几十秒，
        # 自签的内部版本不需要长期有效的时间戳
        $sig = Set-AuthenticodeSignature -FilePath $f -Certificate $cert -HashAlgorithm SHA256
        Write-Host ("签名 {0} → {1}" -f (Split-Path -Leaf $f), $sig.Status)
    }
    catch {
        Write-Host ("签名失败 {0} → {1}" -f (Split-Path -Leaf $f), $_.Exception.Message)
    }
}

Write-Host ""
foreach ($f in $targets) {
    $s = Get-AuthenticodeSignature -FilePath $f
    Write-Host ("{0,-28} {1}" -f (Split-Path -Leaf $f), $s.Status)
}
Write-Host ""
Write-Host "提醒：自签名对别人仍是「未知发布者」，发布说明里必须写清楚，别当官方签名宣传。"
