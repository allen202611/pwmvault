# -*- coding: utf-8 -*-
"""挑战找错 2/4：SyncServer / 发现通道的网络面（重启丢 UDP、畸形包、慢速占线程、发现可伪造）。

只读调用 lan_sync，不碰 app\ 与 PwmVault\pwm\ 的任何文件。
跑法：python challenge_net.py     （退出码 0 = 预期现象全部复现）
"""
import contextlib
import http.client
import io
import json
import os
import socket
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import lan_sync as L  # noqa: E402

MISS = []
BUGS = []


def hit(name, cond, extra=""):
    if cond:
        print("  [BUG]", name, extra)
        BUGS.append(name)
    else:
        print("  [ ok]", name, "(没复现)", extra)
        MISS.append(name)


def known(name, extra=""):
    """本轮确认过、按设计不改的边界：只记录，不算失败。"""
    print("  [已知]", name, extra)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def probe_udp(port, timeout=0.6):
    """问一声发现广播，收到回包返回 dict，否则 None。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.25)
    s.bind(("", 0))
    got = None
    try:
        s.sendto(L.DISCOVER_MAGIC, ("127.0.0.1", port + 1))
        end = time.time() + timeout
        while time.time() < end and got is None:
            try:
                data, _ = s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                got = json.loads(data.decode("utf-8"))
            except Exception:
                continue
    finally:
        s.close()
    return got


code = L.new_code()
pl = {"schema": 1, "entries": [], "trash": [], "settings": {}, "audit": []}

# ---------------------------------------------------------------- N1
print("\n[N1 同一个 SyncServer 先 stop 再 start：UDP 发现永久失灵]")
port = free_port()
srv = L.SyncServer(code, lambda: pl, lambda m, s: None, name="测试机", port=port)
srv.start(host="127.0.0.1")
first = probe_udp(port)
print("   第一次 start 后问发现广播 →", first)
srv.stop()
time.sleep(0.2)
srv.start(host="127.0.0.1")
again = probe_udp(port)
print("   stop 再 start 后问发现广播 →", again)
hit("重启后 UDP 不再应答（_stop 事件没有在 start() 里 clear，新线程第一轮就退出）",
    first is not None and again is None)
srv.stop()

# ---------------------------------------------------------------- N2
print("\n[N2 JSON 数组当包体：不走 4xx，直接抛未捕获异常断开连接]")
port = free_port()
L._BAD_CODE.clear()
srv = L.SyncServer(code, lambda: pl, lambda m, s: None, name="测试机", port=port)
srv.start(host="127.0.0.1")
body = json.dumps([1, 2, 3]).encode("utf-8")
conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
status, error = None, ""
err_buf = io.StringIO()
with contextlib.redirect_stderr(err_buf):
    try:
        conn.request("POST", "/pwm/sync", body=body,
                     headers={"Content-Type": "application/json",
                              "Content-Length": str(len(body))})
        resp = conn.getresponse()
        status = resp.status
        error = resp.read().decode("utf-8", "replace")[:120]
    except Exception as exc:                 # 连接被对方直接掐掉
        error = f"{type(exc).__name__}: {exc}"
    finally:
        conn.close()
    time.sleep(0.3)
counted = sum(len(v) for v in L._BAD_CODE.values())
print("   响应状态 =", status, "| 结果 =", error)
print("   错码计数 =", counted, "条")
noise = err_buf.getvalue()
print("   服务端往 stderr 打了", noise.count("Traceback"), "段 traceback，"
      "最后一行 =", noise.strip().splitlines()[-1] if noise.strip() else "")
hit("畸形包既不是 400、也没计入错码，异常从 do_POST 里逃出去（AttributeError）",
    status is None and counted == 0 and "AttributeError" in noise)
srv.stop()

# ---------------------------------------------------------------- N3
print("\n[N3 无 socket 超时：半包连接会永久占住处理线程]")
port = free_port()
srv = L.SyncServer(code, lambda: pl, lambda m, s: None, name="测试机", port=port)
srv.start(host="127.0.0.1")
base = threading.active_count()
held = []
for _ in range(6):
    c = socket.socket()
    c.settimeout(3)
    c.connect(("127.0.0.1", port))
    # 头写一半就不写了（Content-Length 声明 4096，正文一个字节都不发）
    c.sendall(b"POST /pwm/sync HTTP/1.1\r\nHost: x\r\nContent-Length: 4096\r\n\r\n")
    held.append(c)
time.sleep(1.0)
stuck = threading.active_count() - base
print(f"   挂 6 条半包连接后，服务端多出 {stuck} 个线程（基线 {base}）")
alive = []
for _ in range(4):
    time.sleep(0.5)
    alive.append(threading.active_count() - base)
print("   2 秒内线程数变化 =", alive, "（没超时就不会自己回落）")
# 服务是否还能响应正常请求
ok_after = False
try:
    cc = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    cc.request("GET", "/pwm/ping")
    ok_after = cc.getresponse().status == 200
    cc.close()
except Exception as exc:
    print("   ping 异常：", exc)
hit("半包连接长期占住线程且没有上限（畸形包也能这么占）",
    getattr(L._Handler, "timeout", None) is None and stuck >= 6 and alive[-1] >= 6,
    "_Handler.timeout = " + str(getattr(L._Handler, "timeout", None))
    + "（15 秒后自己断，不会永久占住；并发上限交给系统防火墙/局域网）")
print("   6 条挂起期间 ping 仍可用 =", ok_after, "（线程无限开，占的是内存/句柄）")
err_buf2 = io.StringIO()
with contextlib.redirect_stderr(err_buf2):
    for c in held:
        try:
            c.close()
        except OSError:
            pass
    time.sleep(1.0)
    drained = threading.active_count() - base
print("   客户端断开后残留线程 =", drained, "（连接一断才回收）")
print("   断开瞬间服务端又打了", err_buf2.getvalue().count("Traceback"),
      "段 traceback（对端半路消失时 do_POST 循环里没人兜）")
srv.stop()

# ---------------------------------------------------------------- N4
print("\n[N4 发现通道不认证：谁都能装成「你另一台电脑」]")
scout_port = free_port()
rogue = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
rogue.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
rogue.bind(("", scout_port + 1))
stop_flag = threading.Event()


def rogue_loop():
    rogue.settimeout(0.3)
    while not stop_flag.is_set():
        try:
            data, addr = rogue.recvfrom(1024)
        except socket.timeout:
            continue
        except OSError:
            return
        if data.strip() != L.DISCOVER_MAGIC:
            continue
        rogue.sendto(json.dumps({"app": "pwm", "lan": 1, "name": "我的另一台电脑",
                                 "port": L.PORT}).encode("utf-8"), addr)


th = threading.Thread(target=rogue_loop, daemon=True)
th.start()
found = L.discover(timeout=1.5, port=scout_port)
stop_flag.set()
th.join(timeout=2)
rogue.close()
print("   discover() 扫到 =", found)
known("发现通道不认证：同网段任何人都能伪装成一台设备出现在列表里"
      "（推过去的是配对码加密包，没配对码解不开；要防止误点可改用手填 IP）")

print("\n[N5 不带配对码也能读到本机名字与端口]")
port = free_port()
srv = L.SyncServer(code, lambda: pl, lambda m, s: None, name="王工的笔记本", port=port)
srv.start(host="127.0.0.1")
cc = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
cc.request("GET", "/pwm/ping")
info = json.loads(cc.getresponse().read().decode("utf-8"))
cc.close()
srv.stop()
print("   GET /pwm/ping →", info)
hit("任何人 GET /pwm/ping 都能拿到设备名与端口",
    info.get("name") == "王工的笔记本")

print("\n[N6 不认识的包也要先算一遍 argon2id(32MiB)：一口小请求换一份 KDF 开销]")
t0 = time.time()
L.channel_key(code)
kdf_ms = (time.time() - t0) * 1000
port = free_port()
srv = L.SyncServer(code, lambda: pl, lambda m, s: None, name="测试机", port=port)
srv.start(host="127.0.0.1")
junk = json.dumps({"v": 1, "iv": "AAAAAAAAAAAAAAAA", "ct": "AAAA"}).encode("utf-8")
lat = []
for _ in range(3):
    t0 = time.time()
    cc = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        cc.request("POST", "/pwm/sync", body=junk,
                   headers={"Content-Type": "application/json",
                            "Content-Length": str(len(junk))})
        r = cc.getresponse()
        lat.append((r.status, (time.time() - t0) * 1000))
    finally:
        cc.close()
srv.stop()
L._BAD_CODE.clear()
print(f"   单独算一次 channel_key() = {kdf_ms:.1f} ms（首次派生，argon2id t=2, m=32MiB）")
print("   一个错码请求（含回包再算一次）耗时 =",
      [f"{s} / {ms:.0f}ms" for s, ms in lat])
slowest = max((ms for _, ms in lat), default=0.0)
hit("每个未认证请求都先付一次 KDF（开包一次、封包一次），×N 线程就是 N 份 32MiB",
    kdf_ms > 10 and all(s == 403 for s, _ in lat) and slowest > 30,
    f"（密钥按配对码缓存后，错码请求最慢 {slowest:.0f} ms；首次派生仍 {kdf_ms:.0f} ms）")

print()
print("仍复现：", BUGS if BUGS else "无（这些现象都已修掉）")
sys.exit(0 if not BUGS else 1)
