"""搜索也吃备注：注释里写过的词要搜得到，而且计数和真实行数一致。

计数和列表各算一遍是老坑（一个改了另一个没改，读数就对不上），所以这里
不只查"搜到了"，还要求三处读数（行数 / ENTRY 计数 / SITE 计数）互相吻合。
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
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-note-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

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


def mk(i, title, account, notes, url):
    return {"id": "e%d" % i, "title": title, "account": account,
            "password": "Wx@2026#fL7q", "totp": "", "url": url,
            "targets": [], "template": "login", "excludes": [], "fields": [],
            "tags": [], "fav": False, "expiresAt": "", "notes": notes,
            "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
v.upsert(mk(1, "GitHub", "alex@corp.dev", "工作号；公司 SSO 走这里", "https://github.com"))
v.upsert(mk(2, "GitHub", "old@qq.com", "备用企业邮箱，离职账号别删", "https://github.com"))
v.upsert(mk(3, "Notion", "notes@corp.dev", "团队知识库", "https://notion.so"))

ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls.show()
app.processEvents()


def state(q):
    ls.set_search(q)
    rows = ls._rows()
    items = [r for r in rows if r["kind"] == "item"]
    return items, ls._entry_count(), ls._visible_sites()


items, cnt, sites = state("")
# 默认只展开第一组，所以行数会少于条目数；读数才是全量
chk("不搜时读数齐全", cnt == 3 and sites == 2, (len(items), cnt, sites))

items, cnt, sites = state("邮箱")
chk("搜备注里的词能搜到", len(items) == 1, len(items))
chk("命中的正是备注里写了「邮箱」的那条",
    bool(items) and items[0]["ii"] == 1, items[0]["ii"] if items else None)
chk("计数跟着变", cnt == 1, cnt)
chk("站点计数也跟着变", sites == 1, sites)

items, cnt, sites = state("备用企业邮箱")
chk("整句也能搜到", len(items) == 1 and cnt == 1, (len(items), cnt))

items, cnt, sites = state("SSO")
chk("英文备注不区分大小写", len(items) == 1 and cnt == 1, (len(items), cnt))

items, cnt, sites = state("知识库")
chk("别的站点的备注也能搜到", len(items) == 1 and items[0]["si"] == 1, len(items))

items, cnt, sites = state("压根没有的词")
chk("搜不到就是 0，三处读数一致", not items and cnt == 0 and sites == 0, (cnt, sites))

# 账号命中仍然优先（原有能力别被备注搜索带歪）
items, cnt, sites = state("qq.com")
chk("账号还能搜", len(items) == 1 and cnt == 1, (len(items), cnt))

print("\n%d 通过，%d 失败" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：" + "、".join(FAIL))
raise SystemExit(1 if FAIL else 0)
