"""本机桥 + native messaging 端到端：真的起管道、真的走 4 字节帧。

用法（tests_ui 下，要 offscreen）：$env:QT_QPA_PLATFORM='offscreen'; python test_bridge.py
退出码 0 = 全部通过。
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

TMP = tempfile.mkdtemp(prefix="pwm-bridge-")
os.environ["LOCALAPPDATA"] = TMP          # 令牌只落临时目录，不碰真账号
# 本机可能正跑着真的密码保险柜，它占着默认管道名。测试换一条独立管道，
# 否则客户端会连到真实例（令牌在真实目录），拿回来的永远是 bad_token。
os.environ["PWM_BRIDGE_PIPE"] = "PwmVault-bridge-test-%d" % os.getpid()
os.environ["PWM_ALLOWED_ORIGIN"] = "chrome-extension://abcdefghijklmnop/"

from PySide6.QtWidgets import QApplication  # noqa: E402

import bridge  # noqa: E402
from pwm.vault import Vault  # noqa: E402

app = QApplication([])


def check(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(f"失败：{name}")


def pump(seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def run_client(code: str, frames: list[dict] | None = None, timeout=20):
    """客户端跑在子进程里，主线程继续 pump Qt 事件循环，否则管道应答永远送不出去。"""
    import threading

    env = dict(os.environ)
    env["PYTHONPATH"] = APP
    env["LOCALAPPDATA"] = TMP
    env["PYTHONIOENCODING"] = "utf-8"
    py = sys.executable
    if frames is None:
        args, inp = [py, "-c", code], None
    else:
        payload = b""
        for f in frames:
            data = json.dumps(f, ensure_ascii=False).encode("utf-8")
            payload += struct.pack("<I", len(data)) + data
        args, inp = [py, os.path.join(APP, "native_host.py")], payload

    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    box: dict = {}

    def _work():
        try:
            box["out"], box["err"] = proc.communicate(inp, timeout=timeout)
        except Exception as exc:                       # noqa: BLE001
            box["exc"] = exc
            proc.kill()

    t = threading.Thread(target=_work, daemon=True)
    t.start()
    end = time.monotonic() + timeout + 3
    while t.is_alive() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    t.join(1)
    if "exc" in box:
        raise SystemExit(f"子进程没回话：{box['exc']}\n{(box.get('err') or b'')[:600]!r}")

    class R:
        pass

    r = R()
    r.stdout = box.get("out") or b""
    r.stderr = box.get("err") or b""
    r.returncode = proc.returncode
    return r


def pipe_talk(req: dict, timeout=10.0) -> dict:
    """直接往管道里灌一行，读一行；读的活放线程，主线程继续 pump。"""
    import threading

    box: dict = {}

    def _work():
        try:
            path = "\\\\.\\pipe\\" + bridge.PIPE_NAME
            with open(path, "r+b", buffering=0) as pipe:
                pipe.write(json.dumps(req, ensure_ascii=False).encode("utf-8") + b"\n")
                raw = b""
                while b"\n" not in raw:
                    b = pipe.read(4096)
                    if not b:
                        break
                    raw += b
                box["raw"] = raw.split(b"\n", 1)[0]
        except Exception as exc:                       # noqa: BLE001
            box["exc"] = str(exc)

    t = threading.Thread(target=_work, daemon=True)
    t.start()
    end = time.monotonic() + timeout
    while t.is_alive() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    t.join(1)
    if "exc" in box:
        raise SystemExit(f"管道不通：{box['exc']}")
    return json.loads(box["raw"].decode("utf-8"))


def parse_frames(raw: bytes) -> list[dict]:
    out, i = [], 0
    while i + 4 <= len(raw):
        n = struct.unpack("<I", raw[i:i + 4])[0]
        i += 4
        out.append(json.loads(raw[i:i + n].decode("utf-8")))
        i += n
    return out


# ---------------------------------------------------------------- 建库
v = Vault(os.path.join(TMP, "v.pvault"))
v.create("master-pw")
for tid, title, url, acc, pwd, totp in [
    ("a1", "知乎", "https://www.zhihu.com/signin", "me@x.com", "PW-ZHIHU", ""),
    ("a2", "知乎备用", "https://zhihu.com/login", "alt@x.com", "PW-ZHIHU2", "otpauth://x"),
    ("a3", "微博", "https://weibo.com", "me@x.com", "PW-WEIBO", ""),
]:
    v.upsert({"id": tid, "title": title, "template": "login", "url": url, "account": acc,
              "password": pwd, "totp": totp, "notes": "备注第一行\n第二行", "history": [],
              "createdAt": "2026-01-01T00:00:00+08:00", "updatedAt": "2026-01-01T00:00:00+08:00"})

print("\n[0 令牌]")
tok = bridge.ensure_token()
check("令牌 ≥ 64 字符", len(tok) >= 64, len(tok))
check("令牌文件落在临时 LOCALAPPDATA", os.path.exists(bridge.token_path()), bridge.token_path())
check("再调一次是同一个（不重发）", bridge.ensure_token() == tok)

srv = bridge.make_server(v, parent=app)
check("管道监听起来了", srv.ok)

print("\n[1 库没解锁：一律 locked，不吐密码]")
v.lock()
p = run_client("import bridge,json;print(json.dumps(bridge.talk({'op':'match','host':'zhihu.com'})))")
pump(0.2)
res = json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])
check("ok=False", res.get("ok") is False, res)
check("错误就是 locked", res.get("error") == "locked", res)
check("没带出任何条目", "items" not in res or not res.get("items"), res)

print("\n[2 解锁后按站点匹配]")
v.unlock("master-pw")
p = run_client("import bridge,json;print(json.dumps(bridge.talk({'op':'match','host':'www.zhihu.com'})))")
pump(0.2)
res = json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])
check("ok=True", res.get("ok") is True, res)
items = res.get("items") or []
check("知乎命中 2 条", len(items) == 2, [i["title"] for i in items])
check("第一条是主域精确命中（知乎）", items and items[0]["title"] == "知乎", items[0]["title"] if items else None)
check("带了密码（自己站点就该填）", items and items[0]["password"] == "PW-ZHIHU")
check("带了 TOTP 标志", bool(items[1]["totp"]) is True, items[1])
check("备注只回首行/截断", "\n" not in (items[0].get("note") or ""), items[0].get("note"))
check("不回 history 字段", "history" not in items[0], list(items[0]))

print("\n[3 别的站点不串]")
p = run_client("import bridge,json;print(json.dumps(bridge.talk({'op':'match','host':'example.org'})))")
pump(0.2)
res = json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])
check("example.org 命中 0 条", res.get("ok") is True and res.get("items") == [], res)

print("\n[4 令牌错：拒绝，且不泄露条目]")
res = pipe_talk({"op": "match", "host": "zhihu.com", "token": "0" * 64})
check("坏令牌被拒", res.get("ok") is False and res.get("error") == "bad_token", res)

print("\n[5 native messaging 整链：4 字节帧进 → 4 字节帧出]")
p = run_client("", frames=[{"request": {"op": "match", "host": "weibo.com"}}])
pump(0.2)
frames = parse_frames(p.stdout)
check("回了一帧", len(frames) == 1, frames)
check("帧里是微博", frames and (frames[0].get("items") or [{}])[0].get("title") == "微博", frames)
check("还带了协议版本 v=1", frames and frames[0].get("v") == 1, frames)

print("\n[6 帧乱码不炸通道]")
p = run_client("", frames=[{"request": {"op": "nope"}}, {"request": {"op": "ping"}}])
pump(0.2)
frames = parse_frames(p.stdout)
check("两帧都有回", len(frames) == 2, frames)
check("第一个 op 不认", frames[0].get("ok") is False and frames[0].get("error") == "bad_op", frames[0])
check("第二个 ping 正常、且报已解锁", frames[1].get("ok") is True and frames[1].get("unlocked") is True, frames[1])

print("\n[7 主程序没在跑：native host 给人话，不挂死]")
srv.stop()
pump(0.3)
p = run_client("", frames=[{"request": {"op": "match", "host": "zhihu.com"}}])
frames = parse_frames(p.stdout)
check("回了 app_not_running", frames and frames[0].get("error") == "app_not_running", frames)

print("\n[8 审计里留下了 fill 记录]")
audit = [e for e in (v.data.get("audit") or []) if e.get("kind") == "fill"]
check("有 fill 审计", len(audit) >= 1, len(audit))

print("\n全部通过（临时目录 %s，可删）" % TMP)
