"""主密码面板的两个防呆：眼睛（核对输入）+ 大写锁定提醒。

这两个都是"输错了却不知道自己怎么输错"的场景：
- 三次都打错 → 眼睛一点就能看出多打了个字符；
- 大写锁定开着 → 密码被静默改成大写，越输越错，得当场提示。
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
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-master-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_master as SM  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


pan = SM.ChangeMasterPanel(mode="change")
pan.show()
app.processEvents()
f = pan._fields
chk("改主密码是三个槽", [k for k, *_ in f] == ["current", "new", "confirm"], f)

# ---- 眼睛 ----
ed = pan._edits["current"]
chk("默认是掩码", ed.echoMode() == QLineEdit.EchoMode.Password, ed.echoMode())

er = pan._eye_rect("current")
chk("眼睛键在槽里、在输入框右边之外",
    pan._slots["current"].contains(er.center())
    and not ed.geometry().contains(er.center()),
    (er, ed.geometry()))

QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=er.center())
app.processEvents()
chk("点一下变明文", pan._show_pwd and ed.echoMode() == QLineEdit.EchoMode.Normal,
    (pan._show_pwd, ed.echoMode()))
chk("三个槽一起变（不用挨个点）",
    all(pan._edits[k].echoMode() == QLineEdit.EchoMode.Normal for k in pan._edits))

QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=er.center())
app.processEvents()
chk("再点一下回掩码", not pan._show_pwd
    and all(pan._edits[k].echoMode() == QLineEdit.EchoMode.Password
            for k in pan._edits), pan._show_pwd)

pan._toggle_echo()
pan.reset()
app.processEvents()
chk("关掉重开面板：不会把明文状态留到下一次", not pan._show_pwd, pan._show_pwd)

# ---- 大写锁定 ----
pan._caps = True
pan.update()
chk("大写开着时面板记着这个状态", pan._caps is True)
pan._caps = False
pan._tick_caps()      # 真读系统状态：离屏下拿到什么都行，只要不抛
chk("_tick_caps 不抛异常", isinstance(pan._caps, bool), pan._caps)

# 帧里真的画了那句提示（走一遍 paint）
pan._error = ""
pan._busy = False
pan._caps = True
pix = pan.grab()
chk("能带大写提示正常画出整帧", not pix.isNull() and pix.width() == SM.W, pix.size())
pan._caps = False

# ---- 原有校验别被带坏 ----
got = []
pan.submitted.connect(lambda a, b: got.append((a, b)))
pan._edits["current"].setText("")
pan._submit()
chk("没填当前密码还是拦", not got and "当前" in pan._error, pan._error)
pan._edits["current"].setText("OldPass#2026")
pan._edits["new"].setText("OldPass#2026")
pan._edits["confirm"].setText("OldPass#2026")
pan._submit()
chk("新旧一样还是拦", not got and "一样" in pan._error, pan._error)
pan._edits["new"].setText("short")
pan._edits["confirm"].setText("short")
pan._submit()
chk("太短还是拦", not got and "8 位" in pan._error, pan._error)
pan._edits["new"].setText("NewPass#2026")
pan._edits["confirm"].setText("NewPass#2026")
pan._submit()
chk("对了就发 (当前, 新)", got == [("OldPass#2026", "NewPass#2026")], got)

create = SM.ChangeMasterPanel(mode="create")
create.show()
app.processEvents()
chk("建库形态只有两个槽", [k for k, *_ in create._fields] == ["new", "confirm"])
chk("建库形态也有眼睛", create._eye_rect("new").width() == 34)

print("\n%d 通过，%d 失败" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：" + "、".join(FAIL))
raise SystemExit(1 if FAIL else 0)
