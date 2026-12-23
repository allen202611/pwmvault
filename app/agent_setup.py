"""一键接入 AI 客户端。

用户只按一颗按钮，这里替他做完四件事：
1. 发一个本机 token（外面拿不到它，调不动保险柜）
2. 认出这台机器上装了哪些 MCP 客户端，把 `PwmVault.exe --mcp` 写进它们的配置
3. 把这几个客户端登记成"已授权"（明文密码仍要单独开关，不给默认放开）
4. 落一份说明文件，讲清 MCP / HTTP / 命令行三条路怎么用

改别人的配置文件前一律先备份成 .bak-pwm，改坏了还能自己捞回来。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from typing import Optional

SERVER_KEY = "pwm-vault"


def _exe_path() -> str:
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "PwmVault.exe")


def _appdata() -> str:
    return os.environ.get("APPDATA") or os.path.expanduser("~")


def _localappdata() -> str:
    return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def _userprofile() -> str:
    return os.environ.get("USERPROFILE") or os.path.expanduser("~")


def candidates() -> list[dict]:
    """已知的 MCP 客户端配置位置。只认结构稳定的（{mcpServers:{...}} 或裸 map）。"""
    up = _userprofile()
    appdata = _appdata()
    return [
        {
            "name": "Claude Desktop",
            "path": os.path.join(appdata, "Claude", "claude_desktop_config.json"),
            "root": "mcpServers",
            "style": "object",
        },
        {
            "name": "Cursor",
            "path": os.path.join(up, ".cursor", "mcp.json"),
            "root": "mcpServers",
            "style": "object",
        },
        {
            "name": "Windsurf",
            "path": os.path.join(up, ".codeium", "windsurf", "mcp_config.json"),
            "root": "mcpServers",
            "style": "object",
        },
        {
            "name": "Cline",
            "path": os.path.join(appdata, "Code", "User", "globalStorage",
                                 "saoudrizwan.claude-dev", "settings",
                                 "cline_mcp_settings.json"),
            "root": "mcpServers",
            "style": "object",
            "extra": {"disabled": False, "autoApprove": []},
        },
        {
            "name": "Roo Code",
            "path": os.path.join(appdata, "Code", "User", "globalStorage",
                                 "rooveterinaryinc.roo-cline", "settings",
                                 "mcp_settings.json"),
            "root": "mcpServers",
            "style": "object",
            "extra": {"disabled": False, "autoApprove": []},
        },
        {
            "name": "VS Code",
            "path": os.path.join(appdata, "Code", "User", "mcp.json"),
            "root": "servers",
            "style": "object",
            "extra": {"type": "stdio"},
        },
    ]


def _read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: str, data: dict) -> None:
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".pwm-tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _backup(path: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = f"{path}.bak-pwm-{stamp}"
    try:
        shutil.copy2(path, target)
        return target
    except OSError:
        return ""


def install_one(item: dict, exe: str) -> dict:
    path = item["path"]
    if not os.path.exists(path):
        return {"name": item["name"], "state": "absent", "path": path}
    data = _read_json(path)
    root_key = item.get("root") or "mcpServers"
    section = data.get(root_key)
    if not isinstance(section, dict):
        section = {}
    entry = {"command": exe, "args": ["--mcp"]}
    entry.update(item.get("extra") or {})
    if section.get(SERVER_KEY) == entry:
        return {"name": item["name"], "state": "already", "path": path}
    backup = _backup(path)
    section[SERVER_KEY] = entry
    data[root_key] = section
    try:
        _write_json(path, data)
    except OSError as exc:
        return {"name": item["name"], "state": "error", "path": path,
                "detail": str(exc)[:160]}
    return {"name": item["name"], "state": "written", "path": path,
            "backup": backup}


def doc_text(port: int, token: str) -> str:
    return f"""密码保险柜 · 给 AI / Agent 的接入说明
生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M")}

三条路都能用，接口和权限完全一样。任选其一，不用全开。

────────────────────────────────────────────
一、MCP（Cursor / Claude Desktop / Cline / Windsurf / Cherry Studio 等）
────────────────────────────────────────────
在客户端的 MCP 配置里加：

  "{SERVER_KEY}": {{
    "command": "{_exe_path()}",
    "args": ["--mcp"]
  }}

（设置页的「一键接入 AI 客户端」已经替常见客户端写好了这一段。）

能用到的工具：
  vault_search  查站点和账号（不含密码）
  vault_get     取账号密码（需在保险柜里打开「允许读密码」）
  vault_otp     取 6 位动态验证码
  vault_status  看保险柜状态

────────────────────────────────────────────
二、HTTP（Dify / n8n / 自写程序 / 网页后端）
────────────────────────────────────────────
端口：127.0.0.1:{port}
请求头：X-Pwm-Token: {token}
         X-Pwm-Client: 你的程序名
方式：POST，body 为 JSON

  /agent/status   {{}}
  /agent/search   {{"query": "qq", "limit": 12}}
  /agent/get      {{"site": "qq", "account": "", "withOtp": true}}
  /agent/otp      {{"site": "qq"}}

例（PowerShell）：
  Invoke-RestMethod -Method Post -Uri http://127.0.0.1:{port}/agent/search `
    -Headers @{{"X-Pwm-Token"="<上面的 token>";"X-Pwm-Client"="my-agent"}} `
    -ContentType "application/json" -Body '{{"query":"qq"}}'

────────────────────────────────────────────
三、命令行（任何能跑命令的 Agent / 脚本 / 定时任务）
────────────────────────────────────────────
  PwmVault.exe --agent status
  PwmVault.exe --agent search qq
  PwmVault.exe --agent get qq --account 你的账号
  PwmVault.exe --agent otp github

输出恒为一行 JSON，失败也是 JSON（看 ok 字段）。

────────────────────────────────────────────
返回字段要点
────────────────────────────────────────────
· search 的每条里有 url（你自己存的网址）和 loginUrl（更贴的登录页）。
  两个都有时优先用 loginUrl：老条目常把主页当成网址（例如「QQ邮箱」存的是
  im.qq.com，loginUrl 会给出 mail.qq.com）。loginUrl 只是建议，不改你库里的数据。
· get 返回 password / otp / url / hosts；没开「允许读密码」时返回 denied 和怎么开。

────────────────────────────────────────────
安全说明
────────────────────────────────────────────
· 总开关在 设置 → 四、给 AI 用；关掉后三条路一起失效。
· 第一次有程序来调用时，保险柜会弹一次授权框（允许一次 / 允许并记住 / 拒绝）。
· 读明文密码要单独打开「允许读密码」，而且是逐客户端授权。
· 每次调用都进审计：谁、哪个站、给了什么级别，密码本身不记。
· 保险柜锁着的时候一律拒绝，不会替你解锁。
"""


def setup(home: str, exe: Optional[str] = None) -> dict:
    """总入口：发 token -> 写客户端配置 -> 记授权 -> 落说明。"""
    from pwm import agentserve

    cfg = agentserve.ensure_token(home)
    exe = exe or _exe_path()
    results = []
    for item in candidates():
        results.append(install_one(item, exe))

    written = [r["name"] for r in results if r["state"] in ("written", "already")]
    # 用户亲手点了这颗按钮 = 授权这些客户端可用（明文仍看 allowPlain）
    for name in written:
        agentserve.trust_client(home, name, allow_plain=bool(cfg.get("allowPlain")))
    cfg = agentserve.load_cfg(home)

    doc_path = os.path.join(home, "AI-接入说明.txt")
    try:
        with open(doc_path, "w", encoding="utf-8") as fh:
            fh.write(doc_text(int(cfg.get("port") or 0), str(cfg.get("token") or "")))
    except OSError:
        doc_path = ""

    return {
        "ok": True,
        "exe": exe,
        "clients": results,
        "written": written,
        "doc": doc_path,
        "port": int(cfg.get("port") or 0),
    }
