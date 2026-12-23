# -*- coding: utf-8 -*-
"""截安全检查四块读数（含"到期"）。"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\app")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-shot-audit-")

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import screen_audit as SA          # noqa: E402
from screen_io import load_system_fonts  # noqa: E402

load_system_fonts()

OUT = r"D:\PwmVault\repo\shots"


def mk(i, title, acc, pwd, exp="", upd="2026-12-18T10:00:00+08:00"):
    return {"id": f"e{i}", "title": title, "account": acc, "password": pwd, "totp": "",
            "url": f"https://s{i}.example.com", "targets": [], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": False, "expiresAt": exp,
            "notes": "", "createdAt": upd, "updatedAt": upd, "lastUsedAt": None,
            "deletedAt": None, "history": []}


ents = [
    mk(1, "招商银行", "6225****1234", "123456", "2026-12-08"),
    mk(2, "公司 VPN", "zhangsan@corp.com", "vpn2024", "2027-01-09"),
    mk(3, "QQ 邮箱", "12345@qq.com", "abc123", "2027-02-01"),
    mk(4, "GitHub", "dev@corp.com", "abc123"),
    mk(5, "Notion", "me@corp.com", "Zz!Notion#2024"),
    mk(6, "路由器", "admin", "admin888", "2026-12-26"),
]


class FakeVault:
    def entries(self):
        return ents


pan = SA.SecurityPanel(FakeVault())
pan.show()
app.processEvents()
pan.grab().save(os.path.join(OUT, "v155_audit_due.png"))
print("saved v155", pan.PANEL)
print("stats", pan.stats())
