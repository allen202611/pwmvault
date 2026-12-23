"""命令行外壳：给任何"只能跑命令"的 Agent / 脚本用。

    PwmVault.exe --agent status
    PwmVault.exe --agent search qq
    PwmVault.exe --agent get qq --account 218901570@qq.com
    PwmVault.exe --agent otp github

输出恒为一行 JSON（机器读），失败也走 JSON，方便调用方判断。
"""
from __future__ import annotations

import json
import sys

from . import agentserve
from .mcp_server import _post
from .service import default_home

USAGE = """用法：
  PwmVault.exe --agent status
  PwmVault.exe --agent search <关键词>
  PwmVault.exe --agent get <站点> [--account <账号>] [--no-otp]
  PwmVault.exe --agent otp <站点> [--account <账号>]
"""


def run(argv: list[str], home: str | None = None, client: str = "cli") -> int:
    home = home or default_home()
    args = [a for a in argv]
    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE.strip())
        return 0
    action = args[0].lower()
    rest = args[1:]
    account = ""
    with_otp = True
    words: list[str] = []
    i = 0
    while i < len(rest):
        item = rest[i]
        if item in ("--account", "-a") and i + 1 < len(rest):
            account = rest[i + 1]
            i += 2
            continue
        if item == "--no-otp":
            with_otp = False
            i += 1
            continue
        if item.startswith("--account="):
            account = item.split("=", 1)[1]
            i += 1
            continue
        if item == "--home" and i + 1 < len(rest):
            home = rest[i + 1]
            i += 2
            continue
        words.append(item)
        i += 1
    query = " ".join(words).strip()

    if action == "status":
        out = _post(home, "/agent/status", {}, client)
    elif action == "search":
        out = _post(home, "/agent/search", {"query": query, "limit": 20}, client)
    elif action == "get":
        if not query:
            out = {"ok": False, "error": "要给站点名，例如 --agent get qq"}
        else:
            out = _post(home, "/agent/get",
                        {"site": query, "account": account, "withOtp": with_otp}, client)
    elif action == "otp":
        if not query:
            out = {"ok": False, "error": "要给站点名，例如 --agent otp qq"}
        else:
            out = _post(home, "/agent/otp", {"site": query, "account": account}, client)
    else:
        out = {"ok": False, "error": f"不认识的动作：{action}", "usage": USAGE.strip()}

    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    return run(list(argv if argv is not None else sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
