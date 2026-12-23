"""两步验证码：数据 → 详情卡 → 点击复制 全链路。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-totp-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
import totp  # noqa: E402
from pwm.vault import Vault  # noqa: E402

SIO.load_system_fonts()

OK = []
FAIL = []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


SEC = "JBSWY3DPEHPK3PXP"

path = os.path.join(os.environ["LOCALAPPDATA"], "t.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
base = {
    "title": "GitHub", "account": "me@x.com", "password": "Wx@2024#7fLq",
    "url": "https://github.com/login", "notes": "", "totp": SEC,
    "targets": [{"type": "domain", "value": "github.com"}], "template": "login",
    "excludes": [], "fields": [], "tags": [], "fav": False,
    "expiresAt": "", "createdAt": "2026-12-01T10:00:00+08:00",
    "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
    "deletedAt": None, "history": [], "id": "e_totp_1",
}
v.upsert(dict(base))
v.save()

# 1. 数据进了列表
scr = SL.ListScreen(entries=v.entries())
scr.resize(SL.W, SL.H)
scr.show()
app.processEvents()
site0 = scr._sites[0]
it = site0["items"][0]
chk("列表条目带 totp", it.get("totp") == SEC, it.get("totp"))

# 2. 详情卡画出的是同一条码
code, left = totp.now_code(SEC)
chk("码是 6 位", len(code) == 6 and code.isdigit(), code)
chk("剩余秒 1..30", 1 <= left <= 30, left)

# 3. 点击命中区 → copy_totp 信号
got = []
scr.copy_totp.connect(lambda eid: got.append(eid))
hit = scr._hit(QPoint(SL.TOTP_HIT.center()))
chk("命中 copy_totp", hit == ("copy_totp",), hit)
QTest.mouseClick(scr, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 SL.TOTP_HIT.center())
app.processEvents()
chk("点了发信号带 id", got == ["e_totp_1"], got)

# 4. 没有密钥的条目不画不准点
v.upsert({**base, "id": "e_plain", "title": "Notion", "totp": "",
          "targets": [{"type": "domain", "value": "notion.so"}]})
v.save()
scr2 = SL.ListScreen(entries=v.entries())
scr2.resize(SL.W, SL.H)
scr2.show()
app.processEvents()
# 选中 Notion 那条，命中区应不响应
for si, s in enumerate(scr2._sites):
    for ii, i2 in enumerate(s["items"]):
        if i2["id"] == "e_plain":
            scr2._sel_key = ("item", si, ii)
scr2.update()
app.processEvents()
chk("无密钥时不响应点击", scr2._hit(QPoint(SL.TOTP_HIT.center())) is None,
    scr2._hit(QPoint(SL.TOTP_HIT.center())))
chk("无密钥时计时器停着", not scr2._totp_timer.isActive())

# 5. 有密钥时计时器跑起来
scr._sel_key = ("item", 0, 0)
scr._sync_totp_timer()
chk("有密钥时计时器运行", scr._totp_timer.isActive())

# 6. 剩 3 秒那条分支：琥珀色 + 进度线快走完，不许抛异常（这里曾漏导入 C_WARN）
_orig = totp.now_code
totp.now_code = lambda _s: ("123456", 3)
try:
    scr.update()
    app.processEvents()
    pix = scr.grab()
    chk("剩 3 秒也能画", not pix.isNull())
finally:
    totp.now_code = _orig

# 7. 抓图
scr.update()
app.processEvents()
scr.grab().save(os.path.join(_ROOT, "shots", "v120_list_totp.png"), "PNG")

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
