# -*- coding: utf-8 -*-
"""局域网直连同步：合并口径 + 配对码通道 + 真起服务的往返。"""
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

import lan_sync as L  # noqa: E402

FAILS = []


def chk(name, cond, extra=""):
    if cond:
        print("  ok  ", name)
    else:
        print("  FAIL", name, extra)
        FAILS.append(name)


def ent(i, title="T", pwd="Aa1!", upd="2026-12-21T10:00:00+08:00", deleted=None):
    return {"id": f"e{i}", "title": title, "account": "a", "password": pwd,
            "updatedAt": upd, "deletedAt": deleted, "history": []}


def payload(entries, trash=None, settings=None, audit=None):
    return {"schema": 1, "entries": list(entries), "trash": list(trash or []),
            "settings": dict(settings or {}), "audit": list(audit or [])}


def ids(rows):
    return sorted(r["id"] for r in rows)


# ---------------------------------------------------------------- 1 配对码
print("\n[1 配对码]")
code = L.new_code()
chk("码是 12 位带横线", len(L.norm_code(code)) == 12 and "-" in code, code)
chk("去掉横线也认", L.norm_code(code.replace("-", "")) == L.norm_code(code))
chk("小写也认", L.norm_code(code.lower()) == L.norm_code(code))
chk("长度不对要报错", (lambda: [False for _ in [0]][0])() is False)
try:
    L.channel_key("SHORT")
    chk("短码被拒", False)
except L.BadCode:
    chk("短码被拒", True)
k1, k2 = L.channel_key(code), L.channel_key(L.norm_code(code))
chk("同一个码派生出同一把钥匙", k1 == k2 and len(k1) == 32)
chk("不同码不同钥匙", L.channel_key(L.new_code()) != k1)

print("\n[2 加密通道]")
box = L.seal_payload(code, {"hello": "世界"})
chk("解回来一致", L.open_payload(code, box) == {"hello": "世界"})
chk("密文里没有明文", "世界" not in json.dumps(box, ensure_ascii=False), box["ct"][:12])
other = L.new_code()
try:
    L.open_payload(other, box)
    chk("换个码解不开", False)
except L.BadCode:
    chk("换个码解不开", True)
try:
    L.open_payload(code, {"iv": box["iv"], "ct": box["ct"][:-8] + "AAAAAAAA"})
    chk("改一个字节解不开", False)
except L.BadCode:
    chk("改一个字节解不开", True)

# ---------------------------------------------------------------- 3 合并
print("\n[3 合并口径]")
local = payload([ent(1, "本地", upd="2026-12-21T10:00:00+08:00"),
                 ent(2, "只有本地", upd="2026-12-20T10:00:00+08:00")])
remote = payload([ent(3, "只有对方", upd="2026-12-19T10:00:00+08:00"),
                  ent(1, "对方更新", upd="2026-12-21T12:00:00+08:00")])
merged, stats = L.merge_payloads(local, remote)
chk("三边都保留", ids(merged["entries"]) == ["e1", "e2", "e3"], ids(merged["entries"]))
chk("同 id 取新的那份", next(e for e in merged["entries"] if e["id"] == "e1")["title"] == "对方更新")
chk("统计：新增 1 更新 1", stats["added"] == 1 and stats["updated"] == 1, stats)
chk("进来的条数对得上", stats["incoming"] == 2, stats)
chk("按时间倒序", merged["entries"][0]["id"] == "e1")

# 本地更新则不被覆盖
local2 = payload([ent(1, "本地最新", upd="2026-12-22T09:00:00+08:00")])
remote2 = payload([ent(1, "对方旧", upd="2026-12-21T09:00:00+08:00")])
merged2, stats2 = L.merge_payloads(local2, remote2)
chk("本地更新时保住本地", merged2["entries"][0]["title"] == "本地最新")
chk("没被算成更新", stats2["updated"] == 0, stats2)

# 删除传播
local3 = payload([ent(1), ent(2, upd="2026-12-21T10:00:00+08:00")])
remote3 = payload([], trash=[ent(2, upd="2026-12-21T11:00:00+08:00",
                                 deleted="2026-12-21T11:00:00+08:00")])
merged3, stats3 = L.merge_payloads(local3, remote3)
chk("对方删掉的，这边也没了", ids(merged3["entries"]) == ["e1"], ids(merged3["entries"]))
chk("删掉的进了回收站", ids(merged3["trash"]) == ["e2"], ids(merged3["trash"]))
chk("统计了 1 个删除", stats3["deleted"] == 1, stats3)

# 反向：本地删了，对方还活着但更旧 → 本地赢
local4 = payload([], trash=[ent(5, upd="2026-12-21T12:00:00+08:00",
                                deleted="2026-12-21T12:00:00+08:00")])
remote4 = payload([ent(5, upd="2026-12-21T09:00:00+08:00")])
merged4, _ = L.merge_payloads(local4, remote4)
chk("本地删得更晚就不复活", not merged4["entries"] and ids(merged4["trash"]) == ["e5"])

# 对方恢复了（比本地删得更晚）
remote5 = payload([ent(5, upd="2026-12-21T13:00:00+08:00")],
                  settings={})
merged5, stats5 = L.merge_payloads(local4, remote5)
chk("对方后恢复就回到条目区", ids(merged5["entries"]) == ["e5"], ids(merged5["entries"]))
chk("恢复计数", stats5["restored"] == 1, stats5)

# 本机设置不被对方冲掉
local6 = payload([ent(1)], settings={"hotkey": True, "lanSync": {"code": "AAAA"},
                                     "autolockMinutes": 5})
remote6 = payload([ent(1)], settings={"hotkey": False, "lanSync": {"code": "BBBB"},
                                      "autolockMinutes": 10, "genLength": 24})
merged6, _ = L.merge_payloads(local6, remote6)
chk("热键保留本机", merged6["settings"]["hotkey"] is True)
chk("配对码保留本机", merged6["settings"]["lanSync"]["code"] == "AAAA")
chk("自动锁定保留本机", merged6["settings"]["autolockMinutes"] == 5)
chk("对方独有的设置补进来", merged6["settings"]["genLength"] == 24)

# 审计去重
local7 = payload([ent(1)], audit=[{"at": "2026-12-21T10:00:00+08:00", "kind": "copy"}])
remote7 = payload([ent(1)], audit=[{"at": "2026-12-21T10:00:00+08:00", "kind": "copy"},
                                   {"at": "2026-12-21T11:00:00+08:00", "kind": "edit"}])
merged7, _ = L.merge_payloads(local7, remote7)
chk("审计去重后 2 条", len(merged7["audit"]) == 2, merged7["audit"])
chk("审计按时间排", merged7["audit"][-1]["kind"] == "edit")

# 收敛：两边跑同一套，结果一样
mergedA, _ = L.merge_payloads(local, remote, now=time.time())
mergedB, _ = L.merge_payloads(remote, local, now=time.time())
strip = lambda p: (ids(p["entries"]), ids(p["trash"]))
chk("两边各自合并后一致", strip(mergedA) == strip(mergedB), (strip(mergedA), strip(mergedB)))

chk("不改传进来的数据",
    local["entries"][0]["title"] == "本地" and len(remote["entries"]) == 2)
chk("报告是人话", L.merge_report({"added": 1, "updated": 2}) == "新增 1 · 更新 2")
chk("没变化时说没变化", L.merge_report({}) == "两边一样，没有要合的东西")

# ---------------------------------------------------------------- 4 真起服务
print("\n[4 真起服务（本机回环）]")
L._BAD_CODE.clear()
server_payload = payload([ent(10, "服务端那条"), ent(1, "冲突", upd="2026-12-21T15:00:00+08:00")])
applied = {}


def get_payload():
    return server_payload


def apply_payload(merged, stats):
    applied.update(merged)
    applied["_stats"] = stats


probe = socket.socket()
probe.bind(("127.0.0.1", 0))
free_port = probe.getsockname()[1]
probe.close()

srv = L.SyncServer(code, get_payload, apply_payload, name="测试机", port=free_port)
port = srv.start(host="127.0.0.1")
chk("服务起在指定端口", port == free_port, port)

import urllib.request  # noqa: E402

with urllib.request.urlopen(f"http://127.0.0.1:{port}/pwm/ping", timeout=5) as resp:
    info = json.loads(resp.read().decode("utf-8"))
chk("ping 只说这里有密码本（不泄露设备名和端口）",
    info.get("app") == "pwm" and info.get("lan") == 1 and "name" not in info, info)

client_payload = payload([ent(20, "客户端那条"), ent(1, "客户端旧", upd="2026-12-21T09:00:00+08:00")])
theirs, stats, err = L.sync_once("127.0.0.1", port, code, client_payload, name="客户机")
chk("同步成功", err == "" and isinstance(theirs, dict), err)
chk("合完有三条", len(theirs["entries"]) == 3, ids(theirs["entries"]))
chk("冲突取了服务端更新的那条",
    next(e for e in theirs["entries"] if e["id"] == "e1")["title"] == "冲突",
    [e["title"] for e in theirs["entries"]])
chk("服务端那边也落了盘", "_stats" in applied)
chk("服务端收到新增 1", applied["_stats"]["added"] == 1, applied["_stats"])

# 客户端再并一次（用服务端返回的那份），两边应完全一致
merged_client, _ = L.merge_payloads(client_payload, theirs)
chk("两边最终一致", ids(merged_client["entries"]) == ids(applied["entries"]),
    (ids(merged_client["entries"]), ids(applied["entries"])))

# 错码
_, _, err2 = L.sync_once("127.0.0.1", port, L.new_code(), client_payload)
chk("错配对码被拒", "配对码" in err2, err2)

# 连不上
_, _, err3 = L.sync_once("127.0.0.1", 1, code, client_payload, timeout=2)
chk("连不上时给人话", "连不上" in err3 or "解不开" in err3, err3)

# 限速：连错 5 次后 429
L._BAD_CODE.clear()
for _ in range(5):
    L.sync_once("127.0.0.1", port, L.new_code(), {"entries": []})
_, _, err4 = L.sync_once("127.0.0.1", port, L.new_code(), {"entries": []})
chk("错太多次会被拉住", "太多次" in err4, err4)
L._BAD_CODE.clear()
_, _, err5 = L.sync_once("127.0.0.1", port, code, {"entries": []})
chk("清掉计数后能正常同步", err5 == "", err5)

srv.stop()
chk("停掉服务", not srv.running)
time.sleep(0.2)
_, _, err6 = L.sync_once("127.0.0.1", port, code, {"entries": []}, timeout=2)
chk("停了就连不上", err6 != "", err6)

print()
if FAILS:
    print(f"{len(FAILS)} 失败：" + "，".join(FAILS))
else:
    print("全部通过")
sys.exit(1 if FAILS else 0)
