"""离屏渲染编辑面板（offscreen 平台，不占屏），只看外观。"""

import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from screen_edit import EditPanel  # noqa: E402
from pwm.vault import Vault  # noqa: E402

path = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
v = Vault(path)
v.load()
v.unlock("demo123")
entries = v.entries()

panel = EditPanel()
panel.set_entry(entries[0])
panel.resize(760, 1340)
panel.show()
app.processEvents()
panel.grab().save(r"D:\PwmVault\repo\shots\v73_edit_offscreen.png")

panel2 = EditPanel()
panel2.reset()
panel2.resize(760, 1340)
panel2.show()
app.processEvents()
panel2.grab().save(r"D:\PwmVault\repo\shots\v74_new_offscreen.png")
print("ok", len(entries))
