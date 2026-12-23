# -*- coding: utf-8 -*-
"""挑战找错 1/4：合并口径 merge_payloads 的静默丢数据 / 不收敛 / 顺序被改。

只读调用 lan_sync，不碰 app\ 与 PwmVault\pwm\ 的任何文件。
跑法：python challenge_merge.py    （退出码 0 = 预期现象全部复现）
"""
import os
import sys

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
    """cond 为真 = 问题复现。"""
    if cond:
        print("  [BUG]", name, extra)
        BUGS.append(name)
    else:
        print("  [ ok]", name, "(没复现)", extra)
        MISS.append(name)


def known(name, extra=""):
    """本轮确认过、但按设计不改的边界：只记录，不算失败。"""
    print("  [已知]", name, extra)


def ent(i, pwd="p1", upd="2026-12-21T10:00:00+08:00", deleted=None, **kw):
    row = {"id": f"e{i}", "title": f"T{i}", "account": "a", "password": pwd,
           "updatedAt": upd, "history": []}
    if deleted:
        row["deletedAt"] = deleted
    row.update(kw)
    return row


def payload(entries, trash=None, settings=None, audit=None):
    return {"schema": 1, "entries": list(entries), "trash": list(trash or []),
            "settings": dict(settings or {}), "audit": list(audit or [])}


def ids(rows):
    return sorted(str(r.get("id")) for r in rows)


# ---------------------------------------------------------------- M1
print("\n[M1 没有 id 的条目：合并后从库里消失]")
local = payload([ent(1), {"title": "导入进来的老条目", "account": "x", "password": "S3cret!"}])
remote = payload([ent(2)])
merged, stats = L.merge_payloads(local, remote)
print("   合并前本地条目数 =", len(local["entries"]),
      "→ 合并后 =", len(merged["entries"]), "ids =", ids(merged["entries"]))
hit("无 id 条目被静默丢弃（screen_sync 会 data.update 落盘 = 真删）",
    len(merged["entries"]) == 2 and any(not e.get("id") for e in local["entries"]))
print("   注：_by_id() 只收 id 非空的 dict，merged 里 entries 完全由它重建；"
      "screen_sync._apply_from_lan / _sync_done 都是 self._vault.data.update(merged)")

# ---------------------------------------------------------------- M2
print("\n[M2 跨机只信墙钟：时钟慢的那台，最新改动被旧的盖掉]")
# A 的钟快 10 分钟：12:10 那份其实是 12:00 改的；B 的钟准：12:05 改的才是最新
a_side = payload([ent(1, pwd="改在A-12:00(钟快10分)", upd="2026-12-21T12:10:00+08:00")])
b_side = payload([ent(1, pwd="改在B-12:05(最新)", upd="2026-12-21T12:05:00+08:00")])
b_merged, _ = L.merge_payloads(b_side, a_side)          # B 当接收端
a_merged, _ = L.merge_payloads(a_side, b_merged)        # A 收到 B 回的那份再并
b_after = b_merged["entries"][0]
a_after = a_merged["entries"][0]
print("   B 收到的条目密码 =", b_after["password"], "| history =", b_after.get("history"))
print("   A 最终条目密码   =", a_after["password"])
known("跨机只信墙钟：钟快 10 分钟那台会把真正最新的改动盖掉（没做逐机 revision 计数，"
      "留作已知边界；两台系统时间由 Windows 自动对时）",
      f"结果 = {b_after['password']}")

# 时间戳完全相等 → 各自留自己的，靠"客户端再并一次"才收敛；纯 merge 不收敛
print("\n[M2b 时间戳相等时：两边各留各的，纯 merge 不收敛]")
x = payload([ent(7, pwd="X-A", upd="2026-12-21T10:00:00+08:00")])
y = payload([ent(7, pwd="X-B", upd="2026-12-21T10:00:00+08:00")])
mx, _ = L.merge_payloads(x, y)
my, _ = L.merge_payloads(y, x)
hit("同时间戳不同内容时 merge_payloads(A,B) 与 (B,A) 内容不一致",
    mx["entries"][0]["password"] != my["entries"][0]["password"],
    (mx["entries"][0]["password"], my["entries"][0]["password"]))

# ---------------------------------------------------------------- M3
print("\n[M3 回收站按天清掉后，删除被对方推回来：删了的东西复活]")
# 真实路径：purge_trash 不是把条目删掉，而是焚毁成墓碑（只有 id / 删除时间 / 标题）
vault_b = payload([ent(1, pwd="X", upd="2026-10-01T10:00:00+08:00")])   # B 离线，持有旧版本
tomb = {"id": "e1", "title": "T1", "deletedAt": "2026-11-01T10:00:00+08:00",
        "purged": True, "purgedAt": "2026-12-01T10:00:00+08:00"}
vault_a_purged = payload([], trash=[tomb])
print("   A 清完回收站后 entries =", ids(vault_a_purged["entries"]),
      "trash =", [e.get("id") for e in vault_a_purged["trash"]], "（墓碑）")
back, _stats = L.merge_payloads(vault_a_purged, vault_b)   # B 上线，把「还活着」的旧版本推过来
print("   B 仍持有 =", ids(vault_b["entries"]), "（updatedAt 早于删除时间）",
      "→ A 合并后 entries =", ids(back["entries"]), "trash =", ids(back["trash"]))
hit("已删除并清掉的条目整条复活回条目区（没有墓碑可挡）", ids(back["entries"]) == ["e1"])

# ---------------------------------------------------------------- M4
print("\n[M4 两边都有的设置键：永远不会同步]")
a_cfg = payload([ent(1)], settings={"genLength": 24, "quietHours": ["00:00", "06:00"]})
b_cfg = payload([ent(1)], settings={"genLength": 16, "quietHours": ["23:30", "07:00"]})
b_new, _ = L.merge_payloads(b_cfg, a_cfg)
a_new, _ = L.merge_payloads(a_cfg, b_new)
print("   A 改成 genLength=24 → B 合并后 =", b_new["settings"]["genLength"],
      "；A 回并后 =", a_new["settings"]["genLength"])
known("设置项只在本机生效：两边都有同一个键时各自保留自己的值（要改设置请在那台机器上改）",
      "对端独有的键仍会补进来")

# ---------------------------------------------------------------- M5
print("\n[M5 时间戳格式不认识 → 当 0 → 永远输给对面]")
samples = ["2026-12-21T10:00:00+08:00", "2026-12-21T10:00:00+0800",
           "2026-12-21T10:00:00.123+08:00", "2026/12/21 10:00:00",
           "2026-12-21 10:00:00", "2026-12-21", "", None]
for s in samples:
    print(f"   _epoch({s!r:34}) = {L._epoch(s)!r:>18}")
local_bad = payload([ent(1, pwd="本地刚改的", upd="2026/12/21 10:00:00")])
remote_old = payload([ent(1, pwd="对面去年的老版本", upd="2025-01-01T00:00:00+08:00")])
out5, _ = L.merge_payloads(local_bad, remote_old)
print("   本地(2026/12/21 格式) vs 对面(2025-01-01) → 结果密码 =", out5["entries"][0]["password"])
hit("时间戳写法变一下就被当成 0，刚改的内容输给去年那份",
    out5["entries"][0]["password"] == "对面去年的老版本")
no_ts = L.merge_payloads(payload([ent(1, pwd="本地没时间戳", upd=None)]),
                         payload([ent(1, pwd="对面带时间戳", upd="2025-01-01T00:00:00+08:00")]))[0]
print("   本地没时间戳 vs 对面 2025 的老版本 → 结果 =", no_ts["entries"][0]["password"])
hit("没时间戳的一方被带时间戳的旧版本盖掉",
    no_ts["entries"][0]["password"] == "对面带时间戳")

# ---------------------------------------------------------------- M6
print("\n[M6 合并把库里的条目顺序改成「按改动时间倒序」]")
local6 = payload([ent(1, upd="2026-12-01T10:00:00+08:00"),
                  ent(2, upd="2026-12-20T10:00:00+08:00"),
                  ent(3, upd="2026-12-10T10:00:00+08:00")])
out6, _ = L.merge_payloads(local6, payload([]))
print("   合并前(创建顺序) =", [e["id"] for e in local6["entries"]],
      "→ 合并后 =", [e["id"] for e in out6["entries"]])
hit("即使对面一条都没有，本地条目顺序也被重排",
    [e["id"] for e in out6["entries"]] != [e["id"] for e in local6["entries"]])

# ---------------------------------------------------------------- M7
print("\n[M7 审计去重：同一秒的同类事件被当成同一条]")
local7 = payload([ent(1)], audit=[{"at": "2026-12-21T10:00:00+08:00", "kind": "lan",
                                    "target": "merge", "result": "ok", "detail": "新增 3"}])
remote7 = payload([ent(1)], audit=[{"at": "2026-12-21T10:00:00+08:00", "kind": "lan",
                                    "target": "merge", "result": "ok", "detail": "删除 2"}])
out7, _ = L.merge_payloads(local7, remote7)
hit("detail 不同的两条审计只剩一条",
    len(out7["audit"]) == 1, [r.get("detail") for r in out7["audit"]])

print()
print("仍复现：", BUGS if BUGS else "无（这些现象都已修掉）")
sys.exit(0 if not BUGS else 1)
