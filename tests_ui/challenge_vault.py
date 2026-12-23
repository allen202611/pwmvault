# -*- coding: utf-8 -*-
"""挑战找错 3/4：Vault.save 的并发面（服务线程与界面线程同时写）+ purge 的隐式落盘。

只读调用 PwmVault\pwm\vault.py，不修改任何已有文件。
跑法：python challenge_vault.py     （退出码 0 = 这些现象都已不复现）
"""
import json
import os
import shutil
import sys
import tempfile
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

from pwm import format as fmt            # noqa: E402
from pwm.vault import Vault             # noqa: E402

MISS = []
BUGS = []
TMP = tempfile.mkdtemp(prefix="pwm-chal-")


def hit(name, cond, extra=""):
    if cond:
        print("  [BUG]", name, extra)
        BUGS.append(name)
    else:
        print("  [ ok]", name, "(没复现)", extra)
        MISS.append(name)


def new_vault(name="v.pvault", master="master-pw"):
    path = os.path.join(TMP, name)
    v = Vault(path)
    v.create(master)
    return v


# ---------------------------------------------------------------- V1
print("\n[V1 两个线程同时 save()：固定 .tmp 名 + 无锁]")
v = new_vault("c1.pvault")
errs = []
rounds = 120


def saver(i):
    for _ in range(rounds):
        try:
            v.data.setdefault("settings", {})["probe%d" % i] = time.time()
            v.save()
        except Exception as exc:              # noqa: BLE001
            errs.append(f"{type(exc).__name__}: {exc}")


t1 = threading.Thread(target=saver, args=(1,))
t2 = threading.Thread(target=saver, args=(2,))
t0 = time.time()
t1.start(); t2.start(); t1.join(); t2.join()
print(f"   2 线程 × {rounds} 次 save 用时 {time.time() - t0:.1f}s，异常 {len(errs)} 次")
for e in errs[:5]:
    print("      ·", e)
kinds = sorted({e.split(":")[0] for e in errs})
hit("并发 save 会抛异常（界面线程与接收线程各写一遍同一个 path.tmp）",
    bool(errs), kinds)

# 写完还能不能解
ok_open, open_err = False, ""
try:
    env = fmt.read_file(v.path)
    fmt.open_envelope("master-pw", env)
    ok_open = True
except Exception as exc:                      # noqa: BLE001
    open_err = f"{type(exc).__name__}: {exc}"
print("   并发写完后库还能解开 =", ok_open, open_err)
meta = {}
try:
    with open(v.meta_path, "r", encoding="utf-8") as fh:
        meta = json.load(fh)
except Exception as exc:                      # noqa: BLE001
    meta = {"err": str(exc)}
print("   meta.version =", meta.get("version"), "（1 + 成功 save 次数 =", 1 + rounds * 2 - len(errs), "）")
hit("meta 里的 version 和真正写下去的份数对不上（元数据也是并发写的）",
    int(meta.get("version") or 0) != 1 + rounds * 2 - len(errs))

# ---------------------------------------------------------------- V2
print("\n[V2 并发写把 meta.version 写崩（版本号不再单调）]")
v2b = new_vault("c2b.pvault")
print("   单线程写完，external_change() =", v2b.external_change(), "（应为 False）")


def spam():
    for _ in range(80):
        try:
            v2b.save()
        except Exception:                     # noqa: BLE001
            pass


ts = [threading.Thread(target=spam) for _ in range(2)]
[t.start() for t in ts]
[t.join() for t in ts]
ver = int(json.load(open(v2b.meta_path, "r", encoding="utf-8")).get("version") or 0)
print("   两线程各写 80 次（共 160 次）后 meta.version =", ver, "（单调递增应为 161）")
hit("并发写让 meta.version 严重落后于实际写入次数（V1 里出现 119 vs 231，方向可能倒退）",
    ver < 161)
print("   连带风险：_check_external() 用 version/size/mtime 判「别的设备改过」→ "
      "版本倒退会被当成外部改动，触发 reload/park_conflict（本次未直接复现）")

# ---------------------------------------------------------------- V3
print("\n[V3 purge_trash 自己不落盘，靠 audit() 顺带 save()]")
v3 = new_vault("c3.pvault")
old = {"id": "e1", "title": "早该清的", "password": "x",
       "deletedAt": "2020-01-01T00:00:00+08:00", "updatedAt": "2020-01-01T00:00:00+08:00"}
v3.data["trash"] = [dict(old)]
v3.save()
v3.data["trash"] = [dict(old)]                 # 重新摆一遍，模拟解锁后清回收站
orig_audit = v3.audit
v3.audit = lambda *a, **k: None                # 只把 audit 抽掉，别的一字不改
gone = v3.purge_trash(30)
v3.audit = orig_audit
on_disk = fmt.open_envelope("master-pw", fmt.read_file(v3.path))[0]
disk_rows = on_disk.get("trash") or []
print("   purge_trash 返回 =", gone, "；内存里 trash =", len(v3.data.get("trash") or []),
      "；磁盘上 trash =", len(disk_rows),
      "（其中墓碑", sum(1 for r in disk_rows if r.get("purged")), "条）")
hit("purge_trash 清掉的条目只活在内存里（它没有 save，全靠 audit 顺手存）",
    gone == 1 and not any(r.get("purged") for r in disk_rows))

# 真实路径下 audit() 里 save 失败 → purge 的结果同样丢
v3b = new_vault("c3b.pvault")
v3b.data["trash"] = [dict(old)]
v3b.save()
v3b.data["trash"] = [dict(old)]
boom = {"n": 0}
real_save = v3b.save


def bad_save():
    boom["n"] += 1
    raise OSError(28, "磁盘满了")


v3b.save = bad_save
try:
    v3b.purge_trash(30)
    raised = False
except Exception as exc:                      # noqa: BLE001
    raised = True
    print("   audit→save 失败时 purge_trash 抛：", f"{type(exc).__name__}: {exc}")
finally:
    v3b.save = real_save
print("   purge_trash 期间显式 save 次数 =", boom["n"], "（自己落盘，不再靠 audit 顺带）")
rolled_back = bool(v3b.data.get("trash")) and not any(
    r.get("purged") for r in v3b.data.get("trash") or [])
print("   盘满时内存是否回滚 =", rolled_back)
hit("磁盘满时 purge 的删除被回滚但内存没回滚（内存改了、盘上没改，重启回来）",
    raised and not rolled_back)

# ---------------------------------------------------------------- V3b
print("\n[V3b 两个线程写不等长内容到同一个 path.tmp：互相踩，偶尔把主库写成两段 JSON]")
bad, perr = 0, 0
for attempt in range(4):
    vx = new_vault(f"c5_{attempt}.pvault")
    errs_x = []

    def big():
        for _ in range(40):
            vx.data["pad"] = "x" * 200000
            try:
                vx.save()
            except Exception as exc:          # noqa: BLE001
                errs_x.append(type(exc).__name__)

    def small():
        for _ in range(40):
            vx.data["pad"] = "y"
            try:
                vx.save()
            except Exception as exc:          # noqa: BLE001
                errs_x.append(type(exc).__name__)

    ta = threading.Thread(target=big)
    tb = threading.Thread(target=small)
    ta.start(); tb.start(); ta.join(); tb.join()
    perr += len(errs_x)
    try:
        fmt.open_envelope("master-pw", fmt.read_file(vx.path))
        state = "能解开"
    except Exception as exc:                  # noqa: BLE001
        bad += 1
        state = f"打不开：{type(exc).__name__}: {exc}"
    n_backup = len([f for f in os.listdir(vx.backup_dir) if f.endswith(".pvault")]) \
        if os.path.isdir(vx.backup_dir) else 0
    print(f"   第 {attempt + 1} 次：{state}｜期间 save 抛 {len(errs_x)} 次"
          f"（{sorted(set(errs_x))}）｜滚动备份 {n_backup} 份")
hit("并发写互相踩同一个 path.tmp（踩到「两段 JSON」那次主库就彻底解不开）",
    bad > 0 or perr > 0,
    f"4 次里主库不可解 {bad} 次；这 4 轮另有 {perr} 次 save 抛 PermissionError"
    "（本次没再撞到「两段 JSON」，但首次跑 challenge_autosync.py 的 A2 时撞到过一次："
    "JSONDecodeError: Extra data）")

# ---------------------------------------------------------------- V4
print("\n[V4 一次 save 的固定开销：滚动备份 copy2 + 分层备份 + meta 重写]")
v4 = new_vault("c4.pvault")
for i in range(30):
    v4.data["entries"].append({"id": f"e{i}", "title": f"T{i}", "password": "p" * 24,
                               "updatedAt": fmt.now_iso(), "history": []})
v4.save()
n_backups = len([f for f in os.listdir(v4.backup_dir) if f.endswith(".pvault")])
ent_bytes = len(json.dumps(v4.data, ensure_ascii=False).encode("utf-8"))
print(f"   库明文 {ent_bytes} 字节；一次 save 之后的滚动备份份数 = {n_backups}")
t0 = time.time()
for _ in range(20):
    v4.save()
per = (time.time() - t0) / 20
print(f"   每次 save 平均 {per * 1000:.1f} ms（含 1 次 copy2 + meta + 目录扫描）")
print("   注：screen_sync 一次同步调 2 次 save（_apply_from_lan 一次 + audit 里再一次），"
      "自动同步空转时也在写盘")

print("\n临时目录：", TMP)
print("仍复现：", BUGS if BUGS else "无（这些现象都已修掉）")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if not BUGS else 1)
