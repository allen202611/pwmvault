# -*- coding: utf-8 -*-
"""局域网同步的界面级回环：两个真库、真起服务、真发 HTTP。

不碰真库，全在临时目录；A 开接收，B 点同步，验两边最终一致。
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

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from screen_io import load_system_fonts  # noqa: E402

load_system_fonts()

from pwm.vault import Vault  # noqa: E402
from screen_sync import SyncPanel  # noqa: E402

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


home_a = tempfile.mkdtemp(prefix="pwm-lan-a-")
home_b = tempfile.mkdtemp(prefix="pwm-lan-b-")
va = Vault(os.path.join(home_a, "vault.pvault"))
va.create("MasterAAA2026")
va.data["entries"] = [
    entry("shared", "GitHub", "OldPass111", "2026-12-01T10:00:00+08:00"),
    entry("onlyA", "公司 VPN", "VpnPass999", "2026-12-20T09:00:00+08:00"),
]
va.save()

vb = Vault(os.path.join(home_b, "vault.pvault"))
vb.create("MasterBBB2026")
vb.data["entries"] = [
    entry("shared", "GitHub", "NewPass222", "2026-12-19T10:00:00+08:00"),
    entry("onlyB", "招商银行", "BankPass777", "2026-12-20T11:00:00+08:00"),
]
vb.save()

pa = SyncPanel(va)
pb = SyncPanel(vb)

# ---- 1. 面板基本信息
print("[1] 面板自身")
ok("配对码是 12 位分组", len(pa.code().replace("-", "")) == 12)
ok("开局没开接收", not pa.server_running())
ok("地址带端口", pa.addr().endswith(":47860"))

# ---- 2. 开接收
print("[2] 起接收端")
good, msg = pa.toggle_server(True)
ok(f"起来了（{msg}）", good and pa.server_running())

# ---- 3. B 用同样的配对码同步
print("[3] B 同步")
picked = []
pb.changed.connect(lambda s: picked.append(dict(s)))
# 让 B 用 A 的码（真实场景里就是人把这串念过去）
pb._cfg()["code"] = pa.code()
pb._cfg()["port"] = 47860
pb._cfg()["name"] = "另一台机器"

ok("手动加 127.0.0.1", pb.add_manual("127.0.0.1")[0])
ok("重复加同一台被拦", not pb.add_manual("127.0.0.1")[0])
ok("列表里有一台", len(pb._devices) == 1)

pb.sync_with(0)
deadline = time.time() + 20
while pb._busy and time.time() < deadline:
    app.processEvents()
    time.sleep(0.02)
app.processEvents()

ok(f"同步结束（msg={pb._msg!r}）", pb._busy == "")
ok("B 侧报的是合并结果", pb._msg_kind == "ok")
ok("发了 changed 信号", len(picked) >= 1)

# ---- 4. 两边内容
print("[4] 合并结果")
b_titles = {e["title"]: e for e in vb.data["entries"]}
a_titles = {e["title"]: e for e in va.data["entries"]}
ok("B 拿到 A 独有的「公司 VPN」", "公司 VPN" in b_titles)
ok("A 拿到 B 独有的「招商银行」", "招商银行" in a_titles)
ok("同一条取更新时间新的（B 那份）", b_titles["GitHub"]["password"] == "NewPass222")
ok("A 也被推成了 B 的新密码", a_titles["GitHub"]["password"] == "NewPass222")
ok("条目数都是 3", len(va.data["entries"]) == 3 and len(vb.data["entries"]) == 3)

# ---- 5. 落盘了没
print("[5] 落盘")
re_a = Vault(os.path.join(home_a, "vault.pvault"))
re_a.unlock("MasterAAA2026")
re_b = Vault(os.path.join(home_b, "vault.pvault"))
re_b.unlock("MasterBBB2026")
ok("A 重开还在", len(re_a.data["entries"]) == 3)
ok("B 重开还在", len(re_b.data["entries"]) == 3)
ok("A 写了 lan 审计", any(x.get("kind") == "lan" for x in re_a.data.get("audit") or []))

# ---- 6. 错配对码
print("[6] 错码")
before = len(vb.data["entries"])
pb._cfg()["code"] = "AAAA-BBBB-CCCC"
pb.sync_with(0)
deadline = time.time() + 20
while pb._busy and time.time() < deadline:
    app.processEvents()
    time.sleep(0.02)
app.processEvents()
ok(f"给了人话错误（{pb._msg!r}）", pb._msg_kind == "err")
ok("库没被改", len(vb.data["entries"]) == before)
ok("服务还活着", pa.server_running())

# ---- 7. 关接收
print("[7] 关接收")
pa.toggle_server(False)
ok("关了", not pa.server_running())
pb2 = SyncPanel(vb)
pb2._cfg()["code"] = pa.code()
pb2._devices = [{"ip": "127.0.0.1", "port": 47860, "name": "没了"}]
pb2.sync_with(0)
deadline = time.time() + 20
while pb2._busy and time.time() < deadline:
    app.processEvents()
    time.sleep(0.02)
app.processEvents()
ok("对方关了会报错而不是卡住", pb2._msg_kind == "err")

# ---- 8. 锁屏要停服务
print("[8] 收尾")
va.lock()
ok("锁了之后不能开接收", not SyncPanel(va).toggle_server(True)[0])

print(f"\n{passed} 通过 / {failed} 失败")
for h in (home_a, home_b):
    shutil.rmtree(h, ignore_errors=True)
sys.exit(1 if failed else 0)
