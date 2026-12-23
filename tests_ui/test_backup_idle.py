"""Ctrl+B 立即备份 + 自动锁定前一分钟提醒。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-bk-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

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
v.upsert({"id": "e1", "title": "GitHub", "account": "a", "password": "b", "totp": "",
          "targets": [], "template": "login", "excludes": [], "fields": [], "tags": [],
          "fav": False, "expiresAt": "", "notes": "", "url": "",
          "createdAt": "2026-12-01T10:00:00+08:00",
          "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
          "deletedAt": None, "history": []})
v.save()

# ---- Ctrl+B ----
scr = SL.ListScreen(entries=v.entries())
scr.resize(SL.W, SL.H)
scr.show()
app.processEvents()
fired = []
scr.backup_now.connect(lambda: fired.append(1))
scr.setFocus()
QTest.keyClick(scr, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
chk("Ctrl+B 发信号", fired == [1], fired)

bdir = Path(v.backup_dir)
before = len(list(bdir.glob("vault-*.pvault")))


class FakeList:
    def __init__(self):
        self.msgs = []

    def toast(self, m):
        self.msgs.append(m)


fake = types.SimpleNamespace(vault=v, _list=FakeList(), _lock=None)
fake._refresh_meta = lambda: None
M.AppWindow._backup_now(fake)
after = len(list(bdir.glob("vault-*.pvault")))
chk("按一次多一份备份", after == before + 1, (before, after))
chk("提示里有份数", "份历史" in fake._list.msgs[-1], fake._list.msgs[-1])

# 锁着的时候什么也不做
v.lock()
M.AppWindow._backup_now(fake)
chk("锁着时不写盘", len(list(bdir.glob("vault-*.pvault"))) == after)

# ---- 空闲提醒 ----
v.unlock("TestVault2026")
fake.vault = v
fake._autolock_minutes = lambda: 5
fake._idle_warned = False
fake._list = FakeList()


class _T:
    pass


# 直接把 touch 时间往回拨，模拟空转了 4 分 20 秒（还剩 40 秒）
import pwm.vault as PV  # noqa: E402

v._last_touch = v._last_touch - 260
fake._check_external = lambda: None
fake.vault.unlocked  # 只是确认状态
M.AppWindow._check_idle(fake)
warn = [m for m in fake._list.msgs if "自动锁定" in m]
chk("剩一分钟内提醒一次", len(warn) == 1, warn)
M.AppWindow._check_idle(fake)
chk("同一轮不重复念叨", len([m for m in fake._list.msgs if "自动锁定" in m]) == 1,
    fake._list.msgs)

# 动一下 → 再空转又能提醒
v.touch()
fake._idle_warned = False
v._last_touch = v._last_touch - 260
M.AppWindow._check_idle(fake)
chk("动过之后还能再提醒", len([m for m in fake._list.msgs if "自动锁定" in m]) == 2)

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
