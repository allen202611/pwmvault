"""main._copy_totp：真剪贴板、真审计、错误分支都走一遍。"""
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
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-copytotp-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import main as M  # noqa: E402
import totp  # noqa: E402
from pwm.vault import Vault  # noqa: E402

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


SEC = "JBSWY3DPEHPK3PXP"
path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.upsert({"id": "e1", "title": "GitHub", "account": "a", "password": "b",
          "totp": SEC, "targets": [], "template": "login", "excludes": [],
          "fields": [], "tags": [], "fav": False, "expiresAt": "", "notes": "",
          "url": "", "createdAt": "2026-12-01T10:00:00+08:00",
          "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
          "deletedAt": None, "history": []})
v.upsert({"id": "e2", "title": "Notion", "account": "c", "password": "d",
          "totp": "", "targets": [], "template": "login", "excludes": [],
          "fields": [], "tags": [], "fav": False, "expiresAt": "", "notes": "",
          "url": "", "createdAt": "2026-12-01T10:00:00+08:00",
          "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
          "deletedAt": None, "history": []})
v.save()


class FakeList:
    def __init__(self):
        self.msgs = []

    def toast(self, m):
        self.msgs.append(m)


fake = types.SimpleNamespace(vault=v, _list=FakeList(), _clip="")
fake._clip_seconds = lambda: 30
fake._clear_clip = lambda: None
fake.mark_used = None
clip = QApplication.clipboard()
clip.setText("原来的东西")

M.AppWindow._copy_totp(fake, "e1")
app.processEvents()
code, left = totp.now_code(SEC)
chk("剪贴板是六位码", clip.text() == code, (clip.text(), code))
chk("六位纯数字", len(clip.text()) == 6 and clip.text().isdigit())
chk("记了 _clip", fake._clip == code)
chk("提示里带码和剩余秒", code in fake._list.msgs[-1] and "秒" in fake._list.msgs[-1],
    fake._list.msgs[-1])

aud = [a for a in (v.data.get("audit") or []) if a.get("kind") == "copy"]
chk("审计写了 totp", bool(aud) and (aud[-1].get("result") or aud[-1].get("field")) == "totp", aud[-1:] if aud else aud)
chk("落盘了", os.path.exists(path))

# 没有密钥的条目：不写剪贴板，给一句人话
clip.setText("别动我")
before = clip.text()
M.AppWindow._copy_totp(fake, "e2")
chk("无密钥不覆盖剪贴板", clip.text() == before, clip.text())
chk("无密钥有提示", "密钥" in fake._list.msgs[-1], fake._list.msgs[-1])

# 不存在的 id 也不炸
M.AppWindow._copy_totp(fake, "nope")
chk("乱 id 不抛", True)

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
