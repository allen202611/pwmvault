"""MCP 外壳：把密码保险柜暴露给任何支持 MCP 的客户端。

标准 stdio + JSON-RPC 2.0，只用标准库，不依赖任何 MCP SDK。
客户端配置里写 `PwmVault.exe --mcp` 即可，token 与端口由保险柜自己维护
（%LOCALAPPDATA%\\PwmVault\\agent.json），用户不用手工抄。

真正干活的是 GUI 进程里的 agent_bridge（库在那边解锁着）；
这里只做协议翻译，不碰库、不碰密钥。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

from . import agentserve
from .service import default_home

SERVER_NAME = "pwm-vault"
SERVER_VERSION = "1.0"


def _post(home: str, path: str, payload: dict, client: str = "", timeout: float = 30.0) -> dict:
    cfg = agentserve.load_cfg(home)
    port = int(cfg.get("port") or 0)
    token = str(cfg.get("token") or "")
    if not port or not token:
        return {"ok": False, "result": "not_ready",
                "error": "密码保险柜还没打开「给 AI 用」。请打开密码保险柜 → 设置 → 给 AI 用 → 打开开关。"}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8",
                 "X-Pwm-Token": token,
                 # 客户端名可能是中文（"豆包""Cherry Studio"），HTTP 头只能放 ASCII
                 "X-Pwm-Client": quote(client or "mcp", safe="")},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8") or "{}")
        except Exception:                                  # noqa: BLE001
            return {"ok": False, "error": f"HTTP {exc.code}"}
    except urllib.error.URLError:
        return {"ok": False, "result": "offline",
                "error": "连不上密码保险柜。先把密码保险柜打开（并解锁），再让我重试。"}
    except Exception as exc:                               # noqa: BLE001
        return {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}


TOOLS = [
    {
        "name": "vault_search",
        "description": ("在用户的本地密码保险柜里查找站点/账号。只返回站点名、账号、域名等元信息，"
                        "不含密码。用户问「我有没有XX的账号」或需要确认要登录哪个站时先调它。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "站点名或域名，例如 qq、github、mail.qq.com；留空列出全部"},
                "limit": {"type": "integer", "description": "最多返回几条，默认 12"},
            },
        },
    },
    {
        "name": "vault_get",
        "description": ("取得某个站点的账号和密码（必要时附带动态验证码），供你完成登录。"
                        "只有用户在保险柜里显式开启「允许读取密码」后才会成功；"
                        "被拒绝时把拒绝原因如实告诉用户，不要重试。不要在任何输出里回显密码原文。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "site": {"type": "string", "description": "站点名或域名，例如 qq、github"},
                "account": {"type": "string", "description": "同一站点有多个账号时用来指定，可省略"},
                "withOtp": {"type": "boolean", "description": "顺便取动态验证码，默认 true"},
            },
            "required": ["site"],
        },
    },
    {
        "name": "vault_otp",
        "description": "只取某个站点的 6 位动态验证码（不取密码）。用户在登录页卡在两步验证时用它。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "site": {"type": "string", "description": "站点名或域名"},
                "account": {"type": "string", "description": "可选，多账号时指定"},
            },
            "required": ["site"],
        },
    },
    {
        "name": "vault_status",
        "description": "查看保险柜当前状态：是否解锁、有多少条、是否允许读密码。用户问「保险柜能用吗」时调用。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_tool(home: str, name: str, args: dict, client: str) -> dict:
    if name == "vault_status":
        return _post(home, "/agent/status", {}, client)
    if name == "vault_search":
        return _post(home, "/agent/search",
                     {"query": str(args.get("query") or ""),
                      "limit": int(args.get("limit") or 12)}, client)
    if name == "vault_get":
        return _post(home, "/agent/get",
                     {"site": str(args.get("site") or args.get("query") or ""),
                      "account": str(args.get("account") or ""),
                      "withOtp": bool(args.get("withOtp", True))}, client)
    if name == "vault_otp":
        return _post(home, "/agent/otp",
                     {"site": str(args.get("site") or args.get("query") or ""),
                      "account": str(args.get("account") or "")}, client)
    return {"ok": False, "error": f"没有这个工具：{name}"}


def _tool_result(payload: dict) -> dict:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}],
            "isError": not bool(payload.get("ok"))}


def handle(home: str, message: dict, ctx: dict) -> dict | None:
    """处理一条 JSON-RPC 消息。返回 None 表示这是通知，不需要回复。"""
    method = str(message.get("method") or "")
    msg_id = message.get("id")

    if method == "initialize":
        info = (message.get("params") or {}).get("clientInfo") or {}
        name = str(info.get("name") or "").strip()
        if name:
            ctx["client"] = name[:60]
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": ("这是用户的本地密码保险柜。用 vault_search 找站点、vault_get 取账号密码、"
                             "vault_otp 取动态码。密码属于用户隐私：不要复述、不要写进文件、"
                             "只在需要完成登录时使用。"),
        }}

    if method in ("notifications/initialized", "initialized"):
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        params = message.get("params") or {}
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            args = {}
        payload = _call_tool(home, name, args, ctx.get("client") or "")
        return {"jsonrpc": "2.0", "id": msg_id, "result": _tool_result(payload)}

    if method in ("resources/list", "prompts/list"):
        key = "resources" if method.startswith("resources") else "prompts"
        return {"jsonrpc": "2.0", "id": msg_id, "result": {key: []}}

    if msg_id is None:
        return None
    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}}


def _force_utf8() -> None:
    """stdio 上的 JSON-RPC 必须是 UTF-8。

    打包成 exe 后 Windows 会把管道按系统页（cp936）解码，中文工具描述到客户端
    就变成乱码。这里三个流都强制成 UTF-8，且对非 UTF-8 输入用 replace 兜底，
    绝不让一条解码异常把整个会话打断。
    """
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:                                  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    home = default_home()
    for arg in (argv if argv is not None else sys.argv[1:]):
        if arg.startswith("--home="):
            home = arg.split("=", 1)[1]
    # stdout 只能跑协议，任何调试输出都赶去 stderr
    ctx: dict = {"client": ""}
    stdin = sys.stdin
    stdout = sys.stdout
    while True:
        line = stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32700, "message": "Parse error"}}) + "\n")
            stdout.flush()
            continue
        try:
            reply = handle(home, message, ctx)
        except Exception as exc:                           # noqa: BLE001
            print(f"pwm-mcp error: {exc!r}", file=sys.stderr)
            reply = {"jsonrpc": "2.0", "id": message.get("id"),
                     "error": {"code": -32603, "message": "Internal error"}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
