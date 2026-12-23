# -*- coding: utf-8 -*-
"""自动同步：库文件一变，稳 8 秒，自己推给上次那台。

跑真服务、真 HTTP，不碰真库。
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = _ROOT
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))
os.environ["LOCALAPPDATA"] = r"D:\Cache\pwm-shot-home"

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
app.setStyle("Fusion")

import main as M  # noqa: E402
from pwm.vault import Vault  # noqa: E402
from screen_io import load_system_fonts  # noqa: E402
from screen_sync import SyncPanel  # noqa: E402

load_system_fonts()

passed = failed = 0


def ok(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name}")


def entry(eid, title, pw, at):
    return {"id": eid, "title": title, "account": "a@b.c", "password": pw,
            "totp": "", "url": "https://x.example.com", "deletedAt": None,
            "history": [], "updatedAt": at, "expiresAt": ""}


def pump(cond, secs=20.0, tick=None):
    """一边转事件循环一边（可选）替定时器敲 _lan_tick。"""
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        if tick is not None:
            tick()
        if cond():
            return True
        time.sleep(0.05)
    app.processEvents()
    return cond()


home_a = tempfile.mkdtemp(prefix="pwm-auto-a-")
home_b = tempfile.mkdtemp(prefix="pwm-auto-b-")
va = Vault(os.path.join(home_a, "vault.pvault"))
va.create("MasterAAA2026")
va.data["entries"] = [entry("onlyA", "公司 VPN", "VpnPass999", "2026-12-20T09:00:00+08:00")]
va.save()

vb = Vault(os.path.join(home_b, "vault.pvault"))
vb.create("MasterBBB2026")
vb.data["entries"] = [entry("onlyB", "招商银行", "BankPass777", "2026-12-20T11:00:00+08:00")]
vb.save()

# A 当接收端
pa = SyncPanel(va)
good, msg = pa.toggle_server(True)
print("[0] 接收端", good, msg)
ok("A 起了接收", good and pa.server_running())

# B 侧：配对码抄过去、开自动、记下上次那台
cfg = vb.data.setdefault("settings", {}).setdefault("lanSync", {})
cfg["code"] = pa.code()
cfg["port"] = 47860
cfg["auto"] = True
cfg["name"] = "B 机"
cfg["last"] = {"ip": "127.0.0.1", "port": 47860, "name": "A 机",
               "at": "2026-12-21T10:00:00+08:00"}
vb.save()

# 真窗口（离屏渲染），走 main 的定时器逻辑
win = M.build_window(vb, shot_mode=True)
win.show()
app.processEvents()
pan = win._ensure_sync_panel()
app.processEvents()

print("[1] 记住上次那台")
ok("面板里有上次的机器", any(d["ip"] == "127.0.0.1" for d in pan._devices))
ok("last_target 对得上", (pan.last_target() or {}).get("ip") == "127.0.0.1")

print("[2] 库一动就自己推")
win._lan_tick()                 # 第一次只记 mtime
time.sleep(1.2)
vb.data["entries"].append(entry("addedHere", "GitHub", "GitHubPass321",
                                "2026-12-21T23:00:00+08:00"))
vb.save()
win._lan_tick()
ok("记下了变动", win._lan_dirty_at > 0)

ok("8 秒内不抢跑", pump(lambda: win._lan_auto_running, 3.0, tick=win._lan_tick) is False)

print("  ...等 8 秒防抖")
started = pump(lambda: win._lan_auto_running, 14.0, tick=win._lan_tick)
ok("防抖结束就发起同步", started)
done = pump(lambda: not win._lan_auto_running, 25.0, tick=win._lan_tick)
ok("同步跑完了", done)
pump(lambda: any(e["id"] == "onlyB" for e in va.data["entries"]), 6.0)

print("[3] 两边结果")
a_ids = {e["id"] for e in va.data["entries"]}
b_ids = {e["id"] for e in vb.data["entries"]}
ok("A 拿到 B 的条目", "onlyB" in a_ids)
ok("B 拿到刚才新增的", "addedHere" in b_ids)
ok("B 也拿到 A 独有的", "onlyA" in b_ids)
ok("B 条目数 3", len(vb.data["entries"]) == 3)

print("[4] 收尾状态")
ok("退避清零", win._lan_fail_until == 0.0)
ok("安静标志已清", win._lan_auto_quiet is False)

print("[5] 对端不在时退避")
pa.stop_server()
time.sleep(1.2)
vb.data["entries"].append(entry("third", "QQ 邮箱", "QQpass888",
                                "2026-12-21T23:30:00+08:00"))
vb.save()
win._lan_tick()
time.sleep(0.05)
win._lan_tick()
pump(lambda: bool(win._lan_auto_running), 14.0, tick=win._lan_tick)
pump(lambda: not win._lan_auto_running, 30.0, tick=win._lan_tick)
ok("失败后有退避", win._lan_fail_until > 0)
win._lan_tick()
ok("退避期间不再发起", win._lan_auto_running is False)

print("[6] 锁屏就停")
win._lan_timer.start()
ok("定时器在跑", win._lan_timer.isActive())
vb.lock()
win.back_to_lock()
app.processEvents()
ok("锁屏后定时器停了", not win._lan_timer.isActive())

print(f"\n{passed} 通过 / {failed} 失败")
for h in (home_a, home_b):
    shutil.rmtree(h, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if failed else 0)
