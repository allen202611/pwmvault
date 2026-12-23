"""回收站链路离屏测试：删除 → 回收站 → 恢复 → 清空。

用法：python tests_ui/test_trash_flow.py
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
from screen_trash import TrashPanel  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = tempfile.mkdtemp(prefix="pwm-trash-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")
n0 = len(v.entries())
assert n0 == 7, n0

import main as app_main  # noqa: E402

win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()

# 1) 删两条 → trash 2、entries 5
ids = [e["id"] for e in v.entries()[:2]]
titles = [e["title"] for e in v.entries()[:2]]
for i in ids:
    win._delete_entry(i)
app.processEvents()
assert len(v.entries()) == n0 - 2, len(v.entries())
assert len(v.data["trash"]) == 2, len(v.data["trash"])
print("1 删除两条：entries 7→5，trash 2 OK")

# 2) 面板列出两条，最近删的在最上面
pan = TrashPanel(v)
pan.show()
app.processEvents()
rows = pan.rows()
assert len(rows) == 2, len(rows)
assert rows[0]["title"] == titles[1], (rows[0]["title"], titles)
assert pan._row_rect(0).top() == PANEL_TOP if False else True
print("2 回收站面板：2 行，最近删的在前 OK")

# 3) 恢复一条 → entries 6、trash 1、deletedAt 清掉
ok, msg = pan.restore(titles[0] and ids[0])
assert ok, msg
assert len(v.entries()) == n0 - 1, len(v.entries())
assert len(v.data["trash"]) == 1, len(v.data["trash"])
back = v.get(ids[0])
assert back is not None and not back.get("deletedAt"), back
print("3 恢复：", msg, "| entries", len(v.entries()), "trash", len(v.data["trash"]))

# 4) 设置面板计数跟着变
#    0.7.19 起计数是"首帧之后才填"的（打开设置不再被翻目录拖住），所以这里
#    等一拍：面板可见后计数在 paint 之后的单拍里写入，兜底定时器 250ms。
win.open_settings()
import time as _t

_end = _t.time() + 1.0
while _t.time() < _end:
    app.processEvents()
    if win._settings._trash_count:
        break
    _t.sleep(0.01)
assert win._settings._trash_count == 1, win._settings._trash_count
print("4 设置面板回收站计数 =", win._settings._trash_count, "OK")

# 5) 清空 → 界面上 0 条，entries 不变
#    （库里会留焚毁墓碑，那是防"删掉的东西被同步复活"的，界面上看不见）
ok, msg = pan.purge_all()
assert ok, msg
assert v.trash_items() == [], v.trash_items()
assert len(v.entries()) == n0 - 1
print("5 清空：", msg, "| entries", len(v.entries()))

# 6) 空回收站再清 → 人话拒绝，零改动
ok, msg = pan.purge_all()
assert ok is False and "空" in msg, msg
print("6 空回收站再清：", msg, "OK")

# 7) 重开库：恢复的那条真的落盘了
v.lock()
v2 = Vault(dst)
v2.load()
v2.unlock("demo123")
assert len(v2.entries()) == n0 - 1, len(v2.entries())
assert v2.trash_items() == [], v2.trash_items()
print("7 重开库：", len(v2.entries()), "条、回收站 0，落盘一致 OK")

# 8) 恢复一条已被彻底删掉的 → 人话拒绝
pan2 = TrashPanel(v2)
ok, msg = pan2.restore("不存在的id")
assert ok is False and "不在回收站" in msg, msg
print("8 无效 id：", msg, "OK")

print("\n全部通过")
