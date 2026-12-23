import os, shutil, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\app"); sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
app = QApplication([])
from pwm.vault import Vault
import screen_trash as ST

src = r"C:\Users\13069\AppData\Local\PwmVault-Dev\demo-data\vault.pvault"
d = r"D:\Cache\Temp\pwm-dbg"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
dst = os.path.join(d, "vault.pvault"); shutil.copy2(src, dst)
v = Vault(dst); v.load(); v.unlock("demo123")
ents = v.data.get("entries") or []
for e in ents[-2:]:
    e2 = dict(e); e2["deletedAt"] = "2026-12-21T12:00:00"
    v.data.setdefault("trash", []).append(e2)
v.data["entries"] = ents[:-2]
v.save()

pan = ST.TrashPanel(v); pan.show(); app.processEvents()
print("rows", len(pan.rows()), "panel", pan.PANEL)
for i in range(2):
    r = pan._del_rect(i)
    print(i, "del", r, "center", r.center(), "hit_row ->", pan._hit_row(r.center()), "row", pan._row_rect(i))

a = pan._del_rect(0).center(); b = pan._del_rect(1).center()
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
app.processEvents()
print("after a: armed=", pan._armed_one, "msg=", pan._msg, "rows=", len(pan.rows()))
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)
app.processEvents()
print("after b: armed=", pan._armed_one, "msg=", pan._msg, "rows=", len(pan.rows()))
