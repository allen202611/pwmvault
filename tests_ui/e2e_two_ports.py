"""两端口端到端：真 SyncServer + 真 SyncPanel._apply_from_lan + 真 HTTP，两台"机器"。

用法：在 tests_ui 下 `python e2e_two_ports.py`（要 offscreen：QT_QPA_PLATFORM=offscreen）
退出码 0 = 全部通过。

验的是打包前最后一层：协议、落盘、墓碑、锁库状态码、以及"内容一样就不写盘"，
都用真实端口走真实 HTTP，不用 mock。
"""
from __future__ import annotations

import hashlib
import os
import socket
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from pwm import format as fmt  # noqa: E402
from pwm.vault import Vault  # noqa: E402
import lan_sync as L  # noqa: E402
from screen_sync import SyncPanel  # noqa: E402

app = QApplication([])
TMP = tempfile.mkdtemp(prefix="pwm-e2e-")
FAIL = []


def ok(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        FAIL.append(name)


def ent(eid, title, pw, at="2026-12-21T10:00:00+08:00"):
    return {"id": eid, "title": title, "account": "a@b.c", "password": pw,
            "totp": "", "url": "", "deletedAt": None, "history": [], "updatedAt": at}


def new_vault(name, entries=()):
    v = Vault(os.path.join(TMP, name))
    v.create("master-pw")
    v.data["entries"] = [dict(e) for e in entries]
    v.save()
    return v


def sha(v):
    with open(v.path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def push(src, src_panel, dst_port, dst_code):
    """把 src 推给对面，收尾走 SyncPanel 的真实路径（_sync_done）。"""
    theirs, stats, err = L.sync_once("127.0.0.1", dst_port, dst_code, dict(src.data), name="推方")
    src_panel._sync_done({"theirs": theirs, "stats": stats, "err": err,
                          "host": "127.0.0.1"})
    return err, stats, theirs


def ids(v):
    return sorted(str(e.get("id")) for e in v.entries())


base = [ent("e1", "银行", "Aa1!aaa1"), ent("e2", "邮箱", "Bb2@bbb2"),
        ent("e3", "论坛", "Cc3#ccc3")]
va = new_vault("A.pvault", base)
vb = new_vault("B.pvault", base)
panel_a = SyncPanel(va)
panel_b = SyncPanel(vb)
pa, pb = free_port(), free_port()
srv_a = L.SyncServer(panel_a.code(), lambda: dict(va.data or {}), panel_a._apply_from_lan,
                     name="A机", port=pa)
srv_b = L.SyncServer(panel_b.code(), lambda: dict(vb.data or {}), panel_b._apply_from_lan,
                     name="B机", port=pb)
srv_a.start(host="127.0.0.1")
srv_b.start(host="127.0.0.1")
print(f"A 端口 {pa}（UDP {pa + 1}），B 端口 {pb}（UDP {pb + 1}），两端口并存 OK")

# ---------------------------------------------------------------- 1 双向收敛
print("\n[1 两边各加一条，互推一次 → 两边都齐]")
va.upsert(ent("a-new", "A 新加", "Dd4$ddd4", "2026-12-21T11:00:00+08:00"))
vb.upsert(ent("b-new", "B 新加", "Ee5%eee5", "2026-12-21T11:00:00+08:00"))
e1, st1, _ = push(va, panel_a, pb, panel_b.code())
e2, st2, _ = push(vb, panel_b, pa, panel_a.code())
expected = ["a-new", "b-new", "e1", "e2", "e3"]
ok("A 推 B 无错", not e1, repr(e1))
ok("B 推 A 无错", not e2, repr(e2))
ok("两边条目一致（含互相新增的）", ids(va) == expected and ids(vb) == expected,
   f"A={ids(va)} B={ids(vb)}")

# ---------------------------------------------------------------- 2 一致后不写盘
print("\n[2 内容完全一致后再互推三轮 → 一个字节都不该写]")
s0 = (sha(va), sha(vb))
for _ in range(3):
    push(va, panel_a, pb, panel_b.code())
    push(vb, panel_b, pa, panel_a.code())
s1 = (sha(va), sha(vb))
ok("两边库文件哈希不变（没有空转重写）", s0 == s1, f"{s0} -> {s1}")

# ---------------------------------------------------------------- 3 删除不复活
print("\n[3 A 删掉 e2 并推给 B；B 离线一轮后再推回 → e2 不该复活]")
va.data["entries"] = [e for e in va.data["entries"] if e.get("id") != "e2"]
va.data.setdefault("trash", []).append(dict(ent("e2", "邮箱", "Bb2@bbb2"), deletedAt="2026-12-21T12:00:00+08:00"))
va.save()
push(va, panel_a, pb, panel_b.code())
ok("B 那边 e2 进了回收站", any(str(t.get("id")) == "e2" for t in vb.trash_items()),
   f"B trash={[t.get('id') for t in vb.trash_items()]}")
ok("B 的活动条目里没有 e2", "e2" not in ids(vb), f"{ids(vb)}")
push(vb, panel_b, pa, panel_a.code())
ok("A 没有把 e2 复活", "e2" not in ids(va), f"{ids(va)}")
ok("两边活动条目仍一致", ids(va) == ids(vb), f"A={ids(va)} B={ids(vb)}")

# ---------------------------------------------------------------- 4 彻底删 → 墓碑挡住复活
print("\n[4 A 彻底删掉 e3（焚毁留墓碑），B 仍持有 e3 → 推回来也不该复活]")
va.data["trash"].append({"id": "e3", "title": "论坛", "deletedAt": "2026-12-21T12:10:00+08:00",
                         "purged": True, "purgedAt": "2026-12-21T12:10:00+08:00"})
va.data["entries"] = [e for e in va.data["entries"] if e.get("id") != "e3"]
va.save()
vb.data["entries"] = [e for e in vb.data["entries"] if e.get("id") != "e3"]
vb.save()
vb.data["entries"].append(ent("e3", "论坛", "Cc3#ccc3"))     # 模拟 B 离线时还留着
vb.save()
push(va, panel_a, pb, panel_b.code())
push(vb, panel_b, pa, panel_a.code())
ok("A 这边 e3 没被加回来", "e3" not in ids(va), f"{ids(va)}")
ok("A 库里 e3 是墓碑（purged）",
   any(str(t.get("id")) == "e3" and t.get("purged") for t in va.trash_items(include_purged=True)))

# ---------------------------------------------------------------- 5 锁库 → 423 而不是 200
print("\n[5 A 锁库，B 推过来 → 必须明确失败，不能回 200 骗人]")
code_a = panel_a.code()               # 锁库后 code() 会返回空（A-19 的行为），先存着
va.lock()
err, stats, theirs = push(vb, panel_b, pa, code_a)
ok("对端收到失败提示（不是假成功）", bool(err), repr(err))
ok("提示是人话（提到锁）", ("锁" in str(err)), repr(err))
ok("没有把 B 的数据写进锁着的库", va.data is None or not va.unlocked)

srv_a.stop()
srv_b.stop()

print("\n失败项：", FAIL if FAIL else "无")
print("临时目录：", TMP)
import shutil  # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if not FAIL else 1)
