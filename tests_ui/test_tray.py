"""托盘与关窗行为离屏测试：菜单三项接通、关窗收进托盘、退出才真退。

用法：python tests_ui/test_tray.py
"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = tempfile.mkdtemp(prefix="pwm-tray-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

import main as app_main  # noqa: E402

win = app_main.AppWindow(v)
win.show()
win.install_tray()
app.processEvents()

# 1) 托盘存在，菜单顺序对
tray = win._tray
assert tray is not None, "没有托盘"
acts = [a.text() for a in tray._icon.contextMenu().actions() if not a.isSeparator()]
assert acts == ["显示密码保险柜", "同步一次", "无人值守解锁（给巧手）", "锁定", "退出"], acts
print("1 托盘菜单：", " / ".join(acts), "OK")

# 2) 菜单项都接到信号
fired = []
tray.show_requested.connect(lambda: fired.append("show"))
tray.sync_requested.connect(lambda: fired.append("sync"))
tray.lock_requested.connect(lambda: fired.append("lock"))
tray.quit_requested.connect(lambda: fired.append("quit"))
for a in tray._icon.contextMenu().actions():
    if a.isSeparator():
        continue
    a.trigger()
app.processEvents()
assert fired == ["show", "sync", "lock", "quit"], fired
print("2 菜单触发：", fired, "OK")
win._quitting = False          # 上面把「退出」也点了，复位继续测关窗
if not v.unlocked:
    v.unlock("demo123")

# 3) 单击托盘图标 = 显示
fired.clear()
tray._on_activated(app_main.QSystemTrayIcon.ActivationReason.Trigger) \
    if hasattr(app_main, "QSystemTrayIcon") else tray._on_activated(tray._icon.ActivationReason.Trigger)
app.processEvents()
assert fired == ["show"], fired
print("3 单击图标 = 显示 OK")

# 4) 关窗：收进托盘，进程不退
win.show()
app.processEvents()
assert win.isVisible()
win.close()
app.processEvents()
assert not win.isVisible(), "关窗后窗口应隐藏"
assert win._quitting is False, "关窗不该标记退出"
print("4 关窗 = 隐藏到托盘 OK")

# 5) 托盘"退出"走 quit_app：标记退出 + 库锁上
win._quitting = False
win.quit_app()
app.processEvents()
assert win._quitting is True, "退出前应标记 _quitting"
assert not v.unlocked, "退出时应把库锁上"
print("5 退出 = 标记 + 锁库 OK")

# 6) 图标不是空图
pm = tray._icon.icon().pixmap(32, 32)
assert not pm.isNull(), "托盘图标是空的"
print("6 托盘图标：", pm.width(), "x", pm.height(), "OK")

print("\n全部通过")
