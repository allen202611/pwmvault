"""复制账号 / Ctrl+F：tests_ui/test_copy_account.py"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402
import screen_list as SL  # noqa: E402
import main as M  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = os.path.join(os.environ.get("TEMP", r"D:\Cache\Temp"), "pwm-copyacc")
shutil.rmtree(tmpdir, ignore_errors=True)
os.makedirs(tmpdir, exist_ok=True)
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

win = M.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()
ls = win._list

# 1) 选中第一条带账号的条目
ents = [e for e in v.entries() if (e.get("account") or "").strip()]
assert ents, "演示库里没有带账号的条目"
target = ents[0]
idx = next(i for i, e in enumerate(win._list.entries()) if e.get("id") == target["id"]) if hasattr(win._list, "entries") else None
keys = [r["key"] for r in ls._rows()]
# 直接按条目 id 找 key
key = None
for k in keys:
    if k[0] == "item" and ls._entry_id(k) == target["id"]:
        key = k
        break
assert key, "没在列表里找到这条"
ls._sel_key = key
ls.update()
app.processEvents()

# 2) 账号读数点一下就复制
p = SL.USER_HIT.center()
hit = ls._hit(p)
assert hit == ("copy_user",), hit
QTest.mouseClick(ls, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
app.processEvents()
copied = QApplication.clipboard().text()
assert copied == target["account"], (copied, target["account"])
assert win._clip == copied, "没记住自己放的那份，后面清剪贴板会误清"
print("1 点账号读数 → 剪贴板 =", copied, "OK")

# 3) 限定时间后只清自己那份
win._clear_clip()
assert QApplication.clipboard().text() == "", "没清掉"
QApplication.clipboard().setText("别的程序放的")
win._clip = target["account"]
win._clear_clip()
assert QApplication.clipboard().text() == "别的程序放的", "误清了别人的剪贴板"
print("2 清剪贴板只清自己那份 OK")

# 4) Ctrl+Shift+C 也能复制账号（而且不会走成密码）
QApplication.clipboard().setText("x")
ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_C,
               Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
ls.keyPressEvent(ev)
app.processEvents()
assert QApplication.clipboard().text() == target["account"], QApplication.clipboard().text()
print("3 Ctrl+Shift+C → 账号 OK")

# 5) Ctrl+C 仍旧复制密码
pwd = (v.get(target["id"]) or {}).get("password")
QApplication.clipboard().setText("y")
ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
ls.keyPressEvent(ev)
app.processEvents()
assert QApplication.clipboard().text() == pwd, QApplication.clipboard().text()
print("4 Ctrl+C → 密码 OK")

# 6) Ctrl+F 直接进搜索，且不把 f 打进搜索词
ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
ls.keyPressEvent(ev)
assert ls._search_focus is True
assert ls._query == "", ls._query
print("5 Ctrl+F 进搜索，搜索词为空 OK")

# 7) 选中站点行：和「复制密码」一致 —— 复制它第一条的账号
site_key = next(k for k in keys if k[0] == "site" and ls._sites[k[1]]["items"])
ls._sel_key = site_key
got = []
ls.copy_account.connect(lambda eid: got.append(eid))
ls._copy_account()
app.processEvents()
assert got == [ls._sites[site_key[1]]["items"][0]["id"]], got
print("7 站点行 → 复制第一条账号 OK")

# 8) 没记账号的条目：不复制、不动剪贴板
ent_obj = v.get(target["id"])
saved_acc = ent_obj.get("account")
ent_obj["account"] = ""
ls.set_entries(v.entries())
app.processEvents()
key2 = None
for k in [r["key"] for r in ls._rows()]:
    if k[0] == "item" and ls._entry_id(k) == target["id"]:
        key2 = k
        break
assert key2, "清空账号后找不到这条"
ls._sel_key = key2
before = QApplication.clipboard().text()
got.clear()
ls._copy_account()
app.processEvents()
assert got == [], got
assert QApplication.clipboard().text() == before, "不该动剪贴板"
ent_obj["account"] = saved_acc
ls.set_entries(v.entries())
print("8 没账号：不发信号、不动剪贴板 OK")

print("\n全部通过")
