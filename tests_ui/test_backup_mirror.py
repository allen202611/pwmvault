"""落盘镜像（巧手/Mindreach 通道）离屏测试。

覆盖：
    1  固定文件名 / 多库编号（vault.pvault → pwm-backup.json，vault-2.pvault → pwm-backup-2.json）
    2  原子写：镜像与主库字节一致、无半个文件 / 无临时残留
    3  开关 mirrorEnabled 生效（关闭后不落镜像）
    4  1 秒内重复保存节流（不重写镜像）
    5  vaultId 生成 / 保持 / 重开保留 / 旧信封补写
    6  审计主体落库前转 fp:<sha256 前 8 位>，原始名不落库（库内审计 + 文件审计）
    7  闭环：种子条目入库 → 保存 → 镜像 → 按 v2 信封解开，六键齐全、无明文
    8  异常路径（目标目录不可写）不影响主保存

测试全程只写 tempfile：PWM_MIRROR_DIR 指到临时目录，LOCALAPPDATA 也重定向。

跑法：
  $env:QT_QPA_PLATFORM='offscreen'; python tests_ui\\test_backup_mirror.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

# 真实用户目录一律不许碰：先重定向再导入任何会读写偏好的模块
TMP = tempfile.mkdtemp(prefix="pwm-mirror-test-")
os.environ["LOCALAPPDATA"] = TMP
os.environ["APPDATA"] = TMP
MIRROR_DIR = os.path.join(TMP, "mirror")
os.environ["PWM_MIRROR_DIR"] = MIRROR_DIR

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from pwm import audit as audit_mod  # noqa: E402
from pwm import format as fmt  # noqa: E402
from pwm.vault import Vault  # noqa: E402
import backup_mirror  # noqa: E402
import demo_lib  # noqa: E402

PASS = 0
FAIL: list[str] = []


def chk(name: str, cond: bool, extra: str = "") -> None:
    global PASS
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL {name} {extra}")


# 偏好走内存字典，不碰真实 ui.json
PREFS = {"mirrorEnabled": True, "mirrorDir": ""}
backup_mirror.get_pref = lambda key, default=None: PREFS.get(key, default)
backup_mirror.set_pref = lambda key, value: PREFS.__setitem__(key, value)


def sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def fresh_home(tag: str) -> str:
    home = os.path.join(TMP, tag)
    os.makedirs(home, exist_ok=True)
    return home


def make_vault(home: str, name: str, master: str) -> Vault:
    v = Vault(os.path.join(home, name))
    v.create(master)
    v.unlock(master)
    return v


def clear_mirror_dir() -> None:
    shutil.rmtree(MIRROR_DIR, ignore_errors=True)
    os.makedirs(MIRROR_DIR, exist_ok=True)


REQUIRED_KEYS = {"app", "v", "kdf", "iv", "ct", "savedAt"}
MASTER_A = "master-alpha-2026"
MASTER_B = "master-beta-2026"
MASTER_C = "master-gamma-2026"

# ---------------------------------------------------------------- 1 文件名 / 多库编号
print("\n[1] 固定文件名与多库编号")
clear_mirror_dir()
home = fresh_home("home")
mirror = backup_mirror.Mirror()
v1 = make_vault(home, "vault.pvault", MASTER_A)
v2 = make_vault(home, "vault-2.pvault", MASTER_B)
v1.attach_mirror(mirror)
v2.attach_mirror(mirror)
v1.save()
v2.save()

files = sorted(os.listdir(MIRROR_DIR))
chk("vault.pvault → pwm-backup.json", "pwm-backup.json" in files, files)
chk("vault-2.pvault → pwm-backup-2.json", "pwm-backup-2.json" in files, files)

mp1 = os.path.join(MIRROR_DIR, "pwm-backup.json")
mp2 = os.path.join(MIRROR_DIR, "pwm-backup-2.json")
chk("镜像与主库字节一致（未重新序列化）", sha(mp1) == sha(v1.path) and sha(mp2) == sha(v2.path))
leftover = [f for f in files if f.endswith(".tmp")]
chk("没有临时文件残留（读不到半个 JSON）", not leftover, leftover)

env1 = json.load(open(mp1, encoding="utf-8"))
chk("镜像信封六键齐全", REQUIRED_KEYS <= set(env1), sorted(env1))
chk("kdf 参数口径未变",
    env1["kdf"]["name"] == "argon2id" and env1["kdf"]["m"] == 65536
    and env1["kdf"]["t"] == 3 and env1["kdf"]["p"] == 1
    and len(fmt.b64d(env1["kdf"]["salt"])) == 16)

# ---------------------------------------------------------------- 2 开关生效
print("\n[2] 开关 mirrorEnabled")
clear_mirror_dir()
PREFS["mirrorEnabled"] = False
v1.save()
chk("关闭后不落任何镜像", os.listdir(MIRROR_DIR) == [], os.listdir(MIRROR_DIR))
PREFS["mirrorEnabled"] = True

# ---------------------------------------------------------------- 3 节流
print("\n[3] 1 秒内重复保存节流")
clear_mirror_dir()
mirror2 = backup_mirror.Mirror()
v1.attach_mirror(mirror2)
v1.save()
mt = os.stat(mp1).st_mtime_ns
v1.save()  # 1 秒内再次保存：应被节流跳过
chk("节流后镜像不被重写", os.stat(mp1).st_mtime_ns == mt, (mt, os.stat(mp1).st_mtime_ns))

# ---------------------------------------------------------------- 4 vaultId
print("\n[4] vaultId 生成 / 保持 / 重开 / 旧信封补写")
vid = v1.data["vaultId"]
chk("新库生成 8 位小写 hex vaultId", bool(re.fullmatch(r"[0-9a-f]{8}", vid)), vid)
env_disk = fmt.read_file(v1.path)
chk("信封顶层同步 vaultId", env_disk.get("vaultId") == vid)
v1.save()
chk("再次保存 vaultId 不变", v1.data["vaultId"] == vid)
v1b = Vault(v1.path)
v1b.unlock(MASTER_A)
chk("重开后 vaultId 保留", v1b.data["vaultId"] == vid)

# 旧信封（无 vaultId）：照样能开，保存后补写进信封顶层
old_home = fresh_home("old")
old_path = os.path.join(old_home, "vault.pvault")
payload = {"schema": 1, "entries": [], "settings": {}, "audit": [], "trash": []}
env_old, _ = fmt.seal("old-master-2026", payload)
fmt.write_file_atomic(old_path, env_old)
vo = Vault(old_path)
vo.unlock("old-master-2026")
chk("旧信封（无 vaultId）能打开", vo.data is not None)
chk("解锁后补出 vaultId", bool(re.fullmatch(r"[0-9a-f]{8}", vo.data["vaultId"])))
vo.save()
env_after = fmt.read_file(old_path)
chk("保存后信封顶层写入 vaultId", env_after.get("vaultId") == vo.data["vaultId"])
chk("旧信封六键没被改动", REQUIRED_KEYS <= set(env_after))

# ---------------------------------------------------------------- 5 审计 fp 形态
print("\n[5] 审计主体指纹化")
v1.audit("fill", "github.com", "ok", subject="qiaoshou-unit")
row = v1.data["audit"][-1]
expect = "fp:" + hashlib.sha256("qiaoshou-unit".encode("utf-8")).hexdigest()[:8]
chk("库内审计 subject 为 fp 指纹", row["subject"] == expect, row["subject"])
chk("库内审计不含原始主体名", "qiaoshou-unit" not in json.dumps(row, ensure_ascii=False))

log_path = os.path.join(TMP, "audit.jsonl")
alog = audit_mod.AuditLog(log_path)
alog.write("qiaoshou-unit", "fill", "ok")
line = open(log_path, encoding="utf-8").read().strip()
who = json.loads(line)["who"]
chk("文件审计 who 也是 fp 指纹", who == expect, who)
chk("文件审计不含原始主体名", "qiaoshou-unit" not in line)

# ---------------------------------------------------------------- 6 闭环：19 条目 → 镜像 → v2 解开
print("\n[6] 闭环：19 条目入库 → 镜像 → 按 v2 打开")
clear_mirror_dir()
demo_home = fresh_home("demo")
vd = Vault(os.path.join(demo_home, "vault.pvault"))
vd.create("demo-master-2026")
vd.unlock("demo-master-2026")

# 19 个模板条目：唯一 id / 标题 / 账号，密码只在主库明文
seed = demo_lib.seed_entries(fmt.now_iso())
entries = []
for i in range(19):
    tpl = dict(seed[i % len(seed)])
    tpl["id"] = "%012x" % i
    tpl["title"] = f"模板条目 {i:02d}"
    tpl["account"] = f"user{i:02d}@example.dev"
    tpl["password"] = f"Demo!Pass#{i:02d}zz"
    entries.append(tpl)
for e in entries:
    vd.upsert(e)
mirror3 = backup_mirror.Mirror()
vd.attach_mirror(mirror3)
vd.save()

mp_demo = os.path.join(MIRROR_DIR, "pwm-backup.json")
chk("镜像文件已生成", os.path.exists(mp_demo))
env_m = fmt.read_file(mp_demo)
chk("闭环：镜像六键齐全", REQUIRED_KEYS <= set(env_m), sorted(env_m))
payload_m, _ = fmt.open_envelope("demo-master-2026", env_m)
chk("闭环：镜像能按 v2 解开 19 条", len(payload_m["entries"]) == len(entries),
    len(payload_m["entries"]))
chk("闭环：首条标题对得上", payload_m["entries"][0]["title"] == entries[0]["title"])
raw = open(mp_demo, "rb").read()
chk("镜像里没有明文密码", b"Demo!Pass#00zz" not in raw)
chk("AAD / app / v 口径冻结",
    fmt.AAD == b"pwm-v2" and fmt.APP == "pwm" and fmt.VERSION == 2)

# ---------------------------------------------------------------- 7 异常路径不影响主保存
print("\n[7] 目标目录不可写不影响主保存")
blocker = os.path.join(TMP, "blocker-file")
open(blocker, "w").close()
PREFS["mirrorDir"] = blocker
os.environ.pop("PWM_MIRROR_DIR", None)   # 让 pref 的坏目录生效
bad = backup_mirror.Mirror()
v3 = make_vault(home, "vault-3.pvault", MASTER_C)
v3.attach_mirror(bad)
raised = False
try:
    v3.save()
except Exception:
    raised = True
chk("镜像失败不抛异常、不挡主保存", not raised)
v3b = Vault(v3.path)
v3b.unlock(MASTER_C)
chk("主库完好可解", len(v3b.entries()) == 0)
os.environ["PWM_MIRROR_DIR"] = MIRROR_DIR
PREFS["mirrorDir"] = ""

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n通过 {PASS} 项，失败 {len(FAIL)} 项")
if FAIL:
    print("失败项：" + "、".join(FAIL))
raise SystemExit(1 if FAIL else 0)
