"""抓密码历史相关的三张图：列表三键、历史面板、明文态。"""
import os
import sys
import tempfile

sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")
os.chdir(r"D:\PwmVault\repo\app")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-shot-hist-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_history as SH  # noqa: E402
import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
from pwm.vault import Vault  # noqa: E402

SIO.load_system_fonts()
OUT = r"D:\PwmVault\repo\shots"
os.makedirs(OUT, exist_ok=True)


def grab(w, name):
    w.show()
    app.processEvents()
    pix = w.grab()
    p = os.path.join(OUT, name)
    print(("ok  " if pix.save(p, "PNG") else "FAIL") + f" {pix.width()}x{pix.height()} {p}")
    return pix


def mk(i, title, pwd, hist=()):
    return {"id": "e%d" % i, "title": title, "account": "alex.chen@corp.dev",
            "password": pwd, "totp": "",
            "url": "https://%s.com" % title.lower(), "targets": [], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": False, "expiresAt": "",
            "notes": "", "createdAt": "2026-11-02T09:00:00+08:00",
            "updatedAt": "2026-12-19T21:12:00+08:00",
            "lastUsedAt": "2026-12-20T08:31:00+08:00",
            "deletedAt": None, "history": list(hist)}


path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.upsert(mk(1, "GitHub", "Wx@2026#fL7q", [
    {"password": "gh-2019-old", "changedAt": "2024-06-11T09:12:00+08:00"},
    {"password": "Wx@2024#7fLq", "changedAt": "2025-11-03T14:40:00+08:00"},
    {"password": "Zz!2025-rework-88", "changedAt": "2026-08-27T18:05:00+08:00"},
]))
v.upsert(mk(2, "Notion", "Nt#plain-2026"))
v.save()

ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls._sel_key = ("item", 0, 0)
grab(ls, "v130_list_hist_btn.png")

pan = SH.HistoryPanel(v)
pan.open_for("e1")
grab(pan, "v131_hist_panel.png")

pan._shown = 0
grab(pan, "v132_hist_shown.png")
print("done")
