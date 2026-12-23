"""密码历史：改密码时旧的真进 history、上限 5 条、能落盘、面板能读能复制。

这条链最怕的是"看着有历史，其实一条没存" —— 所以不只测面板，
也从后端 upsert 真改一次密码，再把库关掉重开，确认旧密码还在。
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-hist-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_history as SH  # noqa: E402
import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
from pwm.vault import Vault, MAX_HISTORY  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def mk(i, title, pwd):
    return {"id": "e%d" % i, "title": title, "account": "u%d" % i,
            "password": pwd, "totp": "",
            "url": "https://%s.com" % title.lower(), "targets": [], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": False, "expiresAt": "",
            "notes": "", "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


# ---------------------------------------------------------------- 后端
path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")

v.upsert(mk(1, "Github", "OldPass#1"))
chk("新建的条目不凭空长出历史", v.get("e1")["history"] == [])

v.upsert(mk(1, "Github", "NewPass#2"))
hist = v.get("e1")["history"]
chk("改密码后旧密码进历史", len(hist) == 1 and hist[0]["password"] == "OldPass#1", hist)
chk("历史带改动时间", bool(hist[0].get("changedAt")), hist[0].get("changedAt"))

v.upsert(mk(1, "Github", "NewPass#2"))          # 原样再存一次
chk("没改密码就不重复记", len(v.get("e1")["history"]) == 1, v.get("e1")["history"])

v.upsert(mk(1, "Github", "OldPass#1"))          # 改回去
hist = v.get("e1")["history"]
chk("改回旧密码：中间那版也进来了",
    [h["password"] for h in hist] == ["OldPass#1", "NewPass#2"], hist)

for i in range(8):                              # 连续改 8 次，冲超上限
    v.upsert(mk(1, "Github", "Burst#%d" % i))
hist = v.get("e1")["history"]
chk("最多留 %d 条" % MAX_HISTORY, len(hist) == MAX_HISTORY, len(hist))
chk("留下的是最近的几条", hist[-1]["password"] == "Burst#6", hist[-1]["password"])

title = v.get("e1")["title"]
v.lock()
v.unlock("TestVault2026")
chk("锁一次再解，历史还在（真落盘了）",
    len(v.get("e1")["history"]) == MAX_HISTORY, len(v.get("e1")["history"]))
chk("标题没被历史流程改坏", v.get("e1")["title"] == title)

# ---------------------------------------------------------------- 面板
pan = SH.HistoryPanel(v)
pan.open_for("e1")
rows = pan.rows()
chk("面板读到 5 条", len(rows) == 5, len(rows))
chk("最近一次排最上面", rows[0]["password"] == "Burst#6", rows[0]["password"])
chk("面板高度跟着条数收", pan.PANEL.height() < SH.H, pan.PANEL.height())
chk("标题带条目名", pan._title == "Github", pan._title)

got = []
pan.copy_password.connect(lambda p, t: got.append((p, t)))
pan.show()
app.processEvents()
r0 = pan._copy_rect(0)
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=r0.center())
app.processEvents()
chk("点复制发出旧密码", got and got[0][0] == "Burst#6", got)
chk("复制信号带条目标题", got and got[0][1] == "Github", got)

pan._shown = -1
r1 = pan._show_rect(0)
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=r1.center())
app.processEvents()
chk("点显示：明文出现且记了哪一行", pan._shown == 0, pan._shown)
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=r1.center())
app.processEvents()
chk("再点一下收起", pan._shown == -1, pan._shown)

closed = []
pan.closed.connect(lambda: closed.append(1))
QTest.mouseClick(pan, Qt.MouseButton.LeftButton,
                 pos=QPoint(SH.W - 6, SH.H - 6))     # 点遮罩
app.processEvents()
chk("点遮罩外能关", bool(closed))
QTest.keyClick(pan, Qt.Key.Key_Escape)
app.processEvents()
chk("Esc 也能关", len(closed) == 2, len(closed))

empty_pan = SH.HistoryPanel(v)
empty_pan.open_for("e-none")
chk("条目不存在也不炸，只是空", empty_pan.rows() == [])

# ---------------------------------------------------------------- 列表三键
ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls.show()
app.processEvents()
ls._sel_key = ("item", 0, 0)
op, cp, hs = ls._card_btns()[1:]
chk("有历史 → 底部多出「历史」键", hs is not None, (op, cp, hs))
if hs is not None:
    fl = ls._card_btns()[0]
    chk("四键等宽", fl.width() == op.width() == cp.width() == hs.width(),
        (fl.width(), op.width(), cp.width(), hs.width()))
    chk("三键横排不重叠",
        op.right() < cp.left() < cp.right() < hs.left(), (op, cp, hs))
    span_l, span_r = fl.left(), hs.right()
    chk("四键整体在卡片里居中",
        abs((span_l + span_r) // 2 - SL.DETAIL.center().x()) <= 2,
        (span_l, span_r, SL.DETAIL.center().x()))
    hit = ls._hit(hs.center())
    chk("三键都能点到，历史键认得出来", hit == ("hist",), hit)
    chk("打开/复制键也还认得出来",
        ls._hit(cp.center()) == ("tool", 1) and ls._hit(op.center()) == ("tool", 0))

fired = []
ls.item_history.connect(lambda eid: fired.append(eid))
ls._activate(("hist",))
chk("点历史发出 entry id", fired == ["e1"], fired)

# 没历史的条目不出现第三键
v2 = Vault(os.path.join(os.environ["LOCALAPPDATA"], "v2.pvault"))
v2.create("TestVault2026")
v2.unlock("TestVault2026")
v2.upsert(mk(9, "Plain", "NoChange#1"))
ls2 = SL.ListScreen(entries=v2.entries())
ls2.resize(SL.W, SL.H)
ls2._sel_key = ("item", 0, 0)
op2, cp2, hs2 = ls2._card_btns()[1:]
chk("没历史 → 只有填/开/复制三键",
    hs2 is None and op2.width() == ls2._card_btns()[0].width(), (op2, cp2, hs2))

# 整窗接线：真 AppWindow 里点一下「改过 N 次」应该真弹面板、锁屏前真收起来
import main as M  # noqa: E402

win = M.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()
win.open_history("e1")
app.processEvents()
chk("AppWindow 里历史面板能建出来", win._history is not None)
chk("并且真的显示了", bool(win._history is not None and win._history.isVisible()))
chk("面板读到的是这条的历史",
    win._history is not None and len(win._history.rows()) == MAX_HISTORY)
pan_ref = win._history
win.back_to_lock()
app.processEvents()
chk("锁屏时历史面板跟着收起（旧密码不许留在锁屏上）",
    pan_ref is not None and not pan_ref.isVisible())
win.hide()

# 接线静态检查：面板建好了却没人 new 它、锁屏前忘了收它，都是常见漏
_src = open(os.path.join(_ROOT, "app", "main.py"), encoding="utf-8").read()
chk("main 里有 open_history", "def open_history" in _src)
chk("列表信号接到了 open_history",
    "item_history.connect(self.open_history)" in _src)
chk("锁屏前会把历史面板一起收起", '"_history"' in _src)
chk("旧密码复制走限时清剪贴板", "_copy_history_pwd" in _src
    and "QTimer.singleShot(secs * 1000, self._clear_clip)" in _src)

print("\n%d 通过，%d 失败" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：" + "、".join(FAIL))
raise SystemExit(1 if FAIL else 0)
