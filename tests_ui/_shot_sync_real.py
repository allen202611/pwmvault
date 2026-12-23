# -*- coding: utf-8 -*-
"""真窗口截图：设置第 9 行 → 局域网同步面板 → 开接收 → 下面板。

走 AppWindow 真实例（单帧离屏渲染），验的是 main.py 的接线是否通。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = r"D:\PwmVault\repo"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))
os.environ["LOCALAPPDATA"] = r"D:\Cache\pwm-shot-home"

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
app.setStyle("Fusion")

import main as M  # noqa: E402
from screen_io import load_system_fonts  # noqa: E402

load_system_fonts()

OUT = os.path.join(ROOT, "shots")
vault = M.open_vault(force_demo=True)
win = M.build_window(vault, shot_mode=True)
win.show()
app.processEvents()

win._try_unlock("demo123")
import time  # noqa: E402

for _ in range(120):
    app.processEvents()
    time.sleep(0.02)
    if win._list is not None:
        break
app.processEvents()
print("unlocked", vault.unlocked, "list", win._list is not None)

win.open_settings()
app.processEvents()
st = win._settings
import screen_settings as SS  # noqa: E402

print("settings rows", len(SS.ROWS))
st.grab().save(os.path.join(OUT, "v184_real_settings_lan.png"))

st.lan.emit()          # 界面里就是点那一下
app.processEvents()
pan = win._sync
print("panel visible", pan.isVisible(), "code", pan.code())
img = pan.grab()
img.save(os.path.join(OUT, "v185_real_sync_panel.png"))

ok, msg = pan.toggle_server(True)
print("receive", ok, msg)
pan._msg, pan._msg_kind = msg, "ok"
app.processEvents()
pan.grab().save(os.path.join(OUT, "v186_real_sync_on.png"))

# 关掉，别留端口
pan.stop_server()
pan.closed.emit()
app.processEvents()
print("settings again", st.isVisible(), "lan state", repr(st._lan_state))
vault.lock()
print("done")
