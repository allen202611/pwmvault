"""只看收藏（Ctrl+Shift+D）+ 全展开/折叠（Ctrl+E）。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-favonly-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def mk(i, title, dom, fav=False, totp=""):
    return {"id": "e%d" % i, "title": title, "account": "u%d" % i,
            "password": "Wx@2024#7fLq", "totp": totp, "url": "https://%s" % dom,
            "targets": [{"type": "domain", "value": dom}], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": fav, "expiresAt": "",
            "notes": "", "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


entries = [mk(1, "Github", "github.com", fav=True),
           mk(2, "Notion", "notion.so"),
           mk(3, "Aliyun", "aliyun.com", fav=True, totp="JBSWY3DPEHPK3PXP")]

scr = SL.ListScreen(entries=entries)
scr.resize(SL.W, SL.H)
scr.show()
app.processEvents()

chk("一开始不是只看收藏", scr._fav_only is False)
chk("全部 3 条", scr._entry_count() == 3, scr._entry_count())

scr.setFocus()
QTest.keyClick(scr, Qt.Key.Key_D,
               Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
app.processEvents()
chk("Ctrl+Shift+D 进只看收藏", scr._fav_only is True)
chk("只剩 2 条收藏", scr._entry_count() == 2, scr._entry_count())
chk("站点数跟着变 2", scr._visible_sites() == 2, scr._visible_sites())
titles = sorted(r["key"][1] for r in scr._rows() if r["kind"] == "site")
chk("留下的是 Github / Aliyun", len(titles) == 2)

scr.grab().save(os.path.join(_ROOT, "shots", "v126_fav_only.png"), "PNG")

QTest.keyClick(scr, Qt.Key.Key_D,
               Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
app.processEvents()
chk("再按回到全部", scr._fav_only is False)
chk("又是 3 条", scr._entry_count() == 3)

# 一条收藏都没有时进只看收藏：给的是"还没有收藏"
scr2 = SL.ListScreen(entries=[mk(9, "Bare", "bare.com")])
scr2.resize(SL.W, SL.H)
scr2.show()
app.processEvents()
scr2._toggle_fav_only()
app.processEvents()
chk("空收藏时 0 条", scr2._entry_count() == 0)
chk("提示说还没有收藏", "还没有收藏" in scr2._toast, getattr(scr2, "_toast_text", None))
scr2.grab().save(os.path.join(_ROOT, "shots", "v127_fav_empty.png"), "PNG")

# 全展开 / 全折叠
scr3 = SL.ListScreen(entries=entries, collapse_first=True)
scr3.resize(SL.W, SL.H)
scr3.show()
app.processEvents()
before = [s["expanded"] for s in scr3._sites]
chk("collapse_first 时第一组也折叠", before == [False, False, False], before)
scr3.setFocus()
QTest.keyClick(scr3, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
chk("Ctrl+E 全展开", all(s["expanded"] for s in scr3._sites))
QTest.keyClick(scr3, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
chk("再 Ctrl+E 全折叠", not any(s["expanded"] for s in scr3._sites))

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
