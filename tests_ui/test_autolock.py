"""自动锁定离屏测试：到点回锁屏、锁后库真的关上、活动能重置计时。

用法：python tests_ui/test_autolock.py
"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = tempfile.mkdtemp(prefix="pwm-lock-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

import main as app_main  # noqa: E402

win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()

# 1) 默认 5 分钟：刚操作过不该锁
assert v.should_autolock() is False, "刚解锁就被判该锁了"
print("1 刚活动：不锁 OK")

# 2) 把自动锁定改成 1 分钟，活动时间推到 61 秒前 → 该锁
v.data["settings"]["autolockMinutes"] = 1
v._last_touch = time.time() - 61
assert v.should_autolock() is True, "超过 1 分钟没锁"
print("2 超时 61 秒：判定该锁 OK")

# 3) 走 _check_idle → 回锁屏 + 库锁上
win._check_idle()
app.processEvents()
time.sleep(0.05)
for _ in range(30):          # 等 QTimer 900ms
    app.processEvents()
    time.sleep(0.05)
assert win._lock.isVisible(), "没回锁屏"
assert not win._list.isVisible(), "列表还露着"
assert not v.unlocked, "库还开着"
print("3 到点：回锁屏 + 库锁上 OK")

# 4) 锁屏后内存里没有明文
assert v.data is None and v.key is None, "锁了还留着明文/密钥"
print("4 锁后：data/key 已清空 OK")

# 5) 重新解锁能用，计时重置
win._try_unlock("demo123")
app.processEvents()
time.sleep(0.3)
for _ in range(10):
    app.processEvents()
    time.sleep(0.05)
v = win.vault                      # 多库后按密码进库可能换对象，读窗口手里那个
assert v.unlocked, "重新解锁失败"
assert v.idle_seconds() < 5, v.idle_seconds()
assert v.should_autolock() is False
print("5 再解锁：idle 计时重置 OK")

# 6) 活动会推后计时（touch）
v._last_touch = time.time() - 50
v.touch()
assert v.idle_seconds() < 2, v.idle_seconds()
print("6 touch 重置计时 OK")

# 7) 真的按一下键 → 计时重置（eventFilter 生效）
from PySide6.QtCore import QEvent, Qt as _Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402

v._last_touch = time.time() - 200
win._last_touch_push = 0.0
app.sendEvent(win, QKeyEvent(QEvent.Type.KeyPress, _Qt.Key.Key_A,
                             _Qt.KeyboardModifier.NoModifier, "a"))
app.processEvents()
assert v.idle_seconds() < 2, f"按键后计时没重置：{v.idle_seconds():.1f}s"
print("7 按键重置计时：", round(v.idle_seconds(), 2), "秒 OK")

print("\n全部通过")
