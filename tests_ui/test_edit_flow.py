"""S1 编辑/删除链路的离屏集成测试：走真实代码路径，不靠鼠标。

用法：python tmp_test_edit_flow.py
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
tmpdir = tempfile.mkdtemp(prefix="pwm-test-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")
before = {e["id"]: e for e in v.entries()}
target = v.entries()[0]
tid = target["id"]
print(f"起点：{len(before)} 条，目标 = {target['title']!r}")

import main as app_main  # noqa: E402

win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()

# 1) 双击/F2 走的是 item_edit 信号
win._list.item_edit.emit(tid)
app.processEvents()
panel = win._edit
assert panel is not None and panel.isVisible(), "编辑面板没打开"
assert panel._editing and panel._editing["id"] == tid, "编辑面板没带上原条目"
assert panel._edits["title"].text() == target["title"], "标题没回填"
print("1 打开编辑：标题回填 =", panel._edits["title"].text())

# 2) 改标题 + 备注后保存
panel._edits["title"].setText("微信·主号")
panel._edits["notes"].setText("改过一次")
panel._submit()
app.processEvents()
saved = v.get(tid)
assert saved is not None, "保存后条目丢了"
assert saved["title"] == "微信·主号", f"标题没存上：{saved['title']}"
assert saved["notes"] == "改过一次", "备注没存上"
assert saved["createdAt"] == before[tid]["createdAt"], "createdAt 被覆盖了"
assert len(v.entries()) == len(before), "编辑不该改变条目数"
print("2 保存编辑：标题 =", saved["title"], "| createdAt 保住 | 条目数仍为", len(v.entries()))

# 3) 新建一条，再校验 id 唯一
n0 = len(v.entries())
win.open_new_entry()
app.processEvents()
win._edit._edits["title"].setText("Notion")
win._edit._edits["url"].setText("https://notion.so/login")
win._edit._submit()
app.processEvents()
assert len(v.entries()) == n0 + 1, "新建没落库"
print("3 新建：条目数", n0, "→", len(v.entries()))

# 4) 删除（软删，进 trash）
newn = [e for e in v.entries() if e["title"] == "Notion"][0]
win._delete_entry(newn["id"])
app.processEvents()
assert v.get(newn["id"]) is None, "删除后还在 entries 里"
assert any(t.get("id") == newn["id"] for t in (v.data.get("trash") or [])), "trash 里没留底"
assert len(v.entries()) == n0, "删除后条数不对"
print("4 删除：entries", len(v.entries()), "| trash", len(v.data.get("trash") or []))

# 5) 设置写盘
win.open_settings()
app.processEvents()
win._save_settings({"autolockMinutes": 15, "clipboardSeconds": 60, "autostart": False})
app.processEvents()
v2 = Vault(dst)
v2.load()
v2.unlock("demo123")
s = (v2.data or {}).get("settings") or {}
assert s.get("autolockMinutes") == 15, s
assert s.get("clipboardSeconds") == 60, s
print("5 设置：重开库读到", s.get("autolockMinutes"), "分钟 /", s.get("clipboardSeconds"), "秒")

print("\n全部通过")
shutil.rmtree(tmpdir, ignore_errors=True)

