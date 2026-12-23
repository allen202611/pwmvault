import os, shutil, sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from pwm.vault import Vault

home = r"D:\Cache\pwm-shot-home"
dst = os.path.join(home, "PwmVault", "vault.pvault")
src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")
s = v.data.setdefault("settings", {})
s["hotkey"] = True
s["revealSeconds"] = 30
v.save()
print("hotkey =", s["hotkey"], "entries", len(v.entries()))
