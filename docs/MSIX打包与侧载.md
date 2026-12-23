# MSIX 打包与本地侧载（S6 前置）

> 结论先说：包能打出来、能装、能跑，浏览器桥在包里也照常工作；
> 但**别人装你的包**这件事没解决——自签证书只在「你自己机器」可信，
> 真要给别人装，还是得走商店代签（商店个人账号免注册费）或买证书。

## 一、包是怎么来的

```powershell
# 1. 先把主程序打出来（payload / 安装器那套照旧）
python build\make_release.py

# 2. 再打成 MSIX（不签名）
python build\make_msix.py --sdk <Windows SDK 的 bin\版本\x64>

# 3. 自签（开发机侧载用）
python build\make_msix.py --sdk <同上> --sign
```

没有 Windows SDK 也能干：NuGet 上把 `Microsoft.Windows.SDK.BuildTools` 下下来，
解压后 `bin\<版本>\x64\` 里就有 `makeappx.exe` / `signtool.exe`，用 `--sdk` 指过去即可。

产物：`release\<版本>\PwmVault_<版本>_x64.msix`（约 52 MB，里面已经带了 `extension\` 目录）。

## 二、包里改了什么（清单层面）

| 项 | 值 | 为什么 |
| --- | --- | --- |
| Identity Name | `PwmVault.PasswordVault` | 上商店时换成 Partner Center 里申请到的名字 |
| Publisher | `CN=PwmVault Dev` | 必须跟签名证书主体逐字一致，否则装不上 |
| EntryPoint | `Windows.FullTrustApplication` | 桌面程序，不是 UWP |
| 能力 | `runFullTrust` + `unvirtualizedResources` | 后者是关虚拟化的前提，属于**受限能力**，上商店要单独说明用途 |
| 文件写入虚拟化 | `disabled` | 库/备份/日志还在 `%LOCALAPPDATA%\PwmVault`，跟绿色版同一份数据 |
| 注册表写入虚拟化 | `disabled` | 设置项还写原来的 HKCU 位置 |

**为什么一定要关虚拟化**：不关的话，打包身份下写 `%LOCALAPPDATA%` 会被重定向到
`%LOCALAPPDATA%\Packages\<包名>\LocalCache\...`，用户换了装法就找不到自己的库，
备份、日志也跟着分叉。

## 三、本地侧载（自己机器验证）

1. 证书进「受信任人」（**要管理员**，一次性）：
   ```powershell
   certutil -f -addstore TrustedPeople D:\PwmVault\repo\build\dev-cert.cer
   ```
2. 装包：
   ```powershell
   Add-AppxPackage -Path D:\PwmVault\repo\release\0.5.0\PwmVault_0.5.0_x64.msix
   ```
3. 启动（包没有快捷方式，用 AUMID）：
   ```powershell
   explorer.exe shell:AppsFolder\PwmVault.PasswordVault_csecw26gj725g!PwmVault
   ```

### 踩过的三个坑（都在这台机器上实测过）

1. **`New-SelfSignedCertificate` 报 `NTE_PROV_TYPE_NOT_DEF`**：默认 CSP 不可用。
   改用 `build\dev_cert.py`（Python cryptography 造证书）。
2. **证书标成 CA 会 `0x800B0109`**「根证书必须受信任」：MSIX 把签名证书当**叶子**校验，
   放进「受信任人」就行；标成 CA 反而要求出现受信任根。
3. **只放 `CurrentUser\TrustedPeople` 不够**：仍然报 `0x800B0109`，
   必须放 `LocalMachine\TrustedPeople`（要管理员）。

## 四、验收记录（2026-12-22，PC-3600，Windows 11）

| 项 | 结果 |
| --- | --- |
| 打包 | `PwmVault_0.5.0_x64.msix` 52.2 MB，makeappx「Package creation succeeded」 |
| 签名 | `signtool sign` 成功；证书 `CN=PwmVault Dev`（叶子，代码签名 EKU） |
| 安装 | `Add-AppxPackage` 成功，落在 `C:\Program Files\WindowsApps\PwmVault.PasswordVault_0.5.0.0_x64__csecw26gj725g` |
| 启动 | 进程路径确认在 WindowsApps 下；日志写进**原位置** `%LOCALAPPDATA%\PwmVault\logs\app.log` |
| 虚拟化 | `%LOCALAPPDATA%\Packages\<包名>\` 下只有系统脚手架，没有 PwmVault 的数据副本 |
| 浏览器桥 | 包内程序照样开 `127.0.0.1:47870`，`/ping` 回 200（`bridge:2`），`/match` 锁库回 423 |
| 清理 | 卸载包 + 删掉证书后恢复原状（脚本见下） |

## 五、还原

```powershell
# 卸载包
Get-AppxPackage -Name PwmVault.PasswordVault | Remove-AppxPackage
# 删掉受信任人里的开发证书（管理员）
certutil -delstore TrustedPeople "PwmVault Dev"
# 用户证书存储里也清一遍
certutil -user -delstore My "PwmVault Dev"
certutil -user -delstore Root "PwmVault Dev"
```

## 六、还没解决的事

- **陌生人装不了**：自签证书在别人机器上仍然「未知发布者」，甚至直接装不上。
  想让人安心装，只有两条路：商店代签（个人账号免注册费，但要过审 + 说明
  `unvirtualizedResources` 用途），或者买 OV/EV 证书（OV 仍要积累 SmartScreen 声誉）。
- **商店审核要准备的材料**：`unvirtualizedResources` 的用途说明（一句「密码库存
  在用户自己的 AppData 里，不重定向才能与绿色版共用同一份数据」）、隐私说明
  （本产品不联网、不上传）、以及扩展的分发方式（扩展仍要用户手动加载，商店不管浏览器扩展）。
- **扩展上架**：要做成商店之外的正规分发，得走 Edge 加载项商店 / Chrome 网上应用店，
  各自要开发者账号，与 MSIX 是两条独立管线。
