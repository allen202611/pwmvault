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

e = {"title": "GitHub", "account": "me@x.com", "password": "Wx@2024#7fLq",
     "totp": "JBSWY3DPEHPK3PXP", "url": "", "notes": ""}
pan = SE.EditPanel()
pan.set_entry(e)
pan.show()
app.processEvents()
print("CANCEL", pan.CANCEL_BTN, "OK", pan.OK_BTN)
print("slots", {k: v for k, v in pan._slots.items()})
pan.grab().save(r"D:\PwmVault\repo\shots\v119_edit_totp.png", "PNG")

pan._edits["totp"].setText("BAD1KEY")
pan._submit()
app.processEvents()
pan.grab().save(r"D:\PwmVault\repo\shots\v118_edit_totp_err.png", "PNG")
print("err =", pan._err)
