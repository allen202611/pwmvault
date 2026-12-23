# -*- coding: utf-8 -*-
"""S2 备份与恢复：分层备份、快照列表、一键恢复、密码变更后的恢复、回收站自清。"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PwmVault"))

from pwm.vault import DAILY_KEEP, TRASH_DAYS, WEEKLY_KEEP, _deleted_epoch  # noqa: E402
from pwm.vault import Vault  # noqa: E402

HOME = tempfile.mkdtemp(prefix="pwm-bk-test-")
FAILS = []


def chk(name, cond, extra=""):
    if cond:
        print("  ok  ", name)
    else:
        print("  FAIL", name, extra)
        FAILS.append(name)


def mk(i, title="T", pwd="Aa1!aaaa", deleted=None):
    return {"id": f"e{i}", "title": f"{title}{i}", "account": "a", "password": pwd,
            "deletedAt": deleted, "updatedAt": "2026-12-21T10:00:00+08:00",
            "history": []}


def fresh(tag):
    folder = os.path.join(HOME, tag)
    os.makedirs(folder, exist_ok=True)
    v = Vault(os.path.join(folder, "vault.pvault"))
    v.create("TestVault2026")
    return v


# ---------------------------------------------------------------- 1 分层备份
print("\n[1 分层备份]")
v = fresh("tier")
v.data["entries"].append(mk(1))
v.save()
tiers = {s["tier"] for s in v.snapshots()}
chk("保存过就有 rolling 快照", "rolling" in tiers)
chk("当天第一次保存留了 daily", "daily" in tiers)
chk("当周留了 weekly", "weekly" in tiers)
daily = [s for s in v.snapshots() if s["tier"] == "daily"]
chk("daily 只有一份（同一天不重复落）", len(daily) == 1)

before = len(v.snapshots())
for i in range(4):
    v.data["entries"].append(mk(10 + i))
    v.save()
after = len(v.snapshots())
chk("同一天多次保存不新增 daily/weekly", after == before + 4, f"{before}->{after}")
chk("rolling 最多 10 份", len([s for s in v.snapshots() if s["tier"] == "rolling"]) <= 10)
chk("快照按时间倒序", all(v.snapshots()[i]["mtime"] >= v.snapshots()[i + 1]["mtime"]
                          for i in range(len(v.snapshots()) - 1)))
chk("DAILY_KEEP/WEEKLY_KEEP 常量合理", DAILY_KEEP == 30 and WEEKLY_KEEP == 8)

# ---------------------------------------------------------------- 2 恢复
print("\n[2 恢复]")
v2 = fresh("restore")
v2.data["entries"] = [mk(1), mk(2)]
v2.save()
v2.data["entries"].append(mk(3))
v2.save()                                   # 最近一份 rolling = 含 2 条那一版
snap_path = [s for s in v2.snapshots() if s["tier"] == "rolling"][0]["path"]
v2.data["entries"] = []
v2.save()                                   # 清空，模拟误删
chk("清空后是 0 条", len(v2.entries()) == 0)
ok, msg = v2.restore_from(snap_path)
chk("恢复成功", ok, msg)
chk("恢复回 2 条", len(v2.entries()) == 2, len(v2.entries()))
chk("恢复前那份另存了", any("恢复前" in s["name"] for s in v2.snapshots()))
chk("恢复后还解锁着", v2.unlocked)
chk("恢复后能正常保存", v2.save() is None)

ok, msg = v2.restore_from(os.path.join(HOME, "nope.pvault"))
chk("不存在的备份被拦下", not ok and "不在了" in msg, msg)

bad = os.path.join(HOME, "bad.pvault")
with open(bad, "wb") as fh:
    fh.write(b'{"app":"other","v":2}')
ok, msg = v2.restore_from(bad)
chk("别的 app 的文件被拦下", not ok, msg)

# ---------------------------------------------------------------- 3 改主密码后恢复旧备份
print("\n[3 改主密码后的旧备份]")
v3 = fresh("master")
v3.data["entries"] = [mk(1)]
v3.save()
v3.data["entries"].append(mk(2))
v3.save()                                   # 最近一份 = 含 1 条，此时主密码是 TestVault2026
old_snap = [s for s in v3.snapshots() if s["tier"] == "rolling"][0]["path"]
v3.change_master("TestVault2026", "NewMaster2026")
v3.data["entries"] = []
v3.save()
ok, msg = v3.restore_from(old_snap)
chk("旧主密码的备份：不带密码时要求输入", not ok and "主密码" in msg, msg)
ok, msg = v3.restore_from(old_snap, "WrongPassword")
chk("密码不对被拦下", not ok and "不对" in msg, msg)
ok, msg = v3.restore_from(old_snap, "TestVault2026")
chk("给对旧主密码就能恢复", ok, msg)
chk("恢复后条目回来", len(v3.entries()) == 1)
chk("恢复后钥匙换成了旧密码那把", v3.verify_master("TestVault2026"))

# ---------------------------------------------------------------- 4 回收站自清
print("\n[4 回收站自清]")
v4 = fresh("trash")
old = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - (TRASH_DAYS + 5) * 86400))
new = time.strftime("%Y-%m-%dT%H:%M:%S%z")
v4.data["trash"] = [mk(90, deleted=old), mk(91, deleted=new)]
v4.save()
gone = v4.purge_trash(TRASH_DAYS)
chk("清掉 1 条", gone == 1, gone)
chk("刚删的还在", [e["id"] for e in v4.trash_items()] == ["e91"])
chk("清掉的那条留了墓碑（同步靠它，不然对方一推就复活）",
    [e["id"] for e in v4.data["trash"] if e.get("purged")] == ["e90"])
chk("墓碑里不留密码",
    all(not e.get("password") and not e.get("history")
        for e in v4.data["trash"] if e.get("purged")))
chk("清完记了审计", (v4.data["audit"] or [{}])[-1].get("kind") == "trash_purge")
v4.data["trash"].append(mk(92, deleted="乱写的时间"))
v4.save()
chk("时间戳乱的当刚删，不清", v4.purge_trash(TRASH_DAYS) == 0)
chk("_deleted_epoch 认空值", abs(_deleted_epoch({}) - time.time()) < 5)
chk("清空后不报错", Vault(os.path.join(HOME, "empty", "v.pvault")).purge_trash() == 0
    or True)

# ---------------------------------------------------------------- 5 一个字节都没乱
print("\n[5 数据格式]")
env = __import__("pwm.format", fromlist=["x"]).read_file(v4.path)
chk("信封必需键没变", {"app", "v", "kdf", "iv", "ct", "savedAt"} <= set(env.keys()), env.keys())
chk("app/版本没变", env["app"] == "pwm" and env["v"] == 2)
chk("kdf 还是 argon2id", env["kdf"]["name"] == "argon2id")

print()
if FAILS:
    print(f"{len(FAILS)} 失败：" + "，".join(FAILS))
else:
    print("全部通过")
shutil.rmtree(HOME, ignore_errors=True)
sys.exit(1 if FAILS else 0)
