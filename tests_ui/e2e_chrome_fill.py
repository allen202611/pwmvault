"""真机 Chrome 验收用的「被测端」：临时库 + 测试登录页 + 回环 HTTP 桥。

它不启 Qt 界面，只把「桥 → 扩展 → 页面填充」这条链路单独拎出来验；
界面部分由其它 test_*.py 覆盖。

用法：python e2e_chrome_fill.py --serve
    起来后打印端口，并写 ready.txt；删掉 ready.txt 或 5 分钟无操作就退。
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

WORK = os.path.join(tempfile.gettempdir(), "pwm-chrome-e2e")
os.makedirs(WORK, exist_ok=True)
os.environ.setdefault("LOCALAPPDATA", WORK)     # 令牌/审计只落临时目录

from pwm.vault import Vault  # noqa: E402

MASTER = "chrome-test-1234"
ACCOUNT = "demo@user.test"
PASSWORD = "Pa55-Test!"
PAGE_PORT = 8799

LOGIN_HTML = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>测试登录页</title>
<style>
 body{background:#14161A;color:#E6E8EC;font:15px/1.6 "Microsoft YaHei UI",sans-serif;margin:0}
 .wrap{width:420px;margin:96px auto}
 h1{font-size:20px;font-weight:600;margin:0 0 24px}
 label{display:block;color:#8C949E;font-size:12px;margin:16px 0 6px}
 input{width:100%;box-sizing:border-box;background:#1E2126;border:1px solid #3A4048;
   border-radius:3px;color:#E6E8EC;padding:10px 12px;font-size:15px}
 #mirror{margin-top:24px;padding:12px;border:1px solid #3A4048;border-radius:3px;
   color:#4DFFA6;font:12px/1.8 Consolas,monospace;white-space:pre-wrap;min-height:44px}
</style></head><body><div class="wrap">
<h1>测试登录页（本地）</h1>
<form onsubmit="return false">
 <label>账号</label><input id="user" type="text" autocomplete="off">
 <label>密码</label><input id="pass" type="password" autocomplete="off">
</form>
<div id="mirror">（填进来后这里会显示明文，用来截图验证）</div>
<script>
 const u=document.getElementById('user'), p=document.getElementById('pass'),
       m=document.getElementById('mirror');
 function show(){m.textContent='user = '+u.value+'\\npass = '+p.value;}
 u.addEventListener('input',show); p.addEventListener('change',show);
 u.addEventListener('change',show); p.addEventListener('input',show);
</script></div></body></html>
"""


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = LOGIN_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def build_vault() -> Vault:
    path = os.path.join(WORK, "vault.pvault")
    if os.path.exists(path):
        os.remove(path)
    v = Vault(path)
    v.create(MASTER)
    now = "2026-12-22T00:00:00+08:00"
    v.data["entries"].append({
        "id": uuid.uuid4().hex[:12],
        "title": "本地测试站",
        "template": "login",
        "account": ACCOUNT,
        "password": PASSWORD,
        "totp": "",
        "url": f"http://127.0.0.1:{PAGE_PORT}/login",
        "targets": [{"type": "domain", "value": "127.0.0.1"}],
        "excludes": [], "fields": [], "tags": [], "notes": "验收用，别删",
        "fav": False, "expiresAt": "",
        "createdAt": now, "updatedAt": now, "lastUsedAt": None,
        "deletedAt": None, "history": [], "fillPolicy": "auto", "lastFill": None,
    })
    v.data["entries"].append({
        "id": uuid.uuid4().hex[:12],
        "title": "本地测试站 · 备用号",
        "template": "login",
        "account": "backup@user.test",
        "password": "Backup#2026",
        "totp": "", "url": f"http://127.0.0.1:{PAGE_PORT}/login",
        "targets": [{"type": "domain", "value": "127.0.0.1"}],
        "excludes": [], "fields": [], "tags": [], "notes": "", "fav": False,
        "expiresAt": "", "createdAt": now, "updatedAt": now, "lastUsedAt": None,
        "deletedAt": None, "history": [], "fillPolicy": "auto", "lastFill": None,
    })
    v.save()
    v.unlock(MASTER)
    assert v.unlocked
    return v


def serve() -> int:
    vault = build_vault()
    import bridge_http

    br = bridge_http.HttpBridge(vault, quiet=True, use_qt=False)
    port = br.start()

    page = ThreadingHTTPServer(("127.0.0.1", PAGE_PORT), Page)
    threading.Thread(target=page.serve_forever, daemon=True).start()

    ready = os.path.join(WORK, "ready.txt")
    with open(ready, "w", encoding="utf-8") as fh:
        fh.write(f"bridge={port}\npage=http://127.0.0.1:{PAGE_PORT}/login\n")
    print(f"bridge 127.0.0.1:{port}", flush=True)
    print(f"page   http://127.0.0.1:{PAGE_PORT}/login", flush=True)
    print(f"ready  {ready}", flush=True)

    deadline = time.time() + 2700       # 45 分钟：留够人工点扩展的时间
    while time.time() < deadline:
        if not os.path.exists(ready):
            break
        time.sleep(0.5)
    br.stop()
    page.shutdown()
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true")
    ns = ap.parse_args()
    raise SystemExit(serve() if ns.serve else 1)
