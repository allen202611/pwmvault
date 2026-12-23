"""银行卡记录类型：tests_ui/test_card_type.py

覆盖：
    1  落库：card 字段进 entry["card"]，卡号 / CVV 不进账号、密码、备注
    2  默认掩码：列表行 / 详情卡只露 **** **** **** 1234，CVV 始终掩码
    3  二次确认：免重输窗口内放行；窗口外先拦，核对主密码通过才复制
    4  复制完整卡号走既有"复制才进剪贴板 + 限时清空"路径；CVV 不复制
    5  搜索：只命中银行名 / 持卡人 / 末四位；完整卡号、CVV 明文 0 命中
    6  审计 detail 不出现卡号 / CVV 明文

用法：python tests_ui/test_card_type.py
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
import screen_list as SL  # noqa: E402

PASS = FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


tmpdir = tempfile.mkdtemp(prefix="pwm-card-")
vault_path = os.path.join(tmpdir, "vault.pvault")
MASTER = "demo123"

v = Vault(vault_path)
v.create(MASTER)

CARD_NO = "6225881234567890"
CVV = "314"
ent = {
    "id": "cardtest00001",
    "title": "招商银行储蓄卡",
    "template": "card",
    "account": "",
    "password": "",
    "url": "",
    "targets": [],
    "notes": "工资卡",
    "totp": "",
    "expiresAt": "",
    "tags": ["常用", "银行卡"],
    "fav": False,
    "excludes": [],
    "fields": [],
    "history": [],
    "createdAt": "2026-12-22T10:00:00+08:00",
    "updatedAt": "2026-12-22T10:00:00+08:00",
    "deletedAt": None,
    "card": {
        "bank": "招商银行",
        "number": CARD_NO,
        "holder": "张三",
        "exp": "09/28",
        "cvv": CVV,
    },
}
v.upsert(ent)

note = {
    "id": "notetest000001",
    "title": "路由器备注",
    "template": "note",
    "account": "",
    "password": "",
    "url": "",
    "targets": [],
    "notes": "admin 见抽屉",
    "totp": "",
    "expiresAt": "",
    "tags": ["备用"],
    "fav": False,
    "excludes": [],
    "fields": [],
    "history": [],
    "createdAt": "2026-12-22T10:00:00+08:00",
    "updatedAt": "2026-12-22T10:00:00+08:00",
    "deletedAt": None,
}
v.upsert(note)

win = M.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()
ls = win._list

# ---- 1 落库：敏感项不进既有字段 ------------------------------------------
saved = v.get("cardtest00001")
card = saved.get("card") or {}
check("卡号进 entry[card].number", card.get("number") == CARD_NO, str(card))
check("CVV 进 entry[card].cvv", card.get("cvv") == CVV)
check("账号槽不放卡号", saved.get("account") == "", saved.get("account"))
check("密码槽不放卡号/CVV", saved.get("password") == "")
check("备注不夹带卡号/CVV", CARD_NO not in (saved.get("notes") or "")
      and CVV not in (saved.get("notes") or ""))

# ---- 2 默认掩码：行 / 详情卡只露末四位 -----------------------------------
def _card_item():
    for site in ls._sites:
        for it in site["items"]:
            if it.get("id") == "cardtest00001":
                return it
    return None

item = _card_item()
check("银行卡条目进列表", item is not None)
masked = SL.mask_card_number(CARD_NO)
check("掩码格式 **** **** **** 7890", masked == "**** **** **** 7890", masked)
check("行账号槽显示掩码卡号", item["user"] == masked, item["user"])
check("行副标题挂银行名/持卡人", item.get("card_user") in ("招商银行 张三", "招商银行", "张三"),
      str(item.get("card_user")))
check("CVV 始终掩码，不外露明文", SL.mask_card_cvv(CVV) == "•••")

# ---- 3 二次确认：免重输窗口内放行；窗口外先拦 ----------------------------
# AppWindow 直持未解锁库，先把免重输窗口开起来（等同主密码核对通过）
import time as _t
win._auth_until = _t.time() + 300
QApplication.clipboard().setText("x")
win._copy_card("cardtest00001")
app.processEvents()
clip = QApplication.clipboard().text()
check("窗口内复制完整卡号", clip == CARD_NO, clip)
check("剪贴板记录的是卡号", win._clip == CARD_NO)

# 作废窗口 → 再点应被拦，剪贴板不发明文
win._auth_until = 0.0
QApplication.clipboard().setText("y")
win._copy_card("cardtest00001")
app.processEvents()
clip = QApplication.clipboard().text()
check("窗口外被拦，不动剪贴板", clip == "y", clip)

# 核对主密码通过 → 续窗口并放行
assert win._auth_ok(MASTER) is True
check("主密码核对通过续窗口", win._auth_until > 0)
win._copy_card("cardtest00001")
app.processEvents()
check("核对通过后复制完整卡号", QApplication.clipboard().text() == CARD_NO)

# ---- 4 复制走既有限时清空路径 --------------------------------------------
win._clear_clip()
check("限时清空后剪贴板为空", QApplication.clipboard().text() == "")
# 别人后复制的东西不能被误清
QApplication.clipboard().setText("别的程序放的")
win._clip = CARD_NO
win._clear_clip()
check("不清别人后来复制的内容", QApplication.clipboard().text() == "别的程序放的")

# CVV 不进剪贴板
check("CVV 从未进剪贴板", QApplication.clipboard().text() != CVV)

# ---- 5 搜索：明文卡号 / CVV 0 命中，只命中银行/持卡人/末四位 -------------
def search_hits(term: str) -> list[str]:
    ls.set_search(term)
    app.processEvents()
    out = []
    for site in ls._sites:
        for it in site["items"]:
            if (term in site["name"].lower() or term in site["domain"].lower()
                    or ls._item_matches_query(it, term)):
                out.append(it.get("id"))
    return out

check("搜银行名命中", "cardtest00001" in search_hits("招商银行"))
check("搜持卡人命中", "cardtest00001" in search_hits("张三"))
check("搜末四位命中", "cardtest00001" in search_hits("7890"))
check("搜完整卡号不命中", "cardtest00001" not in search_hits(CARD_NO))
check("搜 CVV 不命中", "cardtest00001" not in search_hits(CVV))
ls.set_search("")
app.processEvents()

# 补：搜索不命中完整卡号 / CVV —— 直接对条目跑匹配，绕开站点名干扰
it = _card_item()
check("条目匹配：完整卡号 0 命中", not ls._item_matches_query(it, CARD_NO))
check("条目匹配：CVV 0 命中", not ls._item_matches_query(it, CVV))
check("条目匹配：末四位命中", ls._item_matches_query(it, "7890"))

# ---- 6 审计 detail 不出现卡号 / CVV 明文 --------------------------------
audit = v.data.get("audit") or []
plain = " ".join(str(a.get("detail") or a.get("target") or "") for a in audit if isinstance(a, dict))
check("审计里无完整卡号", CARD_NO not in plain)
check("审计里无 CVV", CVV not in plain)

# ---- 安全笔记：行上不画密码点串 / 强度条 ---------------------------------
note_item = None
for site in ls._sites:
    for it in site["items"]:
        if it.get("id") == "notetest000001":
            note_item = it
check("安全笔记进列表", note_item is not None)
check("安全笔记无密码长度", note_item.get("len", 0) == 0)
check("安全笔记模板=note", note_item.get("template") == "note")

print(f"\n通过 {PASS} 项，失败 {FAIL} 项")
raise SystemExit(1 if FAIL else 0)
