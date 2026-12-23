# -*- coding: utf-8 -*-
"""挑战找错 4/4：界面/服务线程交界（真 SyncPanel + 真 Vault + 真 HTTP）。

覆盖：空转同步也在写盘（自动同步互推回环）、握手期间用户新改的条目被旧快照盖掉、
保存失败被静默吞掉但对端收到 200、锁库后落盘路径直接放弃且信号不发。

跑法：set QT_QPA_PLATFORM=offscreen 后 python challenge_autosync.py
"""
import hashlib
import json
import os
import socket
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from screen_io import load_system_fonts      # noqa: E402
from pwm import format as fmt                # noqa: E402
from pwm.vault import Vault                  # noqa: E402
from screen_sync import SyncPanel            # noqa: E402
import lan_sync as L                         # noqa: E402

load_system_fonts()

MISS = []
BUGS = []
TMP = tempfile.mkdtemp(prefix="pwm-chal-ui-")


def hit(name, cond, extra=""):
    if cond:
        print("  [BUG]", name, extra)
        BUGS.append(name)
    else:
        print("  [ ok]", name, "(没复现)", extra)
        MISS.append(name)


def ent(eid, title, pw, at="2026-12-21T10:00:00+08:00"):
    return {"id": eid, "title": title, "account": "a@b.c", "password": pw,
            "totp": "", "url": "", "deletedAt": None, "history": [], "updatedAt": at}


def new_vault(name, entries=()):
    path = os.path.join(TMP, name)
    v = Vault(path)
    v.create("master-pw")
    v.data["entries"] = [dict(e) for e in entries]
    v.save()
    return v


def disk(v):
    return fmt.open_envelope("master-pw", fmt.read_file(v.path))[0]


def fingerprint(v):
    with open(v.path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:12], os.stat(v.path).st_mtime_ns


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def serve(vault, panel, port):
    srv = L.SyncServer(panel.code(), lambda: dict(vault.data or {}),
                       panel._apply_from_lan, name="B机", port=port)
    srv.start(host="127.0.0.1")
    return srv


# ---------------------------------------------------------------- A1
print("\n[A1 两边已经完全一样，再同步一次照样整库重写 → 自动同步互推停不下来]")
va = new_vault("a.pvault", [ent("e1", "银行", "Aa1!")])
vb = new_vault("b.pvault", [ent("e1", "银行", "Aa1!")])
panel_b = SyncPanel(vb)
port = free_port()
srv_b = serve(vb, panel_b, port)
code = panel_b.code()

rows = []
for rnd in range(3):
    fp_a0 = fingerprint(va)
    fp_b0 = fingerprint(vb)
    theirs, stats, err = L.sync_once("127.0.0.1", port, code, dict(va.data), name="A机")
    # 复刻 _sync_done 的收尾：再并一次、落盘
    if isinstance(theirs, dict):
        merged_a, _ = L.merge_payloads(dict(va.data), theirs)
        va.data.update(merged_a)
        va.save()
    fp_a1, fp_b1 = fingerprint(va), fingerprint(vb)
    rows.append((rnd + 1, err, {k: stats.get(k) for k in ("added", "updated", "deleted")},
                 fp_a0[0] != fp_a1[0], fp_b0[0] != fp_b1[0], fp_b1[1] - fp_b0[1]))
    print(f"   第 {rnd + 1} 轮 err={err!r} stats={rows[-1][2]} "
          f"A文件变了={rows[-1][3]} B文件变了={rows[-1][4]}")
srv_b.stop()

zero_change = all(not any(r[2].values()) for r in rows)
both_rewritten = all(r[3] and r[4] for r in rows)
hit("每轮「没有任何真实改动」，两边的库文件却都被重写（mtime 前进，8 秒后互推再来一轮）",
    zero_change and both_rewritten,
    f"B 最后一轮 mtime 前进 {rows[-1][5] / 1e6:.1f} ms")

# ---------------------------------------------------------------- A2
print("\n[A2 合并落盘与界面同时改库：data.update 整段替换 entries，且并发写可能把库写坏]")
import threading  # noqa: E402
import time as _t  # noqa: E402

attempts, corrupt, lost_total = 3, 0, 0
for attempt in range(attempts):
    va2 = new_vault(f"a2_{attempt}.pvault", [ent("e1", "银行", "Aa1!")])
    base = [ent(f"base{i}", f"条目{i}", "p" * 16) for i in range(4000)]
    vb2 = new_vault(f"b2_{attempt}.pvault", base)
    panel_b2 = SyncPanel(vb2)
    theirs2 = disk(va2)                       # 对端那份（只有 e1）

    def applier():
        for _ in range(12):
            merged, stats = L.merge_payloads(dict(vb2.data), theirs2)   # _get_payload 同形
            panel_b2._apply_from_lan(merged, stats)                     # 服务线程落盘
            _t.sleep(0.001)

    def editor():
        # 界面改条目走的就是 vault.upsert（持库锁），不是直接往 entries 里 append
        for i in range(12):
            try:
                vb2.upsert(ent(f"new{i}", f"刚改的{i}", "Bb2@"))
            except Exception:                 # noqa: BLE001
                pass
            _t.sleep(0.004)

    ta = threading.Thread(target=applier)
    te = threading.Thread(target=editor)
    ta.start(); te.start(); ta.join(); te.join()

    mem_ids = [e["id"] for e in vb2.data["entries"] if e["id"].startswith("new")]
    lost = 12 - len(mem_ids)
    lost_total += max(0, lost)
    try:
        disk_ids = [e["id"] for e in disk(vb2)["entries"] if e["id"].startswith("new")]
        state = f"磁盘上剩 {len(disk_ids)} 条"
    except Exception as exc:                  # noqa: BLE001
        corrupt += 1
        state = f"库文件读不出来：{type(exc).__name__}: {exc}"
    print(f"   第 {attempt + 1} 次：界面新增 12 条 → 内存剩 {len(mem_ids)} 条；{state}")

hit("并发落盘把界面刚新增的条目整段冲掉（entries 被合并结果整体替换）",
    lost_total > 0, f"3 次共丢 {lost_total} 条")
hit("并发写把库文件本身写坏（两段 JSON 拼在一起，主密码也打不开）",
    corrupt > 0, f"3 次里 {corrupt} 次文件不可解")

# ---------------------------------------------------------------- A3
print("\n[A3 落盘失败被静默吞掉：对端照样收到 200，以为同步成功]")
va3 = new_vault("a3.pvault", [ent("e1", "银行", "Aa1!")])
vb3 = new_vault("b3.pvault", [])
panel_b3 = SyncPanel(vb3)
port3 = free_port()
srv_b3 = serve(vb3, panel_b3, port3)
before3 = disk(vb3)
real_save = vb3.save
calls = {"n": 0}


def disk_full():
    calls["n"] += 1
    raise OSError(28, "磁盘满了")


vb3.save = disk_full
theirs3, stats3, err3 = L.sync_once("127.0.0.1", port3, panel_b3.code(),
                                    dict(va3.data), name="A机")
vb3.save = real_save
srv_b3.stop()
print(f"   客户端 err={err3!r} 拿到条目 = {len((theirs3 or {}).get('entries') or [])}")
print(f"   服务端内存 entries = {len(vb3.data.get('entries') or [])}，"
      f"磁盘 entries = {len(disk(vb3).get('entries') or [])}，save 被调用 {calls['n']} 次")
audit_kinds = [r.get("kind") for r in (disk(vb3).get("audit") or [])]
hit("客户端显示同步成功，服务端一条都没落下、也没留审计",
    err3 == "" and isinstance(theirs3, dict)
    and len(disk(vb3).get("entries") or []) == 0 and "lan" not in audit_kinds)

# ---------------------------------------------------------------- A4
print("\n[A4 库已锁：落盘路径直接 return，对端仍然拿到 200]")
va4 = new_vault("a4.pvault", [ent("e1", "银行", "Aa1!")])
vb4 = new_vault("b4.pvault", [])
panel_b4 = SyncPanel(vb4)
code4 = panel_b4.code()                     # 必须先取：锁库后 _cfg() 会另生成一个假码
port4 = free_port()
srv_b4 = serve(vb4, panel_b4, port4)
vb4.lock()                                  # 自动锁定到点 / 用户手动锁
theirs4, stats4, err4 = L.sync_once("127.0.0.1", port4, code4,
                                    dict(va4.data), name="A机")
srv_b4.stop()
print(f"   客户端 err={err4!r}，payload 里的 entries =",
      [e.get("id") for e in (theirs4 or {}).get("entries") or []],
      "| 服务端磁盘 entries =", len(disk(vb4).get("entries") or []))
hit("锁库期间推过来的东西被丢弃（盘上 0 条），客户端却拿到「成功 + 一份内容」",
    err4 == "" and isinstance(theirs4, dict)
    and len(disk(vb4).get("entries") or []) == 0)

# ---------------------------------------------------------------- A5
print("\n[A5 同步回来时库已锁：_sync_done 抛异常被吞，attempted 信号不发]")
va5 = new_vault("a5.pvault", [ent("e1", "银行", "Aa1!")])
vb5 = new_vault("b5.pvault", [])
panel_b5 = SyncPanel(vb5)
fired = []
panel_b5.attempted.connect(lambda r: fired.append(r))
vb5.lock()
panel_b5._sync_done({"theirs": disk(va5), "stats": {"added": 1}, "host": "127.0.0.1", "err": ""})
print("   面板提示 =", repr(panel_b5._msg), "| attempted 发了", len(fired), "次",
      "| _busy =", repr(panel_b5._busy))
hit("锁库后回来的同步结果被吞成一句「合并失败」，attempted 不发（自动同步的退避状态就悬着）",
    "合并失败" in str(panel_b5._msg) and not fired)

# ---------------------------------------------------------------- A6
print("\n[A6 锁库后 _cfg() 往一个临时 dict 里写：配对码/名字每次调用都变]")
before = panel_b4.code()                    # 锁库前记下的真码在上面
c1, c2 = panel_b4.code(), panel_b4.code()
print("   锁库前真码 =", before, "| 锁库后连取两次 =", c1, ",", c2)
hit("锁库状态下 code() 每次返回新随机码（_cfg 对 None 数据落到临时 dict，写不回去）",
    c1 != c2 and c1 != before)

print("\n临时目录：", TMP)
print("仍复现：", BUGS if BUGS else "无（这些现象都已修掉）")
import shutil  # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if not BUGS else 1)
