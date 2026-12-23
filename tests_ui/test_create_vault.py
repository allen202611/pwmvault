"""首次建库链路离屏测试：真实库不存在 → 引导设定主密码 → 建库 → 解锁进列表。

用法：python tests_ui/test_create_vault.py
"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault, BadPassword  # noqa: E402
from screen_master import ChangeMasterPanel  # noqa: E402

tmpdir = tempfile.mkdtemp(prefix="pwm-create-")
dst = os.path.join(tmpdir, "vault.pvault")
assert not os.path.exists(dst)

# 1) 空壳库：exists() 为假，unlock 会失败
v = Vault(dst)
assert v.exists is False, "库文件不该存在"
try:
    v.unlock("whatever")
    raise AssertionError("空库不该能解锁")
except (BadPassword, FileNotFoundError, OSError):
    pass
print("1 空壳库：exists=False，解锁被拒 OK")

import main as app_main  # noqa: E402

# 2) 面板形态：create 模式只有两个字段，没有 current
pan = ChangeMasterPanel(None, mode="create")
assert set(pan._edits) == {"new", "confirm"}, set(pan._edits)
assert pan.PANEL.height() < 520, pan.PANEL
print("2 create 面板：两字段、无当前密码槽，高", pan.PANEL.height(), "OK")

# 3) 校验：太短 / 不一致都不许提交
pan._edits["new"].setText("abc")
pan._edits["confirm"].setText("abc")
pan._submit()
assert "8 位" in pan._error, pan._error
pan._edits["new"].setText("MyFirstVault")
pan._edits["confirm"].setText("MyFirstVaul")
pan._submit()
assert "不一致" in pan._error, pan._error
print("3 校验拦截：太短 / 不一致 OK")

# 4) 真窗口链路：没有库 → 锁屏提示 → 面板出现 → 建库 → 列表
win = app_main.AppWindow(v)
win.show()
app.processEvents()
win.open_create_master()
app.processEvents()
assert win._create is not None and win._create.isVisible(), "建库面板没出来"
assert win._create is not win._master, "建库面板不该和改密面板共用同一个对象"
print("4 首次启动：锁屏上弹出建库面板 OK")

# 5) 提交 → 落盘 → 自动解锁 → 进列表
win._create._edits["new"].setText("MyFirstVault")
win._create._edits["confirm"].setText("MyFirstVault")
win._create._submit()
app.processEvents()
assert v.exists, "建库后文件应存在"
assert win.vault.unlocked, "建库后应自动解锁"
assert win.vault.entries() == [], win.vault.entries()
print("5 建库：落盘 + 自动解锁 + 空条目 OK")

# 6) 重开：新密码能解，错的打不开
v2 = Vault(dst)
v2.load()
v2.unlock("MyFirstVault")
assert v2.unlocked
v2.lock()
try:
    v2.unlock("wrongpass")
    raise AssertionError("错密码不该解开")
except BadPassword:
    pass
print("6 重开：新主密码可解、错密码被拒 OK")

# 7) 加一条后保存 → 有备份
v2.unlock("MyFirstVault")
import time  # noqa: E402

v2.upsert({
    "id": "t1", "title": "测试站", "url": "test.example", "account": "me",
    "password": "pw123456", "notes": "", "totp": "",
    "createdAt": time.time(), "updatedAt": time.time(),
})
n = len(os.listdir(v2.backup_dir)) if os.path.isdir(v2.backup_dir) else 0
assert n >= 1, f"保存后应有滚动备份，实际 {n}"
print("7 首次保存：滚动备份", n, "份 OK")

# 8) 空态 → 新建第一条：列表从空态变出数据
win.show_list(animate=False)
app.processEvents()
assert win._list._empty is True, "空库应显示空态"
assert win._list._visible_sites() == 0
win.open_new_entry()
app.processEvents()
win._edit._edits["title"].setText("第一条")
win._edit._edits["account"].setText("me@mail.com")
win._edit._edits["password"].setText("pw123456789")
win._edit._submit()
app.processEvents()
assert win._list._empty is False, "有了条目就不再是空态"
assert win._list._visible_sites() == 1, win._list._visible_sites()
print("8 空态转第一条：空态消失、列表 1 个站点 OK")

print("\n全部通过")
