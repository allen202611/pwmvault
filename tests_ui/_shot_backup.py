# -*- coding: utf-8 -*-
"""截图：备份与恢复面板（列表态 / 要密码态）+ 设置面板第 8 行。"""
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = r"D:\PwmVault\repo"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from screen_io import load_system_fonts  # noqa: E402

load_system_fonts()

from screen_backup import BackupPanel  # noqa: E402
from screen_settings import SettingsPanel  # noqa: E402
from pwm.vault import Vault  # noqa: E402

OUT = os.path.join(ROOT, "shots")
home = tempfile.mkdtemp(prefix="pwm-shot-bk-")
v = Vault(os.path.join(home, "vault.pvault"))
v.create("TestVault2026")

for i in range(3):
    v.data["entries"].append({
        "id": f"e{i}", "title": ["GitHub", "招商银行", "公司 VPN"][i],
        "account": "dev@corp.com", "password": "Zz!2024#7fLq", "totp": "",
        "url": "https://x.example.com", "deletedAt": None, "history": [],
        "updatedAt": "2026-12-21T10:00:00+08:00", "expiresAt": ""})
    v.save()
    time.sleep(0.4)

# 手动补几份不同时间戳的备份，让列表看起来像样
import glob  # noqa: E402

for day in (1, 2, 9, 30):
    t = time.time() - day * 86400
    src = sorted(glob.glob(os.path.join(v.backup_dir, "vault-*.pvault")))[0]
    dst = os.path.join(v.backup_dir, time.strftime("vault-%Y%m%d-%H%M%S", time.localtime(t)) + ".pvault")
    shutil.copy2(src, dst)
    os.utime(dst, (t, t))

for tag in ("20261220", "20261215", "20261201"):
    t = time.mktime(time.strptime(tag, "%Y%m%d"))
    p = os.path.join(v.snapshot_dirs["daily"], f"vault-{tag}.pvault")
    shutil.copy2(sorted(glob.glob(os.path.join(v.backup_dir, "vault-*.pvault")))[0], p)
    os.utime(p, (t, t))

for tag in ("2026-W48", "2026-W45"):
    t = time.time() - 20 * 86400
    p = os.path.join(v.snapshot_dirs["weekly"], f"vault-{tag}.pvault")
    shutil.copy2(sorted(glob.glob(os.path.join(v.backup_dir, "vault-*.pvault")))[0], p)
    os.utime(p, (t, t))

pan = BackupPanel(v)
pan.show()
app.processEvents()
print("rows", len(pan.rows()), pan.counts())
pan.grab().save(os.path.join(OUT, "v160_backup_list.png"))

# 要密码态
pan._asking = True
pan._pending = pan.rows()[4]
pan._pw.show()
pan._msg = "这份是改主密码之前存的，要当时那个主密码"
pan.update()
app.processEvents()
pan.grab().save(os.path.join(OUT, "v161_backup_pw.png"))
pan._asking = False
pan._pw.hide()

# 设置面板第 8 行
st = SettingsPanel()
st.set_trash_count(2)
st.set_backup_count(len(pan.rows()))
st.set_audit_count(5)
st.set_trash_policy(30)
st.load({"autolockMinutes": 5, "clipboardSeconds": 30, "genLength": 20}, autostart=True)
st.show()
app.processEvents()
st.grab().save(os.path.join(OUT, "v162_settings_backup_row.png"))
print("saved 3 shots")
shutil.rmtree(home, ignore_errors=True)
