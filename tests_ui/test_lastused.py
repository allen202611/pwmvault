"""上次用过：mark_used 双写、编辑不抹平、详情卡读得到。

真 bug 背景：桌面端读 lastUsedAt、后端 mark_used 写 lastUsed、upsert 整条替换。
结果是"复制了一百次也显示没用过"，而且改一次密码就把记录抹掉。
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
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-used-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import screen_list as SL                                     # noqa: E402
from pwm.vault import Vault                                  # noqa: E402

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def mk(i, title, pwd="Aa1!xxxxxxxx"):
    return {"id": "e%d" % i, "title": title, "account": "u%d@x.com" % i,
            "password": pwd, "totp": "", "url": "https://site%d.example.com" % i,
            "targets": [], "template": "login", "excludes": [], "fields": [], "tags": [],
            "fav": False, "expiresAt": "", "notes": "",
            "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


tmp = tempfile.mkdtemp(prefix="pwm-used-vault-")
path = os.path.join(tmp, "vault.pvault")
v = Vault(path)
v.create("TestVault2026")
v.upsert(mk(1, "招商银行"))
v.upsert(mk(2, "GitHub"))

# 1) mark_used 双写
v.mark_used("e1")
e1 = v.get("e1")
chk("mark_used 写 lastUsed", bool(e1.get("lastUsed")), e1.get("lastUsed"))
chk("mark_used 同时写 lastUsedAt", bool(e1.get("lastUsedAt")), e1.get("lastUsedAt"))
chk("两个字段同值", e1.get("lastUsed") == e1.get("lastUsedAt"))

stamp = e1["lastUsedAt"]

# 2) 编辑（upsert）之后不能被抹平
edited = dict(e1)
edited["password"] = "Bb2@yyyyyyyy"        # 改密码，走历史那条分支
edited["lastUsedAt"] = None                 # 编辑表单本来就不带
edited["lastUsed"] = ""
v.upsert(edited)
after = v.get("e1")
chk("编辑后 lastUsed 还在", after.get("lastUsed") == stamp, after.get("lastUsed"))
chk("编辑后 lastUsedAt 还在", after.get("lastUsedAt") == stamp)
chk("改密码仍记进历史", len(after.get("history") or []) == 1, after.get("history"))

# 3) 重开库仍在
v.lock()
v2 = Vault(path)
v2.unlock("TestVault2026")
chk("重开库 lastUsedAt 还在", v2.get("e1").get("lastUsedAt") == stamp)

# 4) 列表屏读得到，且 lastUsedAt 优先
entries = v2.entries()
ls = SL.ListScreen(None, entries=entries)
used = {}
for s in ls._sites:
    for it in s["items"]:
        used[it["id"]] = it.get("used")
chk("列表带出 used", used.get("e1") == stamp, used.get("e1"))
chk("没用过的条目是空", used.get("e2") == "" or used.get("e2") is None, used.get("e2"))

legacy = [mk(3, "老库条目")]
legacy[0]["lastUsed"] = "2026-11-01T08:00:00+08:00"     # 只有老字段
ls2 = SL.ListScreen(None, entries=legacy)
it2 = ls2._sites[0]["items"][0]
chk("老字段 lastUsed 也能读", it2.get("used") == "2026-11-01T08:00:00+08:00", it2.get("used"))

# 5) 人话时间
chk("空时间不出文案", SL._ago("") == "")
chk("乱填不出文案", SL._ago("不是时间") == "")
chk("正常时间能出文案", SL._ago("2026-12-21T10:00:00+08:00") != "")
# 6) 详情卡绘制不炸（有 used 时多画一段）
ls.select_entry("e1")
ls.resize(SL.W, SL.H)
img = ls.grab()
chk("带上次用过的详情卡能画出来", not img.isNull())

print(f"\n通过 {len(OK)}，失败 {len(FAIL)}")
sys.exit(0 if not FAIL else 1)
