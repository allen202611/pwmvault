# -*- coding: utf-8 -*-
"""截图：局域网同步面板（未接收 / 已接收 / 扫到设备）三态 + 设置面板第 9 行。"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = r"D:\PwmVault\repo"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from screen_io import load_system_fonts  # noqa: E402

load_system_fonts()

from screen_settings import SettingsPanel  # noqa: E402
from screen_sync import SyncPanel  # noqa: E402
from pwm.vault import Vault  # noqa: E402

OUT = os.path.join(ROOT, "shots")
home = tempfile.mkdtemp(prefix="pwm-shot-lan-")
v = Vault(os.path.join(home, "vault.pvault"))
v.create("TestVault2026")
v.data["entries"].append({
    "id": "e0", "title": "GitHub", "account": "dev@corp.com",
    "password": "Zz!2024#7fLq", "totp": "", "url": "https://x.example.com",
    "deletedAt": None, "history": [], "updatedAt": "2026-12-21T10:00:00+08:00",
    "expiresAt": ""})
v.save()

pan = SyncPanel(v)
pan.show()
app.processEvents()
pan.grab().save(os.path.join(OUT, "v180_sync_idle.png"))
print("code", pan.code(), "addr", pan.addr())

# 开了接收
pan.server_running()
ok, msg = pan.toggle_server(True)
print("server", ok, msg, "running", pan.server_running())
pan._msg = msg
pan._msg_kind = "ok"
app.processEvents()
pan.grab().save(os.path.join(OUT, "v181_sync_receiving.png"))

# 假装扫到两台
pan._busy = ""
pan._devices = [
    {"ip": "192.168.1.23", "port": 47860, "name": "RedmiBook-14"},
    {"ip": "192.168.1.77", "port": 47860, "name": "X79-Workstation"},
]
pan._seen = {"192.168.1.23": 0, "192.168.1.77": 0}
pan._seen["192.168.1.23"] = __import__("time").time() - 190
pan._msg = "找到 2 台"
pan._msg_kind = "ok"
pan._show_code = True
app.processEvents()
pan.grab().save(os.path.join(OUT, "v182_sync_found.png"))
pan.stop_server()

# 设置面板第 9 行
st = SettingsPanel()
st.set_trash_count(2)
st.set_backup_count(14)
st.set_audit_count(5)
st.set_trash_policy(30)
st.set_lan_state("正在接收 · 192.168.1.5:47860")
st.load({"autolockMinutes": 5, "clipboardSeconds": 30, "genLength": 20}, autostart=True)
st.show()
app.processEvents()
st.grab().save(os.path.join(OUT, "v183_settings_lan_row.png"))
print("saved 4 shots")
shutil.rmtree(home, ignore_errors=True)
