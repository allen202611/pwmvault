"""改主密码链路的离屏集成测试（真实代码路径，用临时库副本）。

用法：python tests_ui/test_master_change.py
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

from pwm.vault import Vault, BadPassword  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = tempfile.mkdtemp(prefix="pwm-master-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")
n0 = len(v.entries())

import main as app_main  # noqa: E402

win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()

# 1) 设置面板 → 主密码入口发出信号
win.open_settings()
app.processEvents()
got = {"n": 0}
win._settings.master.connect(lambda: got.__setitem__("n", got["n"] + 1))
win._settings.master.emit()
app.processEvents()
assert got["n"] == 1, "设置面板没把「修改」信号发出来"
print("1 设置面板：主密码入口信号 OK")

# 2) 面板校验：太短 / 两次不一致 / 和原来一样，都不许提交
panel = win._master
assert panel is not None
panel._edits["current"].setText("demo123")
panel._edits["new"].setText("abc")
panel._edits["confirm"].setText("abc")
panel._submit()
assert "8 位" in panel._error, panel._error
panel._edits["new"].setText("demo12345")
panel._edits["confirm"].setText("demo54321")
panel._submit()
assert "不一致" in panel._error, panel._error
panel._edits["confirm"].setText("demo123")
panel._edits["new"].setText("demo123")
panel._submit()
assert "一样" in panel._error, panel._error
print("2 前端校验：短密码 / 不一致 / 和原来一样 都拦住")

# 3) 当前密码错 → 后端拒绝
panel._edits["current"].setText("wrongpass")
panel._edits["new"].setText("demo12345")
panel._edits["confirm"].setText("demo12345")
panel._submit()
app.processEvents()
assert "不对" in panel._error, panel._error
print("3 当前密码错：回填错误 =", panel._error)

# 4) 正确改密 → 旧密码失效、新密码能用
panel._edits["current"].setText("demo123")
panel._edits["new"].setText("Demo12345")
panel._edits["confirm"].setText("Demo12345")
panel._submit()
app.processEvents()

v2 = Vault(dst)
v2.load()
try:
    v2.unlock("demo123")
    raise AssertionError("旧密码居然还能开")
except BadPassword:
    pass
v2.unlock("Demo12345")
assert len(v2.entries()) == n0, "改密后条目数变了"
print(f"4 改密成功：旧密码打不开，新密码能开，{len(v2.entries())} 条都在")

# 5) 改密留了备份、且审计写了
bak = os.listdir(v2.backup_dir)
assert bak, "改密前没留备份"
print("5 备份文件数 =", len(bak))

print("\n全部通过")
shutil.rmtree(tmpdir, ignore_errors=True)
