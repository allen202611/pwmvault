# 变更记录

## 0.7.33 — 安装包首发（2026-12-25）

**详情从底部卡改成居中浮层**
- 点列表任意一条 → 详情以居中面板弹出（横向与底部卡同宽，纵向按内容长、居中于门板），不再是底部那条 224 高的窄卡
- 面板里一次列全：到期、标签、登录方式、上次使用、条目；底部卡塞不下的信息不用再进编辑页看
- 点面板外任意空白处即收起并顺手切到所点行；`Esc` 先收浮层（不再直接锁柜）；右上角 ✕ 关闭
- 证件类条目按字段数自适应高度，不再留空余；关闭态几何完全不变

**修掉一处叠字**
- 银行卡详情右列第二格 `VALID` 与 `UPDATED` 叠在一起，`UPDATED` 改到浮层的「更新」行

**自动锁定后不再向人要主密码**
- `app/agent_bridge.py` 新增 `unlocker` 与 `_silent_unlock()`：库到点自动锁定之后，Agent 再来请求时按 `host_unlock.seal` 静默再解一次，不弹主密码、不改自动锁定开关。判据与启动时那次完全一致（托管解锁开关 + `vaultId`/KDF 指纹对得上），对不上就回落锁屏并退避 30 秒，不静默放行、不反复撞 DPAPI。
- `app/main.py` 新增 `auto_unlock_for_agent()`：解开后把界面从锁屏切回列表屏，避免「库里已解锁、界面还显示锁屏」的错位。
- 每次静默解锁都落审计（`ai:<客户端> / unlock`）。

**托管解锁覆盖界面**
- `app/main.py` 新增 `try_host_unlock_gui()`：界面启动时按 `hostUnlock.enabled` + DPAPI 封包自开库，成功后直接进列表屏，不必有人守着敲主密码。
- 人在界面点「锁定」仍然有效，只在启动那一刻试一次。

**MCP 外壳**
- `pwm/mcp_server.py`：stdio 三个流强制 UTF-8（`_force_utf8()`）。打包成 exe 后 Windows 按系统页 cp936 解码管道，中文工具描述会变乱码；现在 `PwmVault.exe --mcp` 回合法 UTF-8。

**审计一直是空账（这次修掉）**
- 传给 Agent 通道的 `audit=` 是界面「安全面板」控件，控件没打开时是 `None`，读写从来没落账。现在写进库目录 `logs/audit.jsonl`，与 `pwm serve` 同一本账。

**安装包首发**
- 新增图形安装器（`build/make_release.py`）：`PwmVault-Setup-0.7.33.exe` + `payload.zip` 放同一文件夹，双击即装。

## 未发布

**仓库可移植性**
- 删除 77 个开发期临时脚本（`_*.py` 调试补丁、`flow_*.py` 手动流程、截图工具），公开仓库文件数 299 → 222
- 39 个 `tests_ui/test_*.py` 与 `tests/test_docids.py` 里的 `D:\PwmVault\repo` 全部改为按 `__file__` 定位仓库根，清空 `PYTHONPATH` 也能跑
- 全仓库扫除 `D:\PwmVault` 硬编码（含 `app/screen_io.py`、`app/screen_list.py` 的离屏入口默认输出路径，以及 4 处文档示例）
- 新增 `scripts/run-tests.ps1`：一条命令跑全部 61 个断言，自动切离屏、自动指定 Windows 字体目录，退出码反映结果
- `.gitignore` 增加 `shots/`（界面测试的截图产物）

**README 与截图**
- 三张界面截图重新渲染，演示库路径改为 `C:\PwmDemo\demo-data\vault.pvault`，不再露出本机用户名

**测试维护**
- `test_theme_names` / `test_btn_layer` 补上 `PwmVault` 到 `sys.path`（原先靠外部 `PYTHONPATH` 遮掩）
- `test_portable` 自建临时 `dist/PwmVault/` 并在结束时清理
- `test_btn_layer` 允许清单按当前代码更新：`screen_files.py:_paint_rows` 已合规可删，`screen_list.py:_paint_rows` 是托盘底色 + 空态文字属误报需保留

## 0.7.32 — 首次公开发布（2026-12-24）

只提供源码，不提供预编译安装包。

**桌面端**
- 锁屏、保险柜列表、详情卡、设置面板视觉重做（44 处改动点）
- 列表按站点分组、组内多身份；内凹托盘 + 分组凹槽
- 统一按钮层 `BtnLayer`：常态 / 悬停 / 按下 / 禁用四态，配点击闸门

**证件 OCR**
- 有效期限两位年补全（`2035` → `2035-05-20`），并按同月同日补另一端
- 号码语义闸门：身份证 / 护照 / 驾驶证按版式规则校验，被误认成符号的位用版式规则回补
- 照片长边压到 2400（原先 1600），保住「有效期限」那一行小字

**与 Agent 的接口**
- 回环 HTTP + 命名管道桥；Agent 拿到一次性票据（哪个身份、哪个窗口、60 秒内、只能用一次），票据里没有一个字符的密码
- 与 Mindreach 的联动契约 v2

**仓库**
- `requirements.txt` 补齐：PySide6 / argon2-cffi / cryptography，加八个 winrt 包（缺了只是证件拍照识别不可用）
- README 三联图；删掉「到 `release/` 下载安装包」的空承诺，改成零安装的 `密码本.html` 或 `pip install -r requirements.txt` 后 `python app\main.py`
