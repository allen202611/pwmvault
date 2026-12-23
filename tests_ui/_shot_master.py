"""抓主密码面板三态：普通 / 点了眼睛（明文）/ 大写锁定提醒。"""
import os
import sys
import tempfile

sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")
os.chdir(r"D:\PwmVault\repo\app")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-shot-master-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_master as SM  # noqa: E402

SIO.load_system_fonts()
OUT = r"D:\PwmVault\repo\shots"


def shot(pan, name):
    pan.show()
    app.processEvents()
    pix = pan.grab()
    print(("ok  " if pix.save(os.path.join(OUT, name), "PNG") else "FAIL") + " " + name)


pan = SM.ChangeMasterPanel(mode="change")
pan._edits["current"].setText("OldPass#2026")
pan._edits["new"].setText("Wx@2026#fL7q")
pan._edits["confirm"].setText("Wx@2026#fL7q")
shot(pan, "v135_master_plain.png")

pan._toggle_echo()
shot(pan, "v136_master_eye.png")

pan._toggle_echo()
pan._caps = True
shot(pan, "v137_master_caps.png")
print("done")
