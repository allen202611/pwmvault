"""标签筛选：tests_ui/test_tags_filter.py

覆盖：
    1  只显示实际出现过的标签；无标签的条目不进标签排
    2  单选 / 多标签叠加（AND）筛选，结果计数与行数一致
    3  标签筛选可与收藏、搜索叠加
    4  再点一次取消标签；无标签时不留空行、不越界
    5  编辑页回填标签（逗号分隔），保存落库成数组

用法：python tests_ui/test_tags_filter.py
"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402
import main as M  # noqa: E402

PASS = FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


tmpdir = tempfile.mkdtemp(prefix="pwm-tags-")
vault_path = os.path.join(tmpdir, "vault.pvault")
MASTER = "demo123"

v = Vault(vault_path)
v.create(MASTER)

NOW = "2026-12-22T10:00:00+08:00"


def _mk(eid, title, tags, fav=False, account="u", notes=""):
    return {
        "id": eid, "title": title, "template": "login",
        "account": account, "password": "pw123456", "url": "", "targets": [],
        "notes": notes, "totp": "", "expiresAt": "", "tags": list(tags),
        "fav": bool(fav), "excludes": [], "fields": [], "history": [],
        "createdAt": NOW, "updatedAt": NOW, "deletedAt": None,
    }


# 常用+工作：收藏；常用+备用；只工作；无标签
v.upsert(_mk("t1", "GitHub", ["常用", "工作"], fav=True))
v.upsert(_mk("t2", "邮箱", ["常用", "备用"]))
v.upsert(_mk("t3", "VPN", ["工作"]))
v.upsert(_mk("t4", "无标签条目", []))

win = M.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()
ls = win._list


def visible_ids() -> list[str]:
    out = []
    for r in ls._rows():
        if r["key"][0] == "item":
            out.append(ls._sites[r["si"]]["items"][r["ii"]].get("id"))
    return out


def row_count() -> int:
    return len([r for r in ls._rows() if r["key"][0] == "item"])


# ---- 1 标签排只出现实际用过的标签 ---------------------------------------
chips = [t for t, _r in ls._tag_chips()]
check("标签排出现 常用/工作/备用", set(chips) == {"常用", "工作", "备用"}, str(chips))
check("无标签条目不产生标签", "无标签条目" not in chips)

# ---- 2 单选 + 多标签叠加（AND）------------------------------------------
ls.set_tag_filter(["常用"])
app.processEvents()
check("单选「常用」命中 2 条", set(visible_ids()) == {"t1", "t2"}, str(visible_ids()))
check("计数与行数一致", ls._entry_count() == row_count() == 2)

ls.set_tag_filter(["常用", "工作"])
app.processEvents()
check("叠加「常用+工作」只命中 t1", set(visible_ids()) == {"t1"}, str(visible_ids()))
check("叠加计数与行数一致", ls._entry_count() == row_count() == 1)

ls.set_tag_filter(["工作"])
app.processEvents()
check("单选「工作」命中 t1/t3", set(visible_ids()) == {"t1", "t3"}, str(visible_ids()))

# 再点一次取消
ls._toggle_tag("工作")
app.processEvents()
check("再点一次取消标签", ls._tag_filter == set(), str(ls._tag_filter))
check("取消后回到 4 条", ls._entry_count() == 4, str(ls._entry_count()))

# ---- 3 标签 × 收藏 × 搜索 叠加 -------------------------------------------
ls.set_tag_filter(["工作"])
ls._fav_only = True
app.processEvents()
check("标签×收藏 只命中收藏的 t1", set(visible_ids()) == {"t1"}, str(visible_ids()))

ls.set_search("VPN")
app.processEvents()
check("标签×收藏×搜索 0 命中（VPN 不收藏）", visible_ids() == [], str(visible_ids()))

ls.set_tag_filter([])
ls._fav_only = False
ls.set_search("VPN")
app.processEvents()
check("搜索「VPN」命中 t3", set(visible_ids()) == {"t3"}, str(visible_ids()))
ls.set_search("")
app.processEvents()

# ---- 4 无标签条目在筛选后不留空行 -----------------------------------------
ls.set_tag_filter(["备用"])
app.processEvents()
check("「备用」只命中 t2", set(visible_ids()) == {"t2"}, str(visible_ids()))
# 标签排坐标不越过视口底边
for _t, r in ls._tag_chips():
    check("标签片不越界", r.bottom() <= 1340 and r.right() <= 760)

# ---- 5 编辑页：标签回填 + 落库成数组 -------------------------------------
from screen_edit import EditPanel  # noqa: E402

panel = EditPanel(win)
panel.set_entry(v.get("t1"))
check("编辑页回填标签逗号分隔", panel._edits["tags"].text() == "常用，工作",
      repr(panel._edits["tags"].text()))

# 走一遍保存：把标签改成「常用, 健身」
panel._edits["tags"].setText("常用, 健身")
entry = panel._build_entry()
check("保存落库 tags 为数组", entry["tags"] == ["常用", "健身"], str(entry["tags"]))

# 空标签串 → 空数组
panel._edits["tags"].setText(" ， ")
entry = panel._build_entry()
check("空标签串落库为空数组", entry["tags"] == [])

print(f"\n通过 {PASS} 项，失败 {FAIL} 项")
raise SystemExit(1 if FAIL else 0)
