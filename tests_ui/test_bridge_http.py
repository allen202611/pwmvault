"""回环 HTTP 桥（bridge_http）口径与安全边界。

不起 Qt、不碰真账号：只绑回环、只打临时端口，退出码 0 = 全过。
用法（tests_ui 下）：$env:QT_QPA_PLATFORM='offscreen'; python test_bridge_http.py
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

import bridge  # noqa: E402
import bridge_http  # noqa: E402
from extinfo import EXT_ID  # noqa: E402

ORIGIN = f"chrome-extension://{EXT_ID}"
HEAD = {"X-PwmVault-Bridge": "1"}
PASSED = []


def check(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(f"失败：{name}")
    PASSED.append(name)


class FakeVault:
    def __init__(self):
        self.locked = False
        self.audits = []
        self._items = [
            {"id": "e1", "title": "GitHub", "account": "me@x.com", "password": "S3cret!",
             "notes": "工作号\n备用答案这一行不该进浏览器", "totp": "JBSWY3DPEHPK3PXP",
             "url": "https://github.com/login", "history": [{"old": "x"}]},
            {"id": "e2", "title": "GitHub 备用", "account": "alt@x.com", "password": "Other1!",
             "notes": "", "totp": "", "url": "https://www.github.com/", "history": []},
        ]

    @property
    def unlocked(self):
        return not self.locked

    def entries(self):
        return self._items

    def audit(self, action, target="", result=""):
        self.audits.append((action, target, result))


def call(port, method, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, headers=headers or {})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        return resp.status, json.loads(raw or b"{}")
    except Exception:
        return resp.status, {}


def main() -> int:
    vault = FakeVault()
    srv = bridge_http.HttpBridge(vault, quiet=True, use_qt=False)
    port = srv.start()
    check("端口落在回环", srv.running and port in bridge_http.DEFAULT_PORTS, f"port={port}")

    # ---- 连通 ----
    code, data = call(port, "GET", "/ping", {"Origin": ORIGIN})
    check("ping 200", code == 200 and data.get("app") == "pwm", str(data))
    check("ping 报桥版本", data.get("bridge") == 2)
    check("ping 不泄露库内容", "items" not in data and "ents" not in data)

    # ---- 来源 ----
    # Chromium 扩展走 host_permissions 直连时实测不带 Origin，也不走预检；
    # 所以空 Origin 放行，但真正能取到密码的 /match 仍强制要求标记头。
    check("空 Origin 放行 ping", call(port, "GET", "/ping")[0] == 200)
    check("空 Origin 仍要标记头", call(port, "GET", "/match?host=github.com")[0] == 400)
    check("空 Origin 带标记头可用",
          call(port, "GET", "/match?host=github.com", dict(HEAD))[0] == 200)
    check("外站 Origin 拒绝",
          call(port, "GET", "/ping", {"Origin": "https://evil.example"})[0] == 403)
    check("别的扩展 ID 拒绝",
          call(port, "GET", "/ping",
               {"Origin": "chrome-extension://" + "a" * 32})[0] == 403)
    check("伪造 Host 拒绝",
          call(port, "GET", "/ping", {"Origin": ORIGIN, "Host": "evil.example"})[0] == 403)

    # ---- 标记头 ----
    code, data = call(port, "GET", "/match?host=github.com", {"Origin": ORIGIN})
    check("缺标记头拒绝", code == 400 and data.get("error") == "missing_header", str(data))

    # ---- 匹配口径 ----
    code, data = call(port, "GET", "/match?host=github.com", {"Origin": ORIGIN, **HEAD})
    check("/match 200", code == 200 and data.get("ok") is True, str(data))
    items = data.get("items") or []
    check("主域名命中两条", len(items) == 2, str(len(items)))
    first = items[0] if items else {}
    check("字段齐全", {"id", "title", "account", "password", "note", "totp", "url"}
          <= set(first.keys()), str(sorted(first.keys())))
    check("备注只回首行", first.get("note") == "工作号", str(first.get("note")))
    check("不回 history", "history" not in first)
    code, data = call(port, "GET", "/match?host=www.github.com", {"Origin": ORIGIN, **HEAD})
    check("www. 归一", len(data.get("items") or []) == 2)
    code, data = call(port, "GET", "/match?host=nowhere.test", {"Origin": ORIGIN, **HEAD})
    check("无命中回空", code == 200 and data.get("items") == [])
    check("写了审计", ("fill", "github.com", "ok") in vault.audits, str(vault.audits[:3]))
    check("空 host 参数拒绝",
          call(port, "GET", "/match?host=", {"Origin": ORIGIN, **HEAD})[0] == 400)

    # ---- 锁库 ----
    vault.locked = True
    vault.audits.clear()
    code, data = call(port, "GET", "/match?host=github.com", {"Origin": ORIGIN, **HEAD})
    check("锁库 423", code == 423 and data.get("error") == "locked", str(data))
    check("锁库不写审计", vault.audits == [], str(vault.audits))
    code, data = call(port, "GET", "/ping", {"Origin": ORIGIN})
    check("锁库时 ping 仍可答", code == 200 and data.get("unlocked") is False, str(data))
    vault.locked = False

    # ---- 预检 / 写 ----
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("OPTIONS", "/match", headers={"Origin": ORIGIN})
    resp = conn.getresponse()
    resp.read()
    check("预检 204", resp.status == 204)
    check("预检回 ACAO", resp.getheader("Access-Control-Allow-Origin") == ORIGIN)
    check("预检允许标记头",
          "X-PwmVault-Bridge" in (resp.getheader("Access-Control-Allow-Headers") or ""))
    conn.close()
    check("POST 一律 405", call(port, "POST", "/match", {"Origin": ORIGIN, **HEAD})[0] == 405)
    check("未知路径 404", call(port, "GET", "/nope", {"Origin": ORIGIN, **HEAD})[0] == 404)

    # ---- 与原生消息口径一致 ----
    native = bridge.handle(vault, {"op": "match", "host": "github.com"})
    _c, http_res = call(port, "GET", "/match?host=github.com", {"Origin": ORIGIN, **HEAD})
    check("两条通道字段一致",
          set(native["items"][0].keys()) == set(http_res["items"][0].keys()),
          f"{sorted(native['items'][0].keys())}")

    # ---- 限流 ----
    codes = [call(port, "GET", "/ping", {"Origin": ORIGIN})[0] for _ in range(40)]
    check("限流生效", 429 in codes, f"{codes.count(429)}/40 被拒")

    srv.stop()
    check("stop 后端口释放", not srv.running)

    # ---- 端口回退 ----
    taken = 47892
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", taken))
    sock.listen(1)
    try:
        b2 = bridge_http.HttpBridge(vault, ports=(taken, taken + 1), quiet=True, use_qt=False)
        p2 = b2.start()
        check("端口占用自动回退", p2 == taken + 1, f"{taken} 被占 → {p2}")
        check("回退端口可用", call(p2, "GET", "/ping", {"Origin": ORIGIN})[0] == 200)
        b2.stop()
    finally:
        sock.close()

    print(f"\n全过：{len(PASSED)} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
