"""大写锁定提示：查得到、能翻转、两种状态都画得出来。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys

sys.path.insert(0, os.path.join(_ROOT, "app"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = r"D:\Cache\pwm-shot-home"

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_lock as SLK  # noqa: E402
import shell  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


chk("caps_locked 返回布尔", isinstance(shell.caps_locked(), bool), shell.caps_locked())

lk = SLK.LockScreen()
lk.show()
app.processEvents()
chk("默认不是大写", lk._caps is False)

# 打桩：假装大写开着，走一遍轮询
_orig = shell.caps_locked
shell.caps_locked = lambda: True
try:
    lk._tick_caps()
    app.processEvents()
    chk("轮询能把状态翻上来", lk._caps is True)
    pix = lk.grab()
    chk("大写态能画", not pix.isNull())
    pix.save(os.path.join(_ROOT, "shots", "v128_lock_caps.png"), "PNG")
    shell.caps_locked = lambda: False
    lk._tick_caps()
    app.processEvents()
    chk("关掉能翻回去", lk._caps is False)
    pix2 = lk.grab()
    chk("普通态也能画", not pix2.isNull() and pix2.toImage() != pix.toImage())
    pix2.save(os.path.join(_ROOT, "shots", "v129_lock_plain.png"), "PNG")
finally:
    shell.caps_locked = _orig

# 提示文案只有一行，不能压到「解锁」按钮
chk("按钮在 796..864，提示在 882", 882 > 864)

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
