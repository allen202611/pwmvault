"""锁屏这一下要干净：剪贴板不留给下一个人，面板不留浮层，显形/搜索复位。"""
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
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-lock-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication([])

import main as M  # noqa: E402
import screen_list as SL  # noqa: E402
from pwm.vault import Vault  # noqa: E402

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.set_setting if False else None
v.data["settings"]["autolockMinutes"] = 5
v.upsert({"id": "e1", "title": "GitHub", "account": "a", "password": "Wx@2024#7fLq",
          "totp": "", "targets": [], "template": "login", "excludes": [], "fields": [],
          "tags": [], "fav": False, "expiresAt": "", "notes": "", "url": "",
          "createdAt": "2026-12-01T10:00:00+08:00",
          "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
          "deletedAt": None, "history": []})
v.save()

ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls.show()

panel = QWidget()
panel.resize(100, 100)
panel.show()
app.processEvents()

fake = types.SimpleNamespace(
    vault=v, _list=ls, _idle=None,
    _settings=panel, _trash=None, _io=None, _edit=None, _master=None, _create=None,
    _lock=types.SimpleNamespace(show=lambda: None, reset=lambda: None),
    _last_autolock=5, _clip="",
    showNormal=lambda: None, raise_=lambda: None, activateWindow=lambda: None,
)
fake._clear_clip = lambda: M.AppWindow._clear_clip(fake)
fake._close_all_panels = lambda: M.AppWindow._close_all_panels(fake)
fake._refresh_lock_meta = lambda: None
# 锁屏这一下还会读锁定偏好、停同步/端口；桩里给它们留空位
fake._apply_lock_prefs = lambda: None
fake._lan_timer = types.SimpleNamespace(stop=lambda: None)
fake._sync = None

# 剪贴板里放着刚复制的密码
clip = QApplication.clipboard()
clip.setText("Wx@2024#7fLq")
fake._clip = "Wx@2024#7fLq"

M.AppWindow.back_to_lock(fake)
app.processEvents()

chk("锁定了", not v.unlocked)
chk("剪贴板清掉了", clip.text() == "", repr(clip.text()))
chk("面板收起来了", not panel.isVisible())
chk("列表藏了", not ls.isVisible())
chk("库是锁的", v.unlocked is False)

# 用户后来自己复制的东西不许动
v.unlock("TestVault2026")
clip.setText("我自己复制的")
fake._clip = ""
M.AppWindow.back_to_lock(fake)
chk("别人的剪贴板不动", clip.text() == "我自己复制的", clip.text())

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
