"""锁定快捷键（Ctrl+Alt+P）离屏测试。

用法：python tests_ui/test_hotkey.py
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
import shell  # noqa: E402
import screen_settings as SS  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = tempfile.mkdtemp(prefix="pwm-hotkey-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

import main as app_main  # noqa: E402

# 1) 设置面板第 4 个步进就是它
keys = [r[0] for r in SS.ROWS]
assert keys == ["language", "autolockMinutes", "clipboardSeconds", "genLength",
                "autostart", "hotkey"], keys
print("1 设置行：", " / ".join(keys), "OK")

# 2) 面板：默认关，点一下变开，保存值带出去
pan = SS.SettingsPanel(None)
pan.load({}, autostart=False)
assert pan._values["hotkey"] is False
pan._shift("hotkey", +1)
assert pan._values["hotkey"] is True
assert pan._label("hotkey") == "开", pan._label("hotkey")
assert pan.result()["hotkey"] is True
print("2 面板：关 → 开，标签 =", pan._label("hotkey"), "OK")

# 3) 窗口：探针常开（填入热键 Ctrl+Shift+V 也靠它），开关只管“锁定快捷键”是否响应
win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()
assert win._hotkey_timer.isActive() is True, "探针应该常开"
assert win._hotkey_on is False, "锁定快捷键默认关"
win.apply_hotkey(True)
assert win._hotkey_on is True and win._hotkey_timer.isActive() is True
win.apply_hotkey(False)
assert win._hotkey_on is False and win._hotkey_timer.isActive() is True
print("3 探针常开、开关只控锁定键 OK")

# 4) 按到 Ctrl+Alt+P → 回锁屏（把探测函数换成恒真）
win.apply_hotkey(True)
shell.hotkey_down = lambda: True
win._hotkey_at = 0.0
win._poll_hotkey()
app.processEvents()
for _ in range(30):
    app.processEvents()
    time.sleep(0.05)
assert win._lock.isVisible(), "没回锁屏"
assert not v.unlocked, "热键锁了但库还开着"
print("4 触发：回锁屏 + 库锁上 OK")

# 5) 按住不放：1.5 秒内不重复触发
win.show_list(animate=False)
app.processEvents()
v.unlock("demo123")
win._hotkey_at = time.time()
win._poll_hotkey()
app.processEvents()
assert win._list.isVisible(), "按住不该连环锁"
print("5 去抖：按住不连环锁 OK")

# 6) 关掉之后按了也不响应
win.apply_hotkey(False)
win._hotkey_at = 0.0
win._poll_hotkey()
app.processEvents()
assert win._list.isVisible(), "关了还响应"
print("6 关掉后不响应 OK")

# 7) 真的探测函数在没按键时返回 False
del shell.hotkey_down
import importlib  # noqa: E402

importlib.reload(shell)
assert shell.hotkey_down() is False, "没人按键却报按下了"
print("7 实探测：没人按 = False OK")

print("\n全部通过")
