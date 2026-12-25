# PwmVault · 密码保险柜

**给 Agent 的钥匙串。** 本地加密、离线运行、可审计的凭据中枢。

[产品页](https://allen202611.github.io/pwmvault/) · [源码](https://github.com/allen202611/pwmvault) · [安全政策](SECURITY.md) · [变更记录](CHANGELOG.md)

> 巧手（Mindreach）让 Agent 有了手，PwmVault 让它有钥匙。

<table>
<tr>
<td><img src="docs/screenshots/01-unlock.png" width="250"></td>
<td><img src="docs/screenshots/02-vault-list.png" width="250"></td>
<td><img src="docs/screenshots/03-storage-backup.png" width="250"></td>
</tr>
<tr>
<td align="center">主密码解锁 · 不联网</td>
<td align="center">保险柜列表 · 按站点分组</td>
<td align="center">加密备份 · 导出即密文</td>
</tr>
</table>

---

## 它解决什么问题

Agent 已经能点网页、填表单、跑完整流程，但每次都卡在同一个地方：**登录**。

现有的三种做法都有明显缺陷：

| 做法 | 问题 |
|---|---|
| 把密码写进 prompt | 密码进了上下文，同时进了日志、缓存和下一轮对话 |
| 让 Agent 复用你的浏览器 profile | Agent 等于拿到了你全部登录态，无法按站点收窄 |
| 让 Agent 自己记密码 | 明文落在模型侧，且无法审计 |

PwmVault 的做法是把密码留在**本机加密库**里，Agent 只拿到一张**一次性票据**：

> 哪个身份 · 填到哪个窗口 · 60 秒内有效 · 只能用一次

票据里没有一个字符的密码。就算票据被截获，也只能触发一次填充，而且必须在同一个窗口里。
主密码从未离开过你的键盘。

---

## 两个半边

同一个产品的两面，数据格式互通，可以互相导入。

| | 桌面版 | 本地服务 |
|---|---|---|
| **给谁用** | 人 | Agent / 巧手 |
| **形态** | PySide6 原生窗口 | 命令行 + 回环 HTTP + MCP Server |
| **位置** | [`app/`](app/) | [`PwmVault/pwm/`](PwmVault/pwm/) |
| **能力** | 全功能管理 | 只读查询、一次性填票、取 TOTP、看审计 |
| **典型场景** | 建库、录入、改密码、备份 | Agent 要登录某个站点时，来取一次票 |

桌面版不只是外壳：主密码解锁、条目管理、证件拍照 OCR 回填、分层加密备份、回收站、审计日志都在这一侧。
本地服务是刻意的窄接口——它**不能**读密码、不能导出、不能查看明文、不能填到票据没绑定的窗口。

---

## 和巧手配合

[巧手 Mindreach](https://github.com/allen202611/mindreach) 是 Agent 在桌面和浏览器上的肢体延伸：能点、能敲、能看。
PwmVault 是它的钥匙串：用哪个身份、能不能进门、能进门几次。

两者互相独立，各自安装、各自运行，任一方不存在都不影响另一方。
装在一起时形成一个闭环：

```
巧手要操作某站点
  → 向 PwmVault 查「这个域名下有哪些身份」（只返回名称，不返回密码）
  → 取一张一次性票据，绑定目标窗口
  → PwmVault 自己往那个窗口里填一次
  → 巧手接着干活
```

通信契约见 [docs/巧手联动接口-v2.md](docs/巧手联动接口-v2.md)。

---

## 安全模型

这些不是宣传词，是设计约束：

- **主密码永不落盘**。Argon2id 派生密钥，AES-256-GCM 整库加密，忘了就打不开，没有找回通道。
- **查看明文要重解一次库**。点「查看密码」时，用你刚输入的密码重新解密——解得开才显示，屏幕上带 30 秒倒计时。
- **剪贴板 30 秒自动清空**，避免复制后忘了。
- **Agent 通道默认关闭**。开启后仍需逐客户端信任，配白名单、目标绑定和每小时频次上限。
- **审计只记动作**。「谁在什么时候动了哪条、成没成」，不记任何内容。查看记录里也没有密码。
- **旧密码进历史**。改密码时自动留档，随时可以回退，不用担心改错。

---

## 功能

**解锁与加密**
主密码解锁 · Argon2id + AES-256-GCM · 自动锁定 · 无人值守解锁 · 快捷解锁接线

**条目**
登录 / 应用 / 笔记 / 证件四类 · 网站与窗口绑定 · 收藏 · 搜索高亮 · 敏感字段掩码

**证件**
身份证 / 驾驶证 / 护照等拍照 OCR 自动回填 · 按版式规则补全与校验 · 照片缩略图带描边

**凭据能力**
TOTP 动态口令（含 otpauth 链接）· 密码历史 · 强密码生成 · 强度评估 · 一键填入（浏览器扩展）

**数据流转**
CSV 批量导入 · 分层加密备份与一键恢复 · 回收站 · 局域网密文同步 · 审计日志

**给 Agent 的接口**
回环 HTTP 只读通道 · 一次性票据 · MCP Server · 命令行

---

## 快速开始

**用桌面版（推荐给人用）**

两种装法，任选：

**装好就用（不用装 Python）**：到 [Releases](https://github.com/allen202611/pwmvault/releases/latest) 下 `PwmVault-<版本>-Windows.zip`，解压到同一个文件夹，双击里面的 `PwmVault-Setup-<版本>.exe` 即装（安装器会自己读同目录的 `payload.zip`，不用手动解压）。

> 安装包没有代码签名，Windows 可能提示「未知发布者」，这是预期内的事。
> 国内直连 GitHub 下大文件经常半路断（本机实测 `curl 55 Connection reset` / 443 连接超时），这是链路问题不是文件坏了。**实测可用的镜像**（下载完用 `SHA256SUMS.txt` 对一下哈希，本机验过一致）：
> `https://ghfast.top/https://github.com/allen202611/pwmvault/releases/download/v0.7.33/PwmVault-0.7.33-Windows.zip`
> （用法就是把 `https://ghfast.top/` 接在 GitHub 原链前面；本机实测 61 MB 的包 27 秒下完，2.3 MB/s。）

**跑源码（需要 Python 3.12）**：

```powershell
python -m pip install -r requirements.txt
python app\main.py
```

首次启动设置主密码（12 位以上），建库，然后就能录入了。
`winrt-*` 那组包只影响证件 OCR，不装也能正常跑。

**用单文件网页版（零安装）**

直接用 Edge / Chrome 打开 [`密码本.html`](密码本.html)。单文件、离线、不联网，拷到 U 盘也能用。
和桌面版同一个库格式，可以互相导入。

**接给 Agent（给开发者）**

```powershell
cd PwmVault
.\安装.cmd        # 建独立环境，装 argon2-cffi + cryptography
.\建库.cmd        # 设主密码
.\启动服务.cmd    # 起本地服务
```

数据落在 `%LOCALAPPDATA%\PwmVault\`，Agent 通道默认关闭，需要在设置里显式打开并授权客户端。

---

## 技术栈

Python 3.12 + PySide6（Qt 6）· Argon2id · AES-256-GCM · Windows 10 1809+ / 11 x64
约 2.4 万行 Python，61 个模块。证件识别调用系统自带 OCR 组件，不需要额外运行库。

## 目录

```
app/         桌面版（PySide6）
PwmVault/    本地服务（命令行 + HTTP + MCP），给 Agent 用
ext/         浏览器自动填充扩展
docs/        设计与接口文档
tests/       回归测试
tests_ui/    界面断言测试
密码本.html  单文件网页版
```

### 跑测试

clone 到任何路径都能直接跑，不需要设 `PYTHONPATH`（每个脚本按 `__file__` 自己定位仓库）：

```powershell
.\scripts\run-tests.ps1                       # 一条命令全跑，结束打印 total/failed

$env:QT_QPA_PLATFORM = 'offscreen'            # 无显示器也能跑
python tests_ui\test_ocr_rules.py             # 跑单个
```

共 61 个用例。少数界面用例会把截图写到 `shots/`（已在 .gitignore），`test_portable.py` 会临时建出 `dist/PwmVault/` 并在结束时清掉。

---

## 许可证

[Apache-2.0](LICENSE)

---

<sub>English: **PwmVault** is a local-first, offline credential vault that lets AI agents log into websites without ever touching your passwords. Agents receive a single-use ticket — *which identity, which window, within 60 seconds* — never the secret itself. Pairs with [Mindreach](https://github.com/allen202611/mindreach) as its keychain.</sub>
