# -*- coding: utf-8 -*-
"""截到期这一批：列表小牌 + 详情卡读数 + 编辑面板第 7 字段 + 填错态。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\app")

from PySide6.QtCore import QPoint, Qt          # noqa: E402
from PySide6.QtGui import QPainter             # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

try:
    from screen_io import load_system_fonts

    load_system_fonts()
except Exception as exc:
    print("[warn] 字体注册失败", exc)

import screen_edit as SE                       # noqa: E402
import screen_list as SL                       # noqa: E402

OUT = r"D:\PwmVault\repo\shots"


def mk(i, title, url, exp="", **kw):
    e = {"id": f"e{i}", "title": title, "template": "login", "account": f"user{i}@corp.com",
         "password": "Aa1!" + "x" * 12, "totp": "", "url": url, "targets": [],
         "excludes": [], "fields": [], "tags": [], "notes": "", "fav": False,
         "expiresAt": exp, "createdAt": "2026-10-01T10:00:00+08:00",
         "updatedAt": "2026-12-18T10:00:00+08:00", "lastUsedAt": None,
         "deletedAt": None, "history": []}
    e.update(kw)
    return e


entries = [
    mk(1, "招商银行", "https://www.cmbchina.com/login", "2026-12-08", fav=True,
       lastUsedAt="2026-12-20T22:20:00+08:00"),
    mk(2, "公司 VPN", "https://vpn.corp.com", "2027-01-09",
       totp="JBSWY3DPEHPK3PXP", notes="季度换一次",
       lastUsedAt="2026-12-21T09:10:00+08:00"),
    mk(3, "GitHub", "https://github.com/login", "2027-08-01", fav=True),
    mk(4, "QQ 邮箱", "https://mail.qq.com"),
]

ls = SL.ListScreen(None, entries=entries)
for s in ls._sites:
    s["expanded"] = True
ls.select_entry("e1")
ls.set_meta(autolock_min=5, backup_text="12 分钟前")
img = ls.grab()
img.save(os.path.join(OUT, "v150_list_expiry.png"))
print("saved v150", img.width(), img.height())

ls.select_entry("e2")
ls.grab().save(os.path.join(OUT, "v151_list_expiry_soon.png"))
print("saved v151")


# 编辑面板：真字段 + 到期日已填
ep = SE.EditPanel()
ep.set_entry(mk(2, "公司 VPN", "https://vpn.corp.com", "2027-01-09",
                totp="JBSWY3DPEHPK3PXP", notes="季度换一次"))
ep.show()
app.processEvents()
ep.grab().save(os.path.join(OUT, "v152_edit_expiry.png"))
print("saved v152")

# 填错态
ep._edits["expiresAt"].setText("明年春天")
ep._submit()
app.processEvents()
ep.grab().save(os.path.join(OUT, "v153_edit_expiry_bad.png"))
print("saved v153")

# 解锁后的到期提醒 toast
ls.select_entry("e1")
ls.toast("1 条已过期 · 1 条 30 天内到期，列表里带小牌")
app.processEvents()
ls.grab().save(os.path.join(OUT, "v154_list_toast.png"))
print("saved v154")
