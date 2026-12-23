import os, shutil, sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from PySide6.QtWidgets import QApplication

app = QApplication([])

from pwm.vault import Vault
import screen_io as SIO
SIO.load_system_fonts()
import screen_edit as SE

src = r"C:\Users\13069\AppData\Local\PwmVault-Dev\demo-data\vault.pvault"
dst = os.path.join(r"D:\Cache\pwm-shot-home", "PwmVault", "vault.pvault")
shutil.copy2(src, dst)
v = Vault(dst)
v.load()
v.unlock("demo123")

pan = SE.EditPanel()
pan.set_gen_len(24)
ents = v.entries()
pan.set_entry(ents[0] if ents else None)
pan.show()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v114_edit.png", "PNG")
print("edit ->", r"D:\PwmVault\repo\shots\v114_edit.png")

pan._gen_password()
pan.update()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v115_gen24.png", "PNG")
print("gen", len(pan._edits["password"].text()), "位 ->", r"D:\PwmVault\repo\shots\v115_gen24.png")
