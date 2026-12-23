"""证件类型列表 / 详情卡：tests_ui/test_list_doctypes.py

覆盖：
    1  四类条目（cn_id / us_dl / tw_id / login）进列表：行数、矩形不越界、
       证件行第二行只有后四位（与 doc_types.mask 期望值比对）；login 老外观不变
    2  搜索口径：完整身份证号 0 命中、后四位 1 命中、姓名 1 命中；
       英文界面下用英文类型名（Resident ID）1 命中
    3  详情卡：字段行数 = len(doc_types.fields(t))；敏感字段不显完整号码；
       点一下显形 8 秒，到时自动收回
    4  信号：复制 copy_doc(id, "number")；照片 photo_open(id)；重新识别 ocr_again(id)
    5  listThumbs 开 / 关：行内缩略图热区有无
    6  回归：test_menu / test_tags_filter / test_card_type 仍全过

用法：python tests_ui/test_list_doctypes.py
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile
import time
import subprocess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-doctype-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import i18n  # noqa: E402
import doc_types  # noqa: E402
import photos  # noqa: E402
import doc_rows  # noqa: E402
import screen_list as SL  # noqa: E402

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(_ROOT, "app")

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


# ------------------------------------------------------------------ 照片素材
_tmp = tempfile.mkdtemp(prefix="pwm-doctype-img-")
_img_n = 0


def _make_payload():
    global _img_n
    img = QImage(120, 90, QImage.Format.Format_RGB32)
    img.fill(QColor(20, 40, 90))
    for y in range(0, 90, 7):
        for x in range(0, 120, 9):
            img.setPixelColor(x, y, QColor((x * 7) % 255, (y * 13) % 255, 120))
    _img_n += 1
    path = os.path.join(_tmp, f"p{_img_n}.png")
    img.save(path, "PNG")
    payload, _err = photos.encode_file(path)
    return payload


PAYLOAD = _make_payload()
chk("照片素材编码成功", PAYLOAD is not None)

NOW = "2026-12-22T10:00:00+08:00"


def _doc_entry(eid, tmpl, doc, photos_list=None, tags=None, expires=""):
    return {
        "id": eid, "title": "", "template": tmpl,
        "doc": dict(doc),
        "account": "", "password": "", "url": "", "targets": [],
        "notes": "", "totp": "", "expiresAt": expires, "tags": list(tags or []),
        "fav": False, "excludes": [], "fields": [], "history": [],
        "createdAt": NOW, "updatedAt": NOW, "deletedAt": None,
        "photos": list(photos_list or []),
    }


ENTRIES = [
    _doc_entry("d_cn_id", "cn_id", {
        "number": "110101199003071233", "holder": "李梅",
        "birth": "1990-03-07", "issuer": "北京市公安局",
        "issueDate": "2010-03-07", "expiry": "2030-03-07", "notes": "",
    }, photos_list=[PAYLOAD], tags=["常用"], expires="2030-03-07"),
    _doc_entry("d_us_dl", "us_dl", {
        "number": "D12345678", "holder": "John Smith", "state": "CA",
        "birth": "1985-06-20", "issueDate": "2018-01-01", "expiry": "2028-01-01",
        "notes": "",
    }, photos_list=[PAYLOAD], expires="2028-01-01"),
    _doc_entry("d_tw_id", "tw_id", {
        "number": "A123456789", "holder": "王小明",
        "birth": "1991-05-04", "issuer": "台北市警局",
        "issueDate": "2011-05-04", "expiry": "2031-05-04", "notes": "",
    }, expires="2031-05-04"),
    {
        "id": "d_login", "title": "Notion", "template": "login",
        "account": "u@corp.dev", "password": "pw123456", "url": "https://notion.so",
        "targets": [], "notes": "", "totp": "", "expiresAt": "", "tags": [],
        "fav": False, "excludes": [], "fields": [], "history": [],
        "createdAt": NOW, "updatedAt": NOW, "deletedAt": None,
    },
]

ls = SL.ListScreen(entries=ENTRIES)
ls.resize(SL.W, SL.H)
ls.show()
# 既有行为：默认只展开第一组；统计全部条目行前先把各组展开
for _s in ls._sites:
    _s["expanded"] = True
app.processEvents()


def _find_item(eid):
    for site in ls._sites:
        for it in site["items"]:
            if it.get("id") == eid:
                return it
    return None


def _find_row(eid):
    for r in ls._rows():
        if r["key"][0] == "item":
            it = ls._sites[r["si"]]["items"][r["ii"]]
            if it.get("id") == eid:
                return r
    return None


# ---------------------------------------------------------------- 1 行渲染
item_rows = [r for r in ls._rows() if r["key"][0] == "item"]
chk("条目行数 = 4", len(item_rows) == 4, len(item_rows))

for r in ls._rows():
    rr = r["rect"]
    chk("行矩形不越界 %s" % (r["key"],),
        rr.left() >= 0 and rr.right() <= SL.W and rr.top() >= 0 and rr.bottom() <= SL.H)

cn = _find_item("d_cn_id")
us = _find_item("d_us_dl")
tw = _find_item("d_tw_id")
lg = _find_item("d_login")
chk("四类条目都进列表", all(x is not None for x in (cn, us, tw, lg)))


def _expected_sub(entry):
    t = entry["template"]
    vals = doc_types.doc_values(entry)
    hf = doc_types.holder_field(t)
    nf = doc_types.number_field(t)
    holder = str(vals.get(hf) or "").strip()
    num = str(vals.get(nf) or "").strip()
    masked = doc_types.mask(t, nf, num)
    return f"{holder} · {masked}" if holder and masked else (holder or masked or "—")


for eid, entry in (("d_cn_id", ENTRIES[0]), ("d_us_dl", ENTRIES[1]),
                   ("d_tw_id", ENTRIES[2])):
    it = _find_item(eid)
    chk(f"{eid} 第二行 = 持有人 · 掩码号码", it["user"] == _expected_sub(entry), it["user"])
    t = entry["template"]
    vals = doc_types.doc_values(entry)
    nf = doc_types.number_field(t)
    full = str(vals.get(nf) or "")
    chk(f"{eid} 第二行不露完整号码", full not in it["user"], it["user"])

chk("login 行外观不变：账号槽 = 账号", lg["user"] == "u@corp.dev", lg["user"])
chk("login 行模板仍为 login", lg["template"] == "login")
chk("login 行不带照片清单", not lg.get("photos"))


# ---------------------------------------------------------------- 2 搜索口径
def search_ids(term):
    ls.set_search(term)
    app.processEvents()
    out = []
    for site in ls._sites:
        for it in site["items"]:
            if (term in site["name"].lower() or term in site["domain"].lower()
                    or ls._item_matches_query(it, term)):
                out.append(it.get("id"))
    return out


FULL = "110101199003071233"
chk("完整身份证号 0 命中", search_ids(FULL) == [], search_ids(FULL))
chk("号码后四位 1 命中", search_ids("1233") == ["d_cn_id"], search_ids("1233"))
chk("姓名 1 命中", search_ids("李梅") == ["d_cn_id"], search_ids("李梅"))

# 英文界面：英文类型名命中；完整号码依旧 0 命中
i18n.LANG = "en"
chk("英文类型名 Resident ID 命中",
    search_ids("Resident ID") == ["d_cn_id"], search_ids("Resident ID"))
chk("英文界面完整号码仍 0 命中", search_ids(FULL) == [])
i18n.LANG = "zh"
ls.set_search("")
app.processEvents()


# ---------------------------------------------------------------- 3 详情卡
def _field_rect(key, kind):
    for k, vrect, crect in ls._doc_field_hits:
        if k == key:
            return vrect if kind == "v" else crect
    return None


ls.select_entry("d_cn_id")
app.processEvents()
chk("详情卡字段行数 = 证件字段数",
    len(ls._doc_field_hits) == len(doc_types.fields("cn_id")),
    (len(ls._doc_field_hits), len(doc_types.fields("cn_id"))))

specs = doc_rows.field_specs("cn_id", doc_types.doc_values(ENTRIES[0]))
num_spec = next(s for s in specs if s["key"] == "number")
chk("号码字段默认掩码", FULL not in num_spec["masked"], num_spec["masked"])
_mask_digits = "".join(ch for ch in num_spec["masked"] if ch.isdigit())
chk("掩码只露后四位", _mask_digits == "1233", num_spec["masked"])

# 点一下值区临时显形 8 秒
hit = ls._hit(_field_rect("number", "v").center())
chk("点号码值区命中 doc_reveal", hit == ("doc_reveal", "number"), hit)
ls._activate(hit)
app.processEvents()
chk("显形后 _revealed_now 为真", ls._revealed_now() is True)
chk("显形明文 = 完整号码", ls._reveal_text == FULL, ls._reveal_text)

# 到时自动收回（把截止时间推过去，走既有计时收回）
ls._reveal_until = time.time() - 1
ls._tick_reveal()
chk("8 秒后自动收回", ls._revealed_now() is False)


# ---------------------------------------------------------------- 4 新信号
got = {}
for sig in ("copy_doc", "photo_open", "ocr_again"):
    getattr(ls, sig).connect(lambda *a, _s=sig: got.setdefault(_s, a))

ls.select_entry("d_cn_id")
app.processEvents()

crect = _field_rect("number", "c")
hit = ls._hit(crect.center())
chk("点复制图标命中 copy_doc", hit == ("copy_doc", "number"), hit)
ls._activate(hit)
chk("copy_doc 发 (id, number)",
    got.get("copy_doc") == ("d_cn_id", "number"), got.get("copy_doc"))

ph = ls._doc_photo_hits[0]
hit = ls._hit(ph[1].center())
chk("点缩略图命中 photo_open", hit == ("photo_open",), hit)
ls._activate(hit)
chk("photo_open 发 entry id", got.get("photo_open") == ("d_cn_id",), got.get("photo_open"))

chk("证件有照片时挂「重新识别」入口", "ocr" in ls._doc_action_hits)
orect = ls._doc_action_hits["ocr"]
hit = ls._hit(orect.center())
chk("点重新识别命中 doc_action/ocr", hit == ("doc_action", "ocr"), hit)
ls._activate(hit)
chk("ocr_again 发 entry id", got.get("ocr_again") == ("d_cn_id",), got.get("ocr_again"))

# 无照片证件：不挂重新识别，仍有编辑入口
ls.select_entry("d_tw_id")
app.processEvents()
chk("无照片证件不挂「重新识别」", "ocr" not in ls._doc_action_hits)
chk("无照片证件仍有「编辑」入口", "edit" in ls._doc_action_hits)


# ---------------------------------------------------------------- 5 listThumbs
cn_row = _find_row("d_cn_id")
i18n.set_pref("listThumbs", True)
ls.reload_prefs()
chk("listThumbs 开启后 _list_thumbs 为真", ls._list_thumbs is True)
th = ls._row_thumb_rect(cn_row)
chk("行内出现缩略图热区", th is not None)
chk("缩略图热区 40×40", th is not None and th.width() == 40 and th.height() == 40,
    (th.width(), th.height()) if th else None)

i18n.set_pref("listThumbs", False)
ls.reload_prefs()
chk("listThumbs 关闭后 _list_thumbs 为假", ls._list_thumbs is False)
chk("行内没有缩略图热区", ls._row_thumb_rect(cn_row) is None)


# ---------------------------------------------------------------- 6 回归老测试
# 裸子进程在本机可能因残留定时器/线程不退，统一用临时 runner（runpy + os._exit）
# 包装调用，临时 LOCALAPPDATA 隔离真实本地状态。
_OLD_RUNNER = (
    "import runpy, os, sys\n"
    "os.environ['LOCALAPPDATA'] = sys.argv[1]\n"
    "os.environ['APPDATA'] = sys.argv[1]\n"
    "code = 0\n"
    "try:\n"
    "    runpy.run_path(sys.argv[2], run_name='__main__')\n"
    "except SystemExit as e:\n"
    "    code = int(e.code or 0)\n"
    "os._exit(code)\n"
)


def _run_old(name):
    env = dict(os.environ)
    env["PYTHONPATH"] = APP_DIR + ";" + os.path.join(_ROOT, "PwmVault")
    env["QT_QPA_PLATFORM"] = "offscreen"
    tmp = tempfile.mkdtemp(prefix="pwm-old-")
    runner = os.path.join(tmp, "old_runner.py")
    with open(runner, "w", encoding="utf-8") as fh:
        fh.write(_OLD_RUNNER)
    proc = subprocess.run([sys.executable, runner, tmp,
                           os.path.join(TESTS_DIR, name)],
                          capture_output=True, text=True, env=env, timeout=120)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    return proc.returncode, (lines[-1] if lines else "(无输出)")


for old in ("test_menu.py", "test_tags_filter.py", "test_card_type.py"):
    code, last = _run_old(old)
    print(f"  回归 {old} 末行：{last}")
    chk(f"{old} 回归通过", code == 0, f"exit={code} {last}")


print(f"\n通过 {len(OK)} 项，失败 {len(FAIL)} 项")
if FAIL:
    print("失败项：" + "、".join(FAIL))
os._exit(1 if FAIL else 0)
