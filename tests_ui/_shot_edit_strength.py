import os
import sys

sys.path.insert(0, r"D:\PwmVault\repo\app")
os.chdir(r"D:\PwmVault\repo\app")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = r"D:\Cache\pwm-shot-home"

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import screen_edit as SE  # noqa: E402
import screen_io as SIO  # noqa: E402

SIO.load_system_fonts()

pan = SE.EditPanel()
pan.set_entry({"title": "阿里云", "account": "ops-alex", "password": "abc123"})
pan.show()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v122_edit_weak.png", "PNG")

pan._edits["password"].setText("Wx@2024#7fLq")
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v123_edit_strong.png", "PNG")

pan._edits["password"].clear()
pan._gen_password()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v124_edit_gen.png", "PNG")
print("密码:", pan._edits["password"].text(),
      "强度:", SE.strength_of(pan._edits["password"].text()))
