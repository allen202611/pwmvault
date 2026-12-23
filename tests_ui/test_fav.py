"""收藏：Ctrl+D 发信号、落盘、列表星标跟着变。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile
import types

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-fav-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import main as M  # noqa: E402
import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
from pwm.vault import Vault  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def mk(i, title, fav=False):
    return {"id": "e%d" % i, "title": title, "account": "u%d" % i,
            "password": "Wx@2024#7fLq", "totp": "",
            "url": "https://%s.com" % title.lower(), "targets": [], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": fav, "expiresAt": "",
            "notes": "", "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.upsert(mk(1, "Github"))
v.upsert(mk(2, "Notion", fav=True))
v.save()

ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls.show()
app.processEvents()

favs = {it["id"]: it["fav"] for s in ls._sites for it in s["items"]}
chk("库里的 fav 进了列表", favs == {"e1": False, "e2": True}, favs)

got = []
ls.toggle_fav.connect(lambda eid: got.append(eid))
ls._sel_key = ("item", 0, 0)      # 选中第一条（没收藏的那条）
ls.setFocus()
QTest.keyClick(ls, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
chk("Ctrl+D 发信号", got and got[0] in ("e1",), got)

fake = types.SimpleNamespace(vault=v, _list=ls)
M.AppWindow._toggle_fav(fake, "e1")
chk("收藏写进库", v.get("e1")["fav"] is True, v.get("e1")["fav"])
favs2 = {it["id"]: it["fav"] for s in ls._sites for it in s["items"]}
chk("列表星标跟着变", favs2 == {"e1": True, "e2": True}, favs2)

# 重开库还在
v.lock()
v.unlock("TestVault2026")
chk("重开库收藏还在", v.get("e1")["fav"] is True)

# 再按一次取消
M.AppWindow._toggle_fav(fake, "e1")
chk("再按取消", v.get("e1")["fav"] is False, v.get("e1")["fav"])

# 抓图：一条带星 + 一条带 2FA
v.upsert({**mk(3, "Aliyun"), "totp": "JBSWY3DPEHPK3PXP", "fav": True})
v.save()
ls2 = SL.ListScreen(entries=v.entries())
ls2.resize(SL.W, SL.H)
ls2.show()
app.processEvents()
ls2.set_search("")
ls2._sel_key = ("item", 0, 0)
app.processEvents()
ls2.grab().save(os.path.join(_ROOT, "shots", "v125_fav.png"), "PNG")

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
