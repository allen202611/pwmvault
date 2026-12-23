import os, shutil, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\app"); sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
app = QApplication([])
from pwm.vault import Vault
import main as M

src = r"C:\Users\13069\AppData\Local\PwmVault-Dev\demo-data\vault.pvault"
d = r"D:\Cache\Temp\pwm-esc"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
dst = os.path.join(d, "vault.pvault"); shutil.copy2(src, dst)
v = Vault(dst); v.load(); v.unlock("demo123")

win = M.AppWindow(v); win.show(); win.show_list(animate=False); app.processEvents()
win.open_settings(); app.processEvents()
print("设置打开", win._settings.isVisible(), "列表", win._list.isVisible())
QTest.keyClick(win._settings, Qt.Key.Key_Escape)
app.processEvents()
print("Esc 后 -> 设置", win._settings.isVisible(), "列表", win._list.isVisible(), "锁屏", win._lock.isVisible(), "解锁", v.unlocked)
