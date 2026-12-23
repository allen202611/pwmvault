# -*- coding: utf-8 -*-
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\app")
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
import screen_list as SL  # noqa: E402


def mk(i, title, exp=""):
    return {"id": f"e{i}", "title": title, "template": "login", "account": f"u{i}@x.com",
            "password": "Aa1!xxxxxxxxxxxx", "totp": "", "url": f"https://s{i}.example.com",
            "targets": [], "excludes": [], "fields": [], "tags": [], "notes": "",
            "fav": False, "expiresAt": exp, "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


es = [mk(1, "已经过期", "2026-12-01"), mk(2, "快到期", "2026-12-31"),
      mk(3, "还早", "2027-06-01"), mk(4, "没填")]
sites = SL.sites_from_entries(es)
print("sites", len(sites))
for s in sites:
    print(" ", s["name"], len(s["items"]), [it["label"] for it in s["items"]])
