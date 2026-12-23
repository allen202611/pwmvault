# 密码本 · 本地服务（给巧手用）

这个目录是**给程序用的那一半**。网页版 `密码本.html` 是给人用的。

## 它能干什么／不能干什么

能：告诉巧手"这个网站下有哪些账号"、拿一张一次性票据、让密码本自己往当前窗口里填一次、取一次两步验证码、看审计。

不能：读密码、导出密码、查看明文、填到票据没绑定的窗口、绕过白名单。

票据里只有"哪个身份、填到哪里、60 秒内、只能用一次"，**没有一个字符的密码**。就算票据泄露，也只能触发一次填充，而且必须在同一个窗口里。

## 装（Windows，一次）

1. 双击 `安装.cmd`（建独立环境 + 装两个依赖：argon2-cffi、cryptography）
2. 双击 `建库.cmd` 设主密码（至少 12 位）
3. 双击 `启动服务.cmd` 起服务

数据都放在 `%LOCALAPPDATA%\PwmVault\`：

```
vault.pvault      加密库（和网页版同一个格式，可以互相导入）
vault.pvault.bak  上一次保存的备份
subjects.json     谁能调、能碰哪些目标、每小时几次
logs\audit.jsonl  审计（只记谁动了哪条，不记内容）
run\port          服务端口
run\token         调用口令（只有本机当前用户能读）
run\pause.flag    急停标记，存在即暂停自动填
```

## 用（命令行，巧手剧本里直接写）

```bat
pwm status
pwm resolve --target mail.qq.com
pwm fill    --target mail.qq.com --identity "QQ 邮箱"
pwm fill    --target mail.qq.com --otp
pwm otp     --target mail.qq.com
pwm audit   --limit 20
pwm pause / pwm resume
```

`pwm fill` 的返回只有结果码和"用了第几级"：

```json
{"ok": true, "result": "ok", "level": 1, "detail": "L1 已输入"}
```

失败就是失败，会带着原因回来，不会静默跳过：

```json
{"ok": false, "result": "denied", "error": "前台窗口和票据绑定的不是同一个"}
```

## 协议（自己写客户端时看这里）

一行一个 JSON，UTF-8，`\n` 结尾，走 `127.0.0.1:<端口>`：

```json
{"token":"<run/token 里的口令>","method":"resolve","params":{"target":{"kind":"domain","value":"mail.qq.com"}}}
```

| method | 参数 | 返回 |
|---|---|---|
| `hello` | 无（不需要 token） | 版本、库状态、是否暂停 |
| `status` | — | 同上 + 闲置秒数、条数、是否静默时段 |
| `list` | — | 全部身份（标题/账号/目标，无密码） |
| `resolve` | `target` | 候选身份 + 默认 + 为什么 |
| `ticket` | `identityId,target,purpose,ttl?` | 一次性票据（默认 60 秒） |
| `fill` | `ticket,withOtp?,submit?,click?` | 结果码 + 用了第几级 |
| `otp` | `ticket` | 6 位动态码 + 剩余秒数（唯一返回明文） |
| `audit` | `limit,since?` | 审计 |
| `pause` | `on` | 急停开关 |
| `lock` / `unlock` | `master?` | 锁库／解锁 |
| `unfreeze` | `identityId,master` | 高频冻结后用主密码解冻 |

`target` 的 `kind` 可以是 `domain` / `exe` / `window`。

## 策略（`subjects.json`）

```json
{"subjects":[{"name":"qiaoshou","tokenHash":"…","targets":["mail.qq.com","*.gov.cn"],
              "ratePerHour":10,"allowOtp":true,"allowQuiet":false}],
 "quietHours":["23:30","07:00"],
 "freeze":{"windowSeconds":300,"maxRequests":3}}
```

- `targets`：这个主体能碰的目标，`*` 是全部
- `ratePerHour`：每小时最多几次
- 同一个身份 5 分钟内被要求 3 次 → 冻结，必须主密码解冻
- 静默时段只放行 `resolve`

## 自测

```bat
.venv\Scripts\python.exe -m tests.test_all
```

覆盖：加密信封与篡改检测、域名匹配（含冒充域与公共后缀）、消歧三级、票据一次性与窗口绑定、填充阶梯、动态码、白名单/限速/冻结/静默/闲置锁、导入、以及"审计里绝不出现明文"。

## 网页版也能直接调（HTTP 通道）

页面是用 `fetch` 说话的，所以同一个端口也吃 HTTP：

```
POST http://127.0.0.1:47851/rpc
Content-Type: application/json
{"token":"...","method":"autotype","params":{...}}
```

- 响应就是一坨 JSON，跟 TCP 那边一样的结构。
- 带了 `Access-Control-Allow-Origin: *`，`file://` 打开的页面也能调；`OPTIONS` 预检回 204。
- `GET` 回 `{ok:true,service:"pwm",version:"..."}`，可以拿来探活。
- token 依然必须给，没 token 只能调 `hello`。

## 自动打字（autotype）

不是扩展，是后端用 SendInput 敲键盘：

```
method=autotype
params={"ticket":"<一次性票据>","waitMs":8000,"submit":true,
        "beforeTitle":"密码本","beforeHwnd":123456}
→ {"ok":true,"code":"OK","detail":"已键入账号、密码","result":"ok"}
```

- **等页面**：前台得是浏览器窗口，而且画面得换过（窗口变了或标题变了）。界面把"点打开那一刻的标题"用 `beforeTitle` 报上来，页面秒开也能认出来。
- **逐字键入**：账号 → Tab → 密码 →（可选）回车，每步之间复核前台窗口，一变立刻停。
- **报错码**：`OK` / `NOT_READY`（等不到能填的页面）/ `FOCUS_LOST`（焦点跑了）/ `BLOCKED`（安全控件或系统不让打字）/ `ABORTED`（超时）/ `DENIED`（机密笔记、没解锁、票据不对）/ `PAUSED` / `FROZEN` / `QUIET` / `RATE`。
- **三次就停**：同一身份连续失败三次后一律 `BLOCKED`，不再往窗口里乱敲。
- **明文只在进程内存里**：不拼命令行、不落盘、不进日志、不进剪贴板。审计只记"打了哪个站、成没成、失败码"。

真机验证（Windows 11 / PC-3600，2026-12-20）：记事本里键入 `acct-test@example.com` + Tab + `Pw!2345-#ok`，读回内容逐字符一致；Edge 打开本地登录表单后成功填进账号框与密码框（读页面标题核对 `A[acct-test@example.com] P[Pw!2345-#ok]`）；没有浏览器窗口时报 `NOT_READY` 且一个字没敲。

注意：这一步默认网页自己把光标放在账号框（绝大多数登录页会）。页面没有自动聚焦时，第一次 Tab 会把焦点移到第一个输入框，文字会错位——界面上的处理是失败就降级成"复制账号/复制密码"，并提示"先点一下网页上的账号框，再点重试打字"。

## 存放：原子写、滚动备份、两份冲突

- 写入：先写 `vault.pvault.tmp`，`fsync`，再 `os.replace` 顶替。中途断电/同步中断不会留下半个库。
- 滚动备份：每次保存前把旧库拷到 `backups/vault-<时间戳>.pvault`，只留最近 10 份。
- 版本记录：旁边 `vault.pvault.meta.json` 记 `{version, savedAt, size, host, mtime}`。
- 冲突：发现磁盘上的库和自己读到的不是同一份（版本/大小/时间任一不同），**不覆盖**，先拷一份 `vault-冲突副本-<时间戳>.pvault`，再让用户二选一：
  - `adopt {"keep":"disk"}` 用磁盘那份（解不开说明人家用了别的主密码，会如实报错）
  - `adopt {"keep":"memory"}` 用当前这份覆盖，旧的留档

## 数据目录可配置（上云准备）

```
method=set_data_dir  params={"path":"C:\\Users\\13069\\OneDrive\\密码本","copy":true}
method=sync          → {"dataDir":"...","version":7,"savedAt":"...","externalChange":false,"sync":{"provider":"none","enabled":false,"implemented":false}}
```

配置写在 `%LOCALAPPDATA%\PwmVault\config.json`。换目录时会把库和版本文件复制过去，然后库回到锁定状态（要再输一次主密码）。

将来开了阿里云盘，只要把云盘同步文件夹填进这个设置项即可，代码不用动。

## 现在还没做的

- WebDAV / 对象存储：只有配置位和开关，`sync.implemented` 恒为 `false`，一行上传代码都没写。
- L0（直接写入控件）需要 UIA，还没做，现在从 L1 起。
- 浏览器扩展填充、验证码相关，属于阶段④⑤（自动登录已改为自动打字，不再需要扩展）。
