"""回收站单条彻底删：tests_ui/test_purge_one.py"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402
import screen_trash as ST  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = os.path.join(os.environ.get("TEMP", r"D:\Cache\Temp"), "pwm-purgeone")
shutil.rmtree(tmpdir, ignore_errors=True)
os.makedirs(tmpdir, exist_ok=True)
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

# 造 3 条回收站数据
ents = v.data.get("entries") or []
for e in ents[-3:]:
    e2 = dict(e)
    e2["deletedAt"] = "2026-12-21T12:00:00"
    v.data.setdefault("trash", []).append(e2)
v.data["entries"] = ents[:-3]
v.save()

pan = ST.TrashPanel(v)
pan.show()
app.processEvents()

# 1) 不存在的 id
ok, msg = pan.purge_one("nope")
assert ok is False and "不在回收站" in msg, msg
print("1 不存在的 id：", msg, "OK")

# 2) 真删一条（只掉这条，别的还在）
before = len(pan.rows())
target = str(pan.rows()[0].get("id"))
title = pan.rows()[0].get("title")
n_entries = len(v.data.get("entries") or [])
ok, msg = pan.purge_one(target)
assert ok is True, msg
assert len(pan.rows()) == before - 1
assert not any(str(e.get("id")) == target for e in v.trash_items()), "彻底删后不该还能看到"
assert len(v.data.get("entries") or []) == n_entries, "彻底删不该往列表里加"
print("2 删一条：", msg, f"剩下 {len(pan.rows())} 条 OK")

# 3) 落盘了：重开库还少这一条
v.save()
v2 = Vault(dst)
v2.load()
v2.unlock("demo123")
assert not any(str(e.get("id")) == target for e in v2.trash_items())
print("3 重开库：还是少这条 OK")

# 4) 审计里有 purge 记录
kinds = [a.get("kind") for a in (v2.data.get("audit") or [])]
assert "purge" in kinds, kinds[-5:]
print("4 审计 kind 含 purge OK")

# 5) 点击流：第一次只上膛，第二次才删
pan2 = ST.TrashPanel(v2)
pan2.show()
app.processEvents()
i = 0
p = pan2._del_rect(i).center()
QTest.mouseClick(pan2, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
app.processEvents()
n_now = len(pan2.rows())
assert n_now == len(v2.trash_items()), "一下不该删掉"
assert pan2._armed_one is not None, "没上膛"
assert not pan2._msg_red or "再点一次" in pan2._msg, pan2._msg
print("5a 第一下：上膛，没删，提示 =", pan2._msg, "OK")

QTest.mouseClick(pan2, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
app.processEvents()
assert len(pan2.rows()) == n_now - 1, "第二下没用"
assert pan2._armed_one is None
print("5b 第二下：真删了，剩", len(pan2.rows()), "条，提示 =", pan2._msg, "OK")

# 6) 换一条上膛：不能拿上一发的确认直接删
while len([e for e in (v2.data.get("trash") or []) if not e.get("purged")]) < 2:
    e = dict((v2.data.get("entries") or [{}])[0])
    e["id"] = "pad-" + str(len(v2.data.get("trash") or []))
    e["deletedAt"] = "2026-12-21T12:00:00"
    v2.data.setdefault("trash", []).append(e)
pan3 = ST.TrashPanel(v2)
pan3.show()
app.processEvents()
a = pan3._del_rect(0).center()
b = pan3._del_rect(1).center()
QTest.mouseClick(pan3, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
app.processEvents()
n0 = len(pan3.rows())
QTest.mouseClick(pan3, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)
app.processEvents()
assert len(pan3.rows()) == n0, "换行不该直接删"
assert "换成这一条" in pan3._msg, pan3._msg
print("6 换条上膛：不误删，提示 =", pan3._msg, "OK")

# 7) 过 3 秒自动松膛
pan3._armed_one_at = time.time() - 1
QTest.mouseClick(pan3, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 pan3._del_rect(0).center())
app.processEvents()
assert len(pan3.rows()) == n0, "过期了还删"
print("7 超时松膛：不删 OK")

print("\n全部通过")
