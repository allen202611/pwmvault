"""导入导出在 Main 里接线的离屏测试：设置入口 → IOPanel → 导出 → 合并回列表。

用法：python tests_ui/test_io_wire.py
"""

import hashlib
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

demo = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmp = tempfile.mkdtemp(prefix="pwm-io-")
mine_path = os.path.join(tmp, "mine.pvault")
other_dir = os.path.join(tmp, "other")
os.makedirs(other_dir, exist_ok=True)
other_path = os.path.join(other_dir, "vault.pvault")
shutil.copy2(demo, mine_path)
shutil.copy2(demo, other_path)

# 造一个「别人的库」：别的密码 + 多一条 Notion + 改掉 GitHub 的记录
o = Vault(other_path)
o.load()
o.unlock("demo123")
o.change_master("demo123", "Other999")
o.data.setdefault("entries", []).append({
    "id": "e2e-notion-0001", "title": "Notion", "template": "login",
    "account": "me@example.com", "password": "NotionPwd#2026",
    "url": "https://www.notion.so", "createdAt": "2026-12-20T10:00:00",
    "updatedAt": "2026-12-20T10:00:00",
})
o.save()
o.lock()

import main as app_main  # noqa: E402

v = Vault(mine_path)
v.load()
v.unlock("demo123")
n0 = len(v.entries())

win = app_main.AppWindow(v)
win.resize(760, 1340)
win.show()
win.show_list(animate=False)
app.processEvents()

# 1) 设置面板 → 导入导出入口
win.open_settings()
app.processEvents()
win._settings.io.emit()
app.processEvents()
assert win._io is not None and win._io.isVisible(), "设置里的「导入导出」没把面板打开"
print("1 设置入口：IOPanel 已打开且可见")

# 2) 导出：信封原件、字节级一致、无明文
dest = os.path.join(tmp, "backup-2026.pvault")
out = win._io.export_to(dest)
assert out and os.path.exists(out), "导出没落盘"
h1 = hashlib.sha256(open(mine_path, "rb").read()).hexdigest()
h2 = hashlib.sha256(open(out, "rb").read()).hexdigest()
assert h1 == h2, "导出件和源库不一致"
raw = open(out, "rb").read()
for leak in ("微信", "NotionPwd#2026", "138****"):
    assert leak.encode("utf-8") not in raw, f"导出件里有明文 {leak}"
print(f"2 导出：{os.path.basename(out)} 与源库 sha256 全等，无明文")

# 3) 从别人的库合并（不同主密码）
win._io.stage_import(other_path)
app.processEvents()
res = win._io.confirm_import("Other999")
app.processEvents()
assert res.get("added", 0) >= 1, f"没合并进新条目：{res}"
n1 = len(v.entries())
assert n1 == n0 + res["added"], f"落库条目数不对 {n0}->{n1} added={res['added']}"
assert any(e.get("title") == "Notion" for e in v.entries()), "Notion 没进来"
print(f"3 合并：新增 {res['added']} / 更新 {res['updated']} / 跳过 {res['skipped']}，{n0}->{n1} 条")

# 4) 列表屏跟着刷新了
win._io_imported(res)
app.processEvents()
assert win._list is not None
print("4 列表刷新：toast + entries 更新没炸")

# 5) 错密码：人话报错、库不动
before = len(v.entries())
win._io.stage_import(other_path)
app.processEvents()
bad = win._io.confirm_import("wrongone")
app.processEvents()
assert bad.get("added", 0) == 0 and bad.get("updated", 0) == 0 and bad.get("skipped", 0) == 0, bad
assert len(v.entries()) == before, "错密码居然改了库"
print("5 错密码：零改动，仍解锁可用")

print("\n全部通过")
win.close()
shutil.rmtree(tmp, ignore_errors=True)
