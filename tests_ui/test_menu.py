"""右键菜单：内容对、动作对、不该出现的项不出现。

菜单弹窗本身（exec）会阻塞，测不了；所以测的是"菜单该有什么"（_menu_spec）
和"选了之后干什么"（_menu_action）这两层，弹窗只负责把它们贴到屏幕上。
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-menu-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
from pwm.vault import Vault  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def mk(i, title, totp="", fav=False):
    return {"id": "e%d" % i, "title": title, "account": "u%d@corp.dev" % i,
            "password": "Wx@2026#fL7q", "totp": totp, "url": "https://%s.com" % title.lower(),
            "targets": [], "template": "login", "excludes": [], "fields": [], "tags": [],
            "fav": fav, "expiresAt": "", "notes": "",
            "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.upsert(mk(1, "GitHub", totp="JBSWY3DPEHPK3PXP", fav=True))
v.upsert(mk(2, "Notion"))

ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls.show()
app.processEvents()

rows = ls._rows()
item_row = next(r for r in rows if r["kind"] == "item")
site_row = next(r for r in rows if r["kind"] == "site")


def labels(spec):
    return [r[0] for r in spec[1] if r]


title, spec = ls._menu_spec(item_row["rect"].center())
chk("右键条目：标题是站点 · 身份", "·" in title, title)
chk("右键条目：能复制密码", "复制密码" in labels((title, spec)))
chk("右键条目：能复制账号", "复制账号" in labels((title, spec)))
chk("有 2FA 的条目多一项复制验证码", "复制验证码" in labels((title, spec)))
chk("收藏着的条目显示「取消收藏」", "取消收藏" in labels((title, spec)))
chk("能直接删除", any("删除" in x for x in labels((title, spec))), labels((title, spec)))
chk("删除项写清了可恢复", any("可恢复" in x for x in labels((title, spec))),
    labels((title, spec)))
chk("右键即选中那一行", ls._sel_key == ("item", 0, 0), ls._sel_key)

# 没 2FA / 没收藏的条目
ls._sel_key = ("item", 0, 1)
title2, spec2 = ls._menu_spec(item_row["rect"].center())   # 这一行的坐标现在指向第一条
chk("坐标仍解析到被点的那条", title2.endswith("默认"), title2)

v2 = Vault(os.path.join(os.environ["LOCALAPPDATA"], "v2.pvault"))
v2.create("TestVault2026")
v2.unlock("TestVault2026")
v2.upsert(mk(7, "Plain"))
ls2 = SL.ListScreen(entries=v2.entries())
ls2.resize(SL.W, SL.H)
ls2.show()
app.processEvents()
r2 = next(r for r in ls2._rows() if r["kind"] == "item")
t2, s2 = ls2._menu_spec(r2["rect"].center())
chk("没 2FA 就不出现验证码项", "复制验证码" not in labels((t2, s2)), labels((t2, s2)))
chk("没收藏显示「收藏」", "收藏" in labels((t2, s2)), labels((t2, s2)))

t3, s3 = ls._menu_spec(site_row["rect"].center())
chk("右键站点：能新建、能收组", "新建条目" in labels((t3, s3))
    and ("收起这一组" in labels((t3, s3)) or "展开这一组" in labels((t3, s3))), labels((t3, s3)))

t4, s4 = ls._menu_spec(QPoint(SL.W - 8, SL.H - 8))       # 门板外的空白
chk("右键空白：是全局那几项", labels((t4, s4))[:3] == ["新建条目", "设置", "导入导出"],
    labels((t4, s4)))
chk("右键空白：带锁定", "锁定" in labels((t4, s4)))

# ---- 动作 ----
got = {}
for sig in ("copy_entry", "copy_account", "copy_totp", "item_edit", "item_delete",
            "toggle_fav", "new_item", "settings", "io_panel", "backup_now", "locked"):
    getattr(ls, sig).connect(lambda *a, _s=sig: got.setdefault(_s, a))

ls._sel_key = ("item", 0, 0)
ls._menu_action("copy")
chk("复制密码发的是 entry id", got.get("copy_entry") == ("e1",), got.get("copy_entry"))
ls._menu_action("copy_user")
chk("复制账号走同一条通道", "copy_account" in got, list(got))
ls._menu_action("copy_totp")
chk("取验证码发 entry id", got.get("copy_totp") == ("e1",), got.get("copy_totp"))
ls._menu_action("edit")
chk("编辑发 entry id", got.get("item_edit") == ("e1",), got.get("item_edit"))
ls._menu_action("fav")
chk("收藏发 entry id", got.get("toggle_fav") == ("e1",), got.get("toggle_fav"))
ls._menu_action("delete")
chk("删除发 entry id", got.get("item_delete") == ("e1",), got.get("item_delete"))

ls._menu_action("new")
ls._menu_action("settings")
ls._menu_action("io")
ls._menu_action("backup")
ls._menu_action("lock")
chk("全局那几项各自发对应信号",
    all(k in got for k in ("new_item", "settings", "io_panel", "backup_now", "locked")),
    list(got))

before = ls._sites[0]["expanded"]
ls._sel_key = ("site", 0)
ls._menu_action("toggle")
chk("展开/收起真的翻过来了", ls._sites[0]["expanded"] != before,
    (before, ls._sites[0]["expanded"]))

fav_before = ls._fav_only
ls._menu_action("fav_only")
chk("只看收藏真的切了", ls._fav_only != fav_before, (fav_before, ls._fav_only))

print("\n%d 通过，%d 失败" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：" + "、".join(FAIL))
raise SystemExit(1 if FAIL else 0)
