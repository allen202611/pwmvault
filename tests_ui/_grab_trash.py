import os, shutil, sys, tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from PySide6.QtWidgets import QApplication
app = QApplication([])

from pwm.vault import Vault
import screen_io as SIO
SIO.load_system_fonts()
import screen_trash as ST

src = r"C:\Users\13069\AppData\Local\PwmVault-Dev\demo-data\vault.pvault"
home = r"D:\Cache\pwm-shot-home"
dst = os.path.join(home, "PwmVault", "vault.pvault")
shutil.copy2(src, dst)
v = Vault(dst)
v.load()
v.unlock("demo123")

# 塞三条到回收站，看看多行排布
if len(v.data.get("trash") or []) < 3:
    ents = v.data.get("entries") or []
    for e in ents[-3:]:
        e = dict(e)
        e["deletedAt"] = "2026-12-21T12:30:00"
        v.data.setdefault("trash", []).append(e)
    v.data["entries"] = [e for e in ents[:-3]]
    v.save()

pan = ST.TrashPanel(v)
pan.show()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v103_trash_del.png", "PNG")
print("rows", len(pan.rows()), "->", r"D:\PwmVault\repo\shots\v103_trash_del.png")

# 二次确认态
pan._armed_one = str(pan.rows()[0].get("id"))
pan._armed_one_at = 1e18
pan._say("再点一次就彻底删掉，不能恢复", True)
pan.update()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v104_trash_arm.png", "PNG")
print("armed ->", r"D:\PwmVault\repo\shots\v104_trash_arm.png")
