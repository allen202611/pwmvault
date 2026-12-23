import os
import sys

sys.path.insert(0, r"D:\PwmVault\repo\app")
os.chdir(r"D:\PwmVault\repo\app")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = r"D:\Cache\pwm-shot-home"

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import screen_io as SIO  # noqa: E402
import screen_lock as SL  # noqa: E402

SIO.load_system_fonts()

lk = SL.LockScreen()
lk.show()
app.processEvents()
lk.set_meta(backup_text="2 分钟前", autolock_min=5)
lk._caps = True          # 假装大写锁定开着
lk.update()
app.processEvents()
lk.grab().save(r"D:\PwmVault\repo\shots\v128_lock_caps.png", "PNG")
lk._caps = False
lk.update()
app.processEvents()
lk.grab().save(r"D:\PwmVault\repo\shots\v129_lock_plain.png", "PNG")
print("ok")
