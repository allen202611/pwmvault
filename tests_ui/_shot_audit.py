"""抓安全检查面板与新版设置面板。"""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")
os.chdir(r"D:\PwmVault\repo\app")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-shot-audit-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_audit as SA  # noqa: E402
import screen_io as SIO  # noqa: E402
import screen_settings as SS  # noqa: E402
from pwm.vault import Vault  # noqa: E402

SIO.load_system_fonts()
OUT = r"D:\PwmVault\repo\shots"

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone(timedelta(hours=8)))
FRESH = (NOW - timedelta(days=15)).isoformat()
OLD = (NOW - timedelta(days=430)).isoformat()


def mk(i, title, user, pwd, updated=FRESH):
    return {"id": "e%d" % i, "title": title, "account": user, "password": pwd,
            "totp": "", "url": "https://x", "targets": [], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": False, "expiresAt": "",
            "notes": "", "createdAt": updated, "updatedAt": updated,
            "lastUsedAt": None, "deletedAt": None, "history": []}


def shot(w, name):
    w.show()
    app.processEvents()
    pix = w.grab()
    print(("ok  " if pix.save(os.path.join(OUT, name), "PNG") else "FAIL") + " " + name)


path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.upsert(mk(1, "GitHub", "alex.chen@corp.dev", "abc123"))
v.upsert(mk(2, "Notion", "notes@corp.dev", "abc123"))
v.upsert(mk(3, "淘宝", "13800001234", "Zz!OldPass#2020", OLD))
v.upsert(mk(4, "Steam", "player_one", "Wx@2026#fL7q"))
v.upsert(mk(5, "公司 VPN", "chen.work", "vpn2024"))
v.save()

pan = SA.SecurityPanel(v)
shot(pan, "v138_audit.png")

st = SS.SettingsPanel()
st.load({"autolockMinutes": 5, "clipboardSeconds": 30, "genLength": 20, "hotkey": False})
st.set_trash_count(2)
st.set_audit_count(len(SA.audit_entries(v.entries())))
shot(st, "v139_settings_audit.png")
print("done")
