import os, shutil, sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from PySide6.QtWidgets import QApplication
app = QApplication([])

from pwm.vault import Vault
import screen_settings as SS
import screen_io as SIO
SIO.load_system_fonts()

src = r"C:\Users\13069\AppData\Local\PwmVault-Dev\demo-data\vault.pvault"
dst = os.path.join(r"D:\Cache\pwm-shot-home", "PwmVault", "vault.pvault")
shutil.copy2(src, dst)
v = Vault(dst)
v.load()
v.unlock("demo123")

pan = SS.SettingsPanel()
pan.load(v.data.get("settings") or {}, autostart=False)
pan.set_trash_count(len(v.data.get("trash") or []))
pan.show()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v105_settings8.png", "PNG")
print("panel", SS.PANEL, "rows", len(SS.ROWS))
print("values", pan._values)
print("->", r"D:\PwmVault\repo\shots\v105_settings8.png")
